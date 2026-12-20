# Helpdesk

Локальный стенд сервиса заявок. Для запуска нужны Docker и Docker Compose.

## Настройка

Скопируйте `.env.example` в `.env` и заполните
`POSTGRES_PASSWORD` и `RABBITMQ_PASSWORD`. Значения используются при первой
инициализации хранилищ. При изменении паролей в существующей установке
обновите учётные данные также в PostgreSQL и RabbitMQ.

Compose запускает PostgreSQL (`postgres:16-alpine`), Redis (`redis:7-alpine`)
и RabbitMQ (`rabbitmq:4.2-alpine`). Все три сервиса доступны по именам
внутри проекта, их порты на хосте не опубликованы.

```sh
docker compose up -d --wait postgres redis rabbitmq
docker compose ps
```

## Запуск с API

Полный запуск требует Dockerfile приложения в корне репозитория. Образ
должен содержать Python и запускать API на `0.0.0.0:8000`. Compose проверяет
`GET /health` и ждёт готовности PostgreSQL, Redis и RabbitMQ перед запуском
двух экземпляров API. HAProxy (`haproxy:3.2-alpine`) по очереди передаёт
запросы экземплярам, которые отвечают на `GET /ready` статусом 200.
Заголовок `X-Instance` показывает, какой экземпляр обслужил запрос.

API получает `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`,
`POSTGRES_USER`, `POSTGRES_PASSWORD`, `REDIS_URL`, `RABBITMQ_HOST`,
`RABBITMQ_PORT`, `RABBITMQ_USER` и `RABBITMQ_PASSWORD`.

```sh
docker compose up -d --build --wait
docker compose ps
curl http://127.0.0.1:8000/health
curl -i http://127.0.0.1:8000/
```

HAProxy публикует порт только на `127.0.0.1`. Если порт 8000 занят,
измените `API_PORT` в `.env` и используйте этот порт в командах проверки.

Когда в образе есть точка запуска `python -m app.worker`, подключите
обработчик событий командой `docker compose --profile worker up -d --build --wait`.

## Сети и проверка отказа

| Сеть | Сервисы |
|---|---|
| edge | HAProxy |
| api | HAProxy, api-1, api-2 |
| data | api-1, api-2, PostgreSQL, Redis |
| messages | api-1, api-2, RabbitMQ, Worker |

Для проверки отказа выполните `docker compose stop api-1`. Через несколько
секунд запросы к HAProxy обслуживает `api-2`. После
`docker compose start api-1` и успешных проверок `/ready` оба экземпляра
снова принимают запросы. Автоматический перезапуск срабатывает при выходе
процесса. Статус `unhealthy` сам по себе контейнер не перезапускает.

Для проверки межсетевого экрана на Linux с Docker Engine и iptables
выполните `sudo sh infra/firewall/data-network.sh apply helpdesk` после
старта стенда. Используйте имя своего проекта вместо `helpdesk`, если оно
переопределено. Правила блокируют новые соединения Redis к PostgreSQL
и PostgreSQL к Redis внутри сети данных. Счётчики показывает
`sudo sh infra/firewall/data-network.sh status helpdesk`.

Повторите `apply` после перезапуска Docker или пересоздания контейнеров
PostgreSQL и Redis. Для удаления правил проекта выполните
`sudo sh infra/firewall/data-network.sh remove helpdesk`.

## Остановка

```sh
docker compose down
```

Именованные тома сохраняют данные PostgreSQL и RabbitMQ после остановки.
