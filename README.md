# TicketService

Сервис заявок в техподдержку. FastAPI предоставляет Swagger UI, PostgreSQL хранит заявки и пользователей, Redis кэширует карточки на 60 секунд, RabbitMQ доставляет события в Worker.

## Запуск

На Windows весь стенд, включая firewall и Graylog, можно запустить
в одной Ubuntu WSL2. [Инструкция для Windows и WSL](docs/acceptance.md#подготовка-на-windows-с-ubuntu-wsl).

Нужны Docker и Docker Compose. Скопируйте `.env.example` в `.env` и заполните `POSTGRES_PASSWORD`, `RABBITMQ_PASSWORD` и `BOOTSTRAP_ADMIN_PASSWORD`. Пароль администратора должен содержать 12–128 печатных ASCII-символов. При первом запуске API создаст таблицы и первого администратора. После этого смена значений `BOOTSTRAP_ADMIN_*` в `.env` не меняет существующую учётную запись. Пароли БД и брокера, заданные при инициализации томов, меняйте также в соответствующем сервисе. Подготовьте TLS-сертификат и ключ по [инструкции учебного УЦ](docs/tls.md).

```sh
docker compose up -d --build --wait
docker compose ps
curl --cacert .local/ca/ca.crt https://localhost:8443/
docker compose logs -f api-1 api-2 worker
```

Откройте `https://localhost:8443/docs` и нажмите **Authorize**, чтобы войти администратором. Создайте учётные записи с ролями `user` и `support` через `POST /users`. Пользователь видит свои заявки. Поддержка и администратор видят все заявки и меняют статусы `open → in_progress → closed`. Создание пользователей и смена ролей доступны администратору.

Стенд публикует только HTTPS-порт Nginx, по умолчанию `127.0.0.1:8443`. Адрес и порт задаются через `HTTPS_BIND` и `HTTPS_PORT`. Nginx и ModSecurity ограничивают частоту, методы и размер запроса. HAProxy по очереди передаёт запросы экземплярам, ответившим 200 на `/ready`. Образы хранилищ указаны в [Compose](docker-compose.yml). Остановить стенд с сохранением томов можно командой `docker compose down`.

## Параметры интеграции

- Образ запускает API на порту 8000, Worker запускается из него командой `python -m ticketservice.worker`. Метрики Worker доступны по HTTP на внутреннем порту 9101.
- `GET /health` показывает состояние процесса. `GET /ready` проверяет доступность БД и схему. Для HAProxy используйте `/ready` без клиентских заголовков. Prometheus собирает `/metrics` с каждого экземпляра API и Worker отдельно.
- Установите уникальный `INSTANCE_NAME` на каждом экземпляре API. Ответы содержат `X-Instance`.
- Для внешнего трафика Nginx перезаписывает `X-Real-IP` адресом клиента, а HAProxy сохраняет его только для соединений от Nginx. В `TRUSTED_PROXY_IPS` по умолчанию указан IP HAProxy в сети `api`. Uvicorn запускается с `--no-proxy-headers`. API принимает указанный клиентом адрес только через доверенный прокси и проверяет его по `ALLOWED_CLIENT_CIDRS`. Для локальной loopback-публикации по умолчанию разрешены все IP клиентов. Перед публикацией Nginx на внешнем интерфейсе задайте разрешённые подсети в `ALLOWED_CLIENT_CIDRS`.
- В `INTERNAL_CIDRS` добавьте адреса HAProxy и Prometheus для прямых служебных запросов. Закройте `/health`, `/ready` и `/metrics` на внешнем прокси. Запросы этих маршрутов с `X-Real-IP` API отклоняет.
- Для внешних БД и брокера можно задать `DATABASE_URL` и `AMQP_URL`. Они имеют приоритет над переменными `POSTGRES_*` и `RABBITMQ_*`. Redis настраивается через `REDIS_URL`. При использовании файла секрета API принимает путь из `BOOTSTRAP_ADMIN_PASSWORD_FILE`.
- (API) Метрики `ticket_created_total`, `ticket_closed_total`, `ticket_cache_reads_total{result}` и `ticket_api_request_duration_seconds`. (Worker) `ticket_worker_messages_total{type}`. Очередь `ticket.events` устойчивая, сообщения постоянные, подтверждение после записи Worker в лог.
- При отказе Redis карточка читается из PostgreSQL. Если инвалидирование уже существующего ключа не удалось, карточка может оставаться устаревшей до истечения TTL. При отказе PostgreSQL API и `/ready` возвращают 503. При отказе RabbitMQ API сохраняет заявку, возвращает успешный ответ и пишет `event_publish_failed` с её номером. Между коммитом и доставкой возможна потеря события. Повторно создавать заявку для компенсации этого сбоя не нужно.

## Сети и проверка отказа

| Сеть | Сервисы |
| --- | --- |
| edge | Nginx, HAProxy |
| api | HAProxy, api-1, api-2 |
| data | api-1, api-2, PostgreSQL, Redis и разовое задание backup |
| messages | api-1, api-2, RabbitMQ, Worker |

Если подсеть `api` пересекается с локальной сетью Docker, задайте `API_NETWORK_SUBNET`, вложенный диапазон `API_NETWORK_IP_RANGE` и свободный `HAPROXY_API_IP` вне динамического диапазона. Для сети `edge` действуют те же правила с `EDGE_NETWORK_SUBNET`, `EDGE_NETWORK_IP_RANGE` и `NGINX_EDGE_IP`. При ручном переопределении `INTERNAL_CIDRS` сохраните в списке loopback и адрес HAProxy.

Для проверки отказа выполните `docker compose stop api-1`. Через несколько секунд запросы к HAProxy обслуживает `api-2`. После `docker compose start api-1` и успешных проверок `/ready` оба экземпляра снова принимают запросы. Автоматический перезапуск срабатывает при выходе процесса.

Для проверки Linux Firewall с Docker Engine и iptables запустите `sudo sh infra/firewall/data-network.sh apply PROJECT` после запуска стенда. Подставьте имя проекта из `docker compose ls`. Правила блокируют новые соединения между Redis и PostgreSQL по их рабочим портам в сети `data`. Счётчики показывает `sudo sh infra/firewall/data-network.sh status PROJECT`. Повторите `apply` после перезапуска Docker или пересоздания PostgreSQL и Redis. Для удаления правил проекта используйте действие `remove`.

## Проверки и эксплуатация

Проверка ролей, кэша, отказов, Locust и порядок восстановления приведены в [инструкции участника 1](docs/application.md). Настройка сбора логов и двух уведомлений описана в [инструкции Graylog](monitoring/README.md). Для просмотра метрик используйте [Prometheus и Grafana](docs/monitoring.md).

Если для задания №6 требуются поды Kubernetes, используйте
[вариант с kind](docs/kind.md).
Результаты испытаний и сценарии перед сдачей собраны
в [проверках инфраструктуры](docs/verification.md).
Для подготовки к защите начните с [простого объяснения](docs/theory.md)
и [плана проверки по шагам](docs/acceptance.md).
