# Graylog и сбор журналов

Поднимайте стек на Linux с Docker и systemd-journald. Для Data Node требуется `vm.max_map_count` не ниже 262144. Для локального стенда используются Graylog и Data Node 7.2 с MongoDB 7.0. Версии и первоначальная настройка описаны в [документации Graylog](https://go2docs.graylog.org/current/downloading_and_installing_graylog/graylog_and_docker.htm).

В корневом файле `.env` заполните `GRAYLOG_PASSWORD_SECRET` (случайная строка не короче 64 символов) и `GRAYLOG_ROOT_PASSWORD_SHA2` (SHA-256 пароля администратора Graylog). Для работы с парольной строкой без попадания в историю команд используйте ввод через `read -rs` и `printf '%s' "$graylog_password" | sha256sum`, затем удалите временную переменную через `unset graylog_password`.

```sh
docker compose --env-file .env -p ticketservice-logging -f monitoring/compose.yaml up -d
docker compose --env-file .env -p ticketservice-logging -f monitoring/compose.yaml logs graylog
docker compose -f docker-compose.yml -f monitoring/journald.yaml up -d --build
```

Откройте `http://127.0.0.1:9000`. Используйте временные данные входа из блока preflight в журнале Graylog, пройдите настройку CA и Data Node, затем войдите с администраторским паролем. В **System → Inputs** создайте глобальный **GELF TCP** на `0.0.0.0:12201`. Этот порт доступен агенту через сеть контейнеров.

Для нового локального стенда можно задать `GRAYLOG_SELFSIGNED_STARTUP=true`
в `.env` перед запуском. Graylog сам выпустит сертификаты для связи с Data Node,
после запуска можно сразу войти как `admin` с заданным паролем. Вход GELF
настраивается отдельно. [Параметр запуска Graylog](https://github.com/Graylog2/graylog2-server/blob/master/graylog2-server/src/main/java/org/graylog2/Configuration.java).

Fluent Bit читает journald. Для сбора логов Prometheus, Grafana и экспортёров запустите основной стенд с обоими Compose-оверлеями для журнала.

```sh
docker compose -f docker-compose.yml -f compose.monitoring.yml \
  -f monitoring/journald.yaml -f monitoring/exporters-journald.yaml up -d --build
```

Контейнеры используют драйвер `journald` и тег `ticketservice/{{.Name}}`. В прокси отключите запись тел и заголовков авторизации. В учебной конфигурации агент собирает записи Docker и journald, помеченные контейнерные логи, а также журналы заданий `ticketservice-backup` и `ticketservice-load`. Метрики самого Fluent Bit доступны на `/api/v1/metrics/prometheus`, порт 2020 во внутренней сети стека.

В поиске Graylog проверьте наличие записей каждого контейнера по полю `source`. Для приложения проверьте `event_type:ticket_read` и `event_type:event_processed`. У записи есть время, источник, уровень и сообщение. В прикладные логи идут только технические поля и номера заявок.

## Метрики стека логирования

После запуска Prometheus найдите его сеть `metrics` по меткам Compose. Обычно она называется `<проект>_metrics`. Присоедините к ней экспортеры стека логирования.

```sh
export MONITORING_NETWORK=repo_metrics
docker compose --env-file .env -p ticketservice-logging -f monitoring/compose.yaml -f monitoring/prometheus.yaml up -d
```

Подставьте фактическое имя сети вместо `repo_metrics`. Prometheus опрашивает Graylog на 9833, Fluent Bit на 2020 и MongoDB Exporter на 9216. Без этого оверлея три дополнительные цели отображаются как недоступные. Для Data Node доступны метрики его контейнера из cAdvisor и показатели поискового хранилища со стороны Graylog. Отдельная точка экспорта Data Node в этой конфигурации не настроена. [Экспорт метрик Graylog](https://go2docs.graylog.org/current/interacting_with_your_log_data/metrics.html)

## События и доставка

1. В URL Allowlist добавьте точный URL `http://webhook:8080/`. Создайте **HTTP Notification** с этим адресом и выполните тестовую отправку. [Настройка allowlist](https://go2docs.graylog.org/current/setting_up_graylog/url_allowlist.html)
2. Создайте два **Filter & Aggregation** определения, выберите поток **All messages**, окно поиска 1 минуту и выполнение каждые 10 секунд. Прикрепите уведомление к обоим определениям. [Настройка Event Definitions](https://go2docs.graylog.org/current/interacting_with_your_log_data/event_definitions.html)

| Название | Запрос | Группировка | Условие |
| --- | --- | --- | --- |
| Alert — сбой БД | `event_type:database_unavailable` | — | count() ≥ 3 |
| Warning — подозрительные входы | `event_type:auth_failed AND _exists_:client_ip` | `client_ip` | count() ≥ 5 |

Для БД остановите PostgreSQL на изолированном стенде и получите три ошибки `/ready` с внутреннего адреса за минуту. Затем запустите PostgreSQL. Для второго события пять раз отправьте неверный пароль существующей тестовой учётной записи с одного разрешённого IP. После каждой проверки найдите событие в Graylog и доставку в журнале приёмника.

```sh
docker compose --env-file .env -p ticketservice-logging -f monitoring/compose.yaml logs webhook
```
