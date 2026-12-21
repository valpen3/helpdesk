# Мониторинг

Подготовьте `.env` и сертификат по [инструкции для TLS](tls.md).
Заполните `GRAFANA_ADMIN_PASSWORD`. Prometheus проверяет сертификат Grafana
по файлу `TLS_CA_FILE`. При использовании собственного сертификата укажите
его корневой сертификат и обеспечьте проверку имени `localhost`.
Контейнер Prometheus должен иметь доступ на чтение к этому публичному файлу.
Если вы создали его по инструкции учебного УЦ, выполните
`chmod 644 .local/ca/ca.crt`.

```sh
docker compose -f docker-compose.yml -f compose.monitoring.yml up -d --build --wait
docker compose -f docker-compose.yml -f compose.monitoring.yml exec prometheus \
  promtool check config /etc/prometheus/prometheus.yml
docker compose -f docker-compose.yml -f compose.monitoring.yml exec prometheus \
  wget -qO- http://127.0.0.1:9090/api/v1/targets
```

Откройте `https://localhost:3443` в браузере, который доверяет сертификату
учебного УЦ. Войдите как `admin` с паролем из `.env`. В папке Helpdesk
доступна панель «Состояние стенда».
После замены серверного сертификата перезапустите Grafana командой
`docker compose -f docker-compose.yml -f compose.monitoring.yml restart grafana`.

| Цель Prometheus | Источник |
|---|---|
| linux, containers | Node Exporter и cAdvisor на хосте Docker Engine |
| postgres, redis | PostgreSQL Exporter и Redis Exporter |
| rabbitmq, haproxy | Точки экспорта RabbitMQ и HAProxy |
| nginx | Nginx Prometheus Exporter через внутренний stub_status |
| prometheus, grafana | Метрики самих сервисов |
| api | `/metrics` на порту 8000 каждого экземпляра |
| worker | `/metrics` на порту 9101 |
| graylog, fluent-bit, mongodb | Экспортёры стека логирования при подключении к сети metrics |

Метрики Linux относятся к машине, где работает Docker Engine. При запуске
через Docker Desktop это Linux-окружение Docker Desktop. Для отчёта о
физическом Linux-хосте запускайте стенд прямо на этом хосте.
Если сокет containerd находится по другому пути, задайте
`CONTAINERD_SOCKET` перед запуском. cAdvisor использует его для метрик
контейнеров Docker Engine с хранилищем образов containerd.
Если Docker Engine использует нестандартный Unix-сокет, укажите его путь
в `CADVISOR_DOCKER_SOCKET`, чтобы cAdvisor наблюдал тот же Engine.

График времени API использует гистограмму `ticket_api_request_duration_seconds`, график кэша — счётчик `ticket_cache_reads_total` с меткой `result`. Prometheus подключается к API с внутреннего адреса `PROMETHEUS_IP`. При смене `METRICS_SUBNET` обновите вложенный динамический диапазон `METRICS_IP_RANGE` и оставьте адрес Prometheus за его пределами. При явном переопределении `INTERNAL_CIDRS` добавьте в него адрес Prometheus. Сбор логов и доставка уведомлений настраиваются по [инструкции Graylog](../monitoring/README.md).

```sh
docker compose -f docker-compose.yml -f compose.monitoring.yml down
```
