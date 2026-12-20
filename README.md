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
`GET /health` и ждёт готовности PostgreSQL, Redis и RabbitMQ перед запуском API.

API получает `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`,
`POSTGRES_USER`, `POSTGRES_PASSWORD`, `REDIS_URL`, `RABBITMQ_HOST`,
`RABBITMQ_PORT`, `RABBITMQ_USER` и `RABBITMQ_PASSWORD`.

```sh
docker compose up -d --build --wait
docker compose ps
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/
```

API доступен на хосте только через `127.0.0.1`. Если порт 8000 занят,
измените `API_PORT` в `.env` и используйте этот порт в командах проверки.

## Остановка

```sh
docker compose down
```

Именованные тома сохраняют данные PostgreSQL и RabbitMQ после остановки.
