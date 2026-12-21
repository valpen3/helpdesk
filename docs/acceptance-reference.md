# TicketService. Полный протокол проверки заданий №2–10

Протокол составлен по плану проекта. [Короткий маршрут проверки](acceptance.md) · [Простое объяснение](theory.md) · [Технический справочник](theory-reference.md). Все команды рассчитаны на Bash. Выполняйте блоки последовательно из корня репозитория.

| № | Записываем в протокол |
|---|---|
| 2 | Чистый запуск, список контейнеров, версии, Hello World по HTTPS |
| 3 | Создание, карточка, список, miss/hit, TTL, очистка кэша, журнал и ACK Worker |
| 4 | Топология, положительные/отрицательные TCP-тесты, оба счётчика DROP, повторное применение |
| 5 | Наблюдения MTBF/MTTR/CLI/RPO, отдельные сбои, автоперезапуск, постоянная очередь, 7 ежедневных копий, внешняя копия и restore |
| 6 | Два экземпляра или два пода, Round Robin, readiness, отказ/возврат, три отчёта Locust |
| 7 | Учётные записи, три роли, права на кэшированную заявку, ACL по IP, публикации, замена и отзыв TLS |
| 8 | Методы, граница размера, 10/60 с, другой IP, повторный доступ и журнал блокировки |
| 9 | Все подключённые экспортёры, обе реплики и Worker, графики и изменения метрик |
| 10 | Контейнерные/системные журналы, состав полей, отсутствие секретов, два события и две доставки |

Для каждой строки ставьте **PASS** с фактическим результатом, **FAIL** с расхождением, **BLOCKED** с причиной или **NOT RUN**. Оба CI на указанном коммите пройдены. На локальном Docker Desktop дополнительно подтверждены роли, Redis, Worker, отказ одной реплики и HTTPS. Результаты прежних ревизий с заглушкой, чужие цифры производительности и простой запуск контейнера не заменяют измерения сдаваемого стенда. [CI приложения](https://github.com/valpen3/helpdesk/actions/runs/50626043401) · [CI инфраструктуры](https://github.com/valpen3/helpdesk/actions/runs/50626043350).

До защиты согласуйте расшифровку и единицы **CLI** из №5, вариант контейнеров или подов для №6 и выбор Graylog для №10. Если обязательны также Splunk и ELK, их запуск, сбор логов и уведомления проверяются отдельно. Этого стека в репозитории нет.

## 0. Подготовка

Если Ubuntu WSL, Docker, `.env` и HTTPS уже настроены, переходите сразу к
[проверке №2](#2-запуск-и-здравие-системы). Ниже описана установка с нуля.

### TicketService на Windows с одной Ubuntu в WSL2

Для хостовой части достаточно Windows и одной Ubuntu WSL2. В Ubuntu работают
Docker Engine, systemd-journald и Linux firewall. Nginx, API, БД, Worker,
Prometheus и Graylog запускаются контейнерами на этом Engine. Браузер и
клиентские утилиты можно использовать на Windows. Если нужны два Kubernetes-пода,
kind создаёт ноду как контейнер в том же Engine. WSL2 использует виртуализацию
Windows, поэтому строгий запрет любой виртуализации требует нативного Linux.

#### Подготовка Ubuntu

В PowerShell проверьте `wsl -l -v`. У Ubuntu должна быть версия 2. Откройте
`wsl -d Ubuntu` и проверьте `ps -p 1 -o comm=`. Ожидается `systemd`.
Если systemd отсутствует, включите его через секцию `[boot]` в
`/etc/wsl.conf` и перезапустите Ubuntu. Перед перезапуском остановите работу
в этой Ubuntu. [Настройки WSL](https://learn.microsoft.com/windows/wsl/wsl-config).

Для полного стенда запускайте Docker Engine в Ubuntu. При использовании
daemon Docker Desktop его цепочки firewall и журналы могут находиться вне
Ubuntu. Уже существующий Docker Desktop можно оставить параллельно.
Тогда назначьте Ubuntu Engine отдельный сокет **до первой установки**
пакетов, чтобы они сразу запустили его на другом адресе:

```bash
sudo install -d /etc/systemd/system/docker.socket.d
printf '[Socket]\nListenStream=\nListenStream=/run/ticketservice-docker.sock\n' |
  sudo tee /etc/systemd/system/docker.socket.d/10-ticketservice.conf >/dev/null
sudo systemctl daemon-reload
sudo apt-get update
sudo apt-get install docker.io docker-compose-v2 docker-buildx iptables jq openssl curl
sudo usermod -aG docker "$USER"
```

Это пример для Ubuntu 26.04, где доступны эти пакеты. Если в Ubuntu уже
работает нужный нативный Docker Engine, используйте его действующий сокет
и пропустите настройку второго сокета. Группа `docker` даёт полномочия
управления Engine. После добавления пользователя откройте новую сессию
Ubuntu. [Установка Docker Engine](https://docs.docker.com/engine/install/ubuntu/).

Выберите Ubuntu Engine в каждом терминале с командами стенда:

```bash
unset DOCKER_CONTEXT
export DOCKER_HOST=unix:///run/ticketservice-docker.sock
export CADVISOR_DOCKER_SOCKET="${DOCKER_HOST#unix://}"
docker info --format '{{.OperatingSystem}}'
docker compose version
sudo iptables -S DOCKER-USER
systemctl is-active systemd-journald
```

Если Engine использует стандартный сокет, подставьте
`unix:///var/run/docker.sock`. В `docker info` должен отображаться Ubuntu.
Переменная `CADVISOR_DOCKER_SOCKET` подключает cAdvisor к тому же Engine.
Если сокет не появился после установки, проверьте
`systemctl status docker.socket docker.service` и
`journalctl -u docker.service -n 40`. При неработающем DNS сначала проверьте
`getent ahostsv4 archive.ubuntu.com` и параметры DNS именно этой Ubuntu.

#### Запуск приложения и наблюдения

Перейдите в корень репозитория внутри Ubuntu. Windows-копия доступна в
`/mnt/c/Users/…`. Если нужны полноценные Linux-права на файлы, используйте
копию на Linux-диске Ubuntu или храните TLS-материалы в её файловой системе
и укажите пути через `TLS_DIR` и `TLS_CA_FILE`. Заполните `.env` по
`.env.example` и выпустите сертификат по [инструкции](tls.md).

```bash
docker compose -f docker-compose.yml -f compose.monitoring.yml up -d --build --wait
docker compose -f docker-compose.yml -f compose.monitoring.yml ps
curl -fsS --cacert .local/ca/ca.crt https://localhost:8443/
```

На Windows откройте `https://localhost:8443/docs` и
`https://localhost:3443`. Для проверки цепочки браузеру нужен доверенный
сертификат учебного УЦ. WSL передаёт локальные подключения с Windows
к Linux-сервисам. [Сеть WSL и localhost](https://learn.microsoft.com/windows/wsl/networking).

#### Firewall и Graylog

В Ubuntu выполните команды Firewall на том же Engine, на котором созданы
контейнеры. Явно передайте сокет в `sudo`, иначе Docker-клиент в скрипте
может выбрать другой daemon:

```bash
project=$(docker compose config --format json | jq -er .name)
sudo env DOCKER_HOST="$DOCKER_HOST" sh infra/firewall/data-network.sh apply "$project"
sudo env DOCKER_HOST="$DOCKER_HOST" sh infra/firewall/data-network.sh status "$project"
```

Для Graylog сначала проверьте `sysctl vm.max_map_count`. При значении
меньше 262144 установите его в Ubuntu через
`sudo sysctl -w vm.max_map_count=262144`. Затем запустите стек:

```bash
docker compose --env-file .env -p ticketservice-logging -f monitoring/compose.yaml up -d
docker compose -f docker-compose.yml -f compose.monitoring.yml \
  -f monitoring/journald.yaml -f monitoring/exporters-journald.yaml up -d --wait
export MONITORING_NETWORK="$project"_metrics
docker compose --env-file .env -p ticketservice-logging \
  -f monitoring/compose.yaml -f monitoring/prometheus.yaml up -d
journalctl --since "5 minutes ago" CONTAINER_TAG="ticketservice/$project-api-1-1" --no-pager
```

Отдельное имя `ticketservice-logging` сохраняет два Compose-проекта, даже
когда в `.env` указан `COMPOSE_PROJECT_NAME`. На Windows откройте
`http://localhost:9000`. Первый запуск Graylog требует настройки CA,
подключения Data Node и GELF TCP input по [инструкции Graylog](../monitoring/README.md).
Фильтр journalctl использует имя контейнера по умолчанию. При другом имени
подставьте фактическое из `docker compose ps`.

Для проверки двух подов запускайте **Linux-версии** kind и kubectl из той
же Ubuntu с тем же `DOCKER_HOST`. Windows-версия kind выберет Windows
контекст Docker. Порядок запуска подов приведён в [инструкции kind](kind.md).

Для остановки сохраните те же `-f`, `-p`, окружение и сокет, заменив
`up` на `down`. Томам и локальным доступам это не меняет содержимое.

### Установка с нуля

Этот раздел нужен только для новой машины или отдельной чистой копии.
При проверке текущего стенда здесь выполнять ничего не требуется.

Compose можно проверять на WSL2 с Docker Desktop. Для настоящего `DOCKER-USER` и сквозной проверки journald нужен Linux-хост Docker Engine с iptables и systemd. Правила и журнал относятся к машине, где работает daemon. Docker Desktop использует Linux-окружение, отдельное от пользовательского WSL-дистрибутива.

Понадобятся Git, Docker Engine с плагином Compose, Bash, curl с поддержкой `--json`, OpenSSL, Python 3 и jq. Для №4 нужны права на `iptables` на тестовом хосте, для варианта №6 с подами — kind и kubectl, для №10 — работающий системный журнал Linux. Не запускайте упражнения со сбоями, отзывом сертификатов и временным изменением сетей на рабочем проекте.

```bash
git clone https://github.com/valpen3/helpdesk.git helpdesk-check
cd helpdesk-check
git rev-parse --short HEAD
git status --short
docker version
docker compose version
mkdir -p reports .local
cp .env.example .env
set -o pipefail
```

`git clone` создаёт свежую копию, `cd` входит в неё, `rev-parse` печатает версию, `status` показывает изменения. `docker version` проверяет CLI и Engine, `docker compose version` — плагин. `mkdir -p` создаёт каталоги артефактов и ключей, `cp` копирует шаблон только в новой копии. `set -o pipefail` не даёт `tee` или другой последней команде скрыть ошибку предыдущей в конвейере. В `.env` заполните `POSTGRES_PASSWORD`, `RABBITMQ_PASSWORD`, `BOOTSTRAP_ADMIN_PASSWORD` и для №9 `GRAFANA_ADMIN_PASSWORD`. `openssl rand -hex 24` генерирует случайное значение из 24 байт. Bootstrap создаёт администратора в пустой БД. Изменение переменной не меняет пароль существующей записи. Не прикладывайте `.env`, приватные ключи, содержимое резервных копий и вывод `compose config` без `--quiet` к общему отчёту.

### Подготовка терминала

Перед задачами №3 и далее выполните этот блок из корня проекта в
**каждом новом терминале Ubuntu** после выбора Docker Engine.
`dc`, `load` и `mon` — функции Bash. Устанавливать
пакет с именем `dc` не требуется. Без этого блока `$CA` и `$URL` будут пустыми.

```bash
mkdir -p reports
set -o pipefail
P=$(docker compose config --format json | jq -er .name)
export P
dc() { docker compose -p "$P" "$@"; }
load() { dc -f docker-compose.yml -f load/compose.yaml "$@"; }
mon() { dc -f docker-compose.yml -f compose.monitoring.yml "$@"; }
export CA="$PWD/.local/ca/ca.crt" URL=https://localhost:8443 LOAD_URL=http://127.0.0.1:8000
dc config --quiet
```

`P` получает фактическое имя проекта из конфигурации Compose. Например,
если в `.env` задан `COMPOSE_PROJECT_NAME=helpdesk-local`, команды попадут
в этот стенд. Пароль администратора нужен начиная с проверки заявок:

```bash
export BOOTSTRAP_ADMIN_USERNAME=admin
read -rsp 'Пароль bootstrap-администратора из .env: ' BOOTSTRAP_ADMIN_PASSWORD
printf '\n'
export BOOTSTRAP_ADMIN_PASSWORD
```

`export` делает переменную доступной дочерним процессам. `-p` фиксирует имя проекта. `-f` накладывает файлы слева направо, `"$@"` передаёт аргументы функции без изменений. `dc` означает штатный HTTPS-стенд, `load` добавляет тестовый вход HAProxy на loopback, `mon` добавляет мониторинг. `read -rsp` вводит пароль без эха, `printf` переводит строку. Пароль из окружения имеет приоритет над `.env`, укажите то же значение. `config --quiet` проверяет модель без печати секретов. При смене портов обновите URL. При параллельных стендах задайте непересекающиеся подсети и динамические пулы, согласованные статические IP и разные опубликованные порты. Проще переключать режимы последовательно.

### Первый сертификат для HTTPS

Пропустите этот блок, если HTTPS уже работает. Выпуск с нуля меняет файлы
удостоверяющего центра и нужен только для нового стенда.

```bash
export HELPDESK_CA_DIR="$PWD/.local/ca"
umask 077
if [ ! -e "$HELPDESK_CA_DIR" ]; then
  mkdir -p "$HELPDESK_CA_DIR/issued"
  touch "$HELPDESK_CA_DIR/index.txt"
  printf '1000\n' > "$HELPDESK_CA_DIR/serial"
  printf '1000\n' > "$HELPDESK_CA_DIR/crlnumber"
  openssl req -new -x509 -newkey rsa:3072 -nodes -days 365 \
    -subj '/CN=Helpdesk training CA' -config infra/tls/openssl-ca.cnf \
    -extensions ca_cert -keyout "$HELPDESK_CA_DIR/ca.key" -out "$CA"
fi
mkdir -p .local/tls

issue_tls() {
  openssl req -new -newkey rsa:2048 -nodes -subj '/CN=helpdesk.test' \
    -keyout .local/tls/server.next.key -out "$HELPDESK_CA_DIR/server.csr" &&
  openssl ca -batch -notext -config infra/tls/openssl-ca.cnf -extensions server_cert \
    -in "$HELPDESK_CA_DIR/server.csr" -out .local/tls/server.next.crt &&
  openssl verify -purpose sslserver -verify_hostname localhost \
    -CAfile "$CA" .local/tls/server.next.crt &&
  test "$(openssl pkey -in .local/tls/server.next.key -pubout)" = \
    "$(openssl x509 -in .local/tls/server.next.crt -noout -pubkey)" &&
  sudo chgrp 101 .local/tls .local/tls/server.next.key .local/tls/server.next.crt &&
  chmod 750 .local/tls &&
  chmod 640 .local/tls/server.next.key .local/tls/server.next.crt &&
  mv .local/tls/server.next.key .local/tls/server.key &&
  mv .local/tls/server.next.crt .local/tls/server.crt
}
if [ ! -e .local/tls/server.key ] && [ ! -e .local/tls/server.crt ]; then
  issue_tls
fi
chmod 644 "$CA"
```

- `umask 077` ограничивает права новых файлов. `touch` создаёт журнал УЦ, `printf >` записывает начальные шестнадцатеричные номера сертификатов и CRL. Эти строки выполняются **только при создании пустого УЦ**.
- Первый `openssl req -x509` создаёт самоподписанный CA. `-newkey` генерирует ключ, `-nodes` оставляет его без парольного шифрования, `-days` задаёт срок, `-subj` — имя, `-config` и `-extensions` — профиль, `-keyout` и `-out` — места записи.
- Второй `req` создаёт ключ сервера и запрос CSR. `openssl ca` подписывает запрос профилем `server_cert`. `-batch` убирает диалог, `-notext` оставляет PEM. `verify` проверяет цепочку, назначение и имя. `&&` прерывает последовательность при ошибке.
- `test` сравнивает открытые ключи из подготовленных файлов. `chgrp 101` выбирает группу Nginx, `chmod 750/640` даёт ей обход каталога и чтение пары, `mv` устанавливает подготовленные файлы. `644` применяется только к публичному сертификату УЦ, который читает Prometheus. Блок сохраняет существующую пару сервера. Для её замены используйте `issue_tls` в разделе №7. [Инструкция УЦ](tls.md).

## №2. Запуск и здравие системы

Этот блок можно выполнять сразу на уже запущенном стенде. Он не использует
`dc`, `$CA` или `$URL`. Если в новом терминале выбран другой Docker Engine,
сначала [выберите Engine Ubuntu](#подготовка-ubuntu).

```bash
mkdir -p reports
set -o pipefail
docker compose ps | tee reports/02-containers.txt
curl -fsSi --cacert .local/ca/ca.crt https://localhost:8443/ | tee reports/02-hello.txt
docker compose exec -T api-1 python -c "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:8000/health', timeout=5).read().decode())"
docker compose exec -T api-1 python -c "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:8000/ready', timeout=5).read().decode())"
```

Если контейнеров ещё нет и это первый запуск, выполните
`docker compose up -d --build --wait --wait-timeout 180`. `up` создаёт или обновляет ресурсы, `-d` оставляет контейнеры в фоне, `--build` собирает образ, `--wait` ждёт проверок состояния, `--wait-timeout` ограничивает ожидание секундами.

`mkdir -p` создаёт папку отчётов, `set -o pipefail` сохраняет ошибки команд перед `tee`. `ps` показывает состояния и опубликованные порты, `tee` дублирует вывод в файл. `curl -fsSi` сообщает об ошибочном HTTP-коде, скрывает прогресс, показывает ошибки и заголовки. `--cacert` проверяет доверие к учебному УЦ. `exec -T` запускает Python в контейнере без TTY, `python -c` делает внутренний HTTP GET. `127.0.0.1:8000` здесь относится к API-контейнеру.

Сохраните `200`, `{"message":"Hello World"}` и `X-Instance`. Штатный набор — восемь контейнеров: Nginx, HAProxy, API ×2, Worker, PostgreSQL, Redis, RabbitMQ. Четыре компонента базового этапа присутствуют в этой конфигурации. `/health` отвечает `ok`, `/ready` — `ready` из контейнера. Через HAProxy эти служебные пути возвращают `404`.

## №3. Заявка, Redis и RabbitMQ

Перед этим заданием задайте функции и переменные из блока
[«Подготовка терминала»](#подготовка-терминала), если их ещё нет в этой сессии.

```bash
dc down
load up -d --build --wait api-1 api-2 worker haproxy
curl -fsSi "$LOAD_URL/"
python3 scripts/check_api.py "$LOAD_URL"
load logs --since 5m api-1 api-2 worker | grep -E 'ticket_read|event_processed' | tee reports/03-events.txt
```

`down` удаляет контейнеры/сети и сохраняет тома. Выбор сервисов в `load up` поднимает зависимости без Nginx. HTTP доступен только на loopback. `check_api.py` создаёт три тестовые учётные записи и заявку, проверяет 401/403/409, смену роли, статусы и заголовок экземпляра. `logs --since 5m` выводит пять последних минут, `grep -E` отбирает строки двух типов. По напечатанному ID найдите одно создание и две смены статуса.

Заведите одного известного тестового владельца и запомните его для последующих разделов. Для повторного запуска используйте новое имя или прежнего пользователя с его паролем.

```bash
export OWNER="defense-$(openssl rand -hex 4)"
export OWNER_PW="$(openssl rand -hex 18)"
jq -n --arg name "$OWNER" --arg pass "$OWNER_PW" '{username:$name,password:$pass,role:"user"}' |
  curl -fsS -u "$BOOTSTRAP_ADMIN_USERNAME:$BOOTSTRAP_ADMIN_PASSWORD" --json @- "$LOAD_URL/users"
TICKET=$(curl -fsS -u "$OWNER:$OWNER_PW" \
  --json '{"title":"Проверка принтера","description":"Данные учебного стенда"}' "$LOAD_URL/tickets" | jq -er .id)
export TICKET
load exec -T redis redis-cli DEL "ticket:$TICKET"
curl -fsS -u "$OWNER:$OWNER_PW" "$LOAD_URL/tickets/$TICKET" | jq '{id,status}'
curl -fsS -u "$OWNER:$OWNER_PW" "$LOAD_URL/tickets/$TICKET" | jq '{id,status}'
load exec -T redis redis-cli TTL "ticket:$TICKET"
load exec -T redis redis-cli DEL "ticket:$TICKET"
curl -fsS -u "$OWNER:$OWNER_PW" "$LOAD_URL/tickets" | jq '[.[].id]'
load exec -T redis redis-cli TTL "ticket:$TICKET"
curl -fsS -u "$OWNER:$OWNER_PW" "$LOAD_URL/tickets/$TICKET" >/dev/null
curl -fsS -u "$BOOTSTRAP_ADMIN_USERNAME:$BOOTSTRAP_ADMIN_PASSWORD" \
  -X PATCH --json '{"status":"in_progress"}' "$LOAD_URL/tickets/$TICKET" | jq '{id,status}'
load exec -T redis redis-cli TTL "ticket:$TICKET"
curl -fsS -u "$OWNER:$OWNER_PW" "$LOAD_URL/tickets/$TICKET" | jq '{id,status}'
load logs --since 10m api-1 api-2 worker | grep "\"ticket_id\": $TICKET,"
load exec -T rabbitmq rabbitmqctl list_queues name durable messages_ready messages_unacknowledged consumers
```

- `$(...)` сохраняет вывод. `jq -n --arg` строит JSON с корректным экранированием, `--json @-` читает его из stdin, `--json` с телом по умолчанию делает POST, `-X PATCH` меняет метод. `-u` передаёт тестовую пару Basic. `jq -er .id` извлекает ID или завершится ошибкой, `jq '{id,status}'` оставляет диагностические поля, `jq '[.[].id]'` собирает ID. `>/dev/null` скрывает тело контрольного запроса.
- `DEL` удаляет только указанный ключ. После двух GET журнал должен показать PostgreSQL и Redis. `TTL` после прогрева сразу около 60 с. После удаления ключа и запроса списка ожидается `-2`, потому что список не наполняет кэш карточки. После прогрева и PATCH ключ опять отсутствует. Следующий GET даёт `in_progress` и заново наполняет кэш.
- `rabbitmqctl list_queues` показывает постоянство очереди, ожидающие сообщения, сообщения без ACK и число потребителей. На спокойном стенде у `ticket.events` один Worker и ноль ожидающих/неподтверждённых после обработки. Сопоставьте это с `event_processed` по нужному ID. Один ноль не доказывает обработку конкретной заявки.

## №4. Сети и firewall

В примере активен `load`, на штатном стенде можно подставить `dc`. Выполняйте на Linux-хосте Engine с iptables.

```bash
docker network ls --filter "label=com.docker.compose.project=$P"
docker network inspect "$P"_data "$P"_messages
sudo iptables -S DOCKER-USER
cat /proc/sys/net/bridge/bridge-nf-call-iptables
PG=$(load ps -q postgres)
REDIS=$(load ps -q redis)
API=$(load ps -q api-1)
WORKER=$(load ps -q worker)
BROKER=$(load ps -q rabbitmq)
APP_IMAGE=$(docker inspect --format '{{.Config.Image}}' "$API")
ip_of() { docker inspect --format "{{(index .NetworkSettings.Networks \"$2\").IPAddress}}" "$1"; }
fw() { sudo env DOCKER_HOST="${DOCKER_HOST:-unix:///var/run/docker.sock}" sh infra/firewall/data-network.sh "$1" "$P"; }
probe() {
  docker run --rm --network "container:$1" "$APP_IMAGE" python -c \
    'import socket,sys; socket.create_connection((sys.argv[1],int(sys.argv[2])), 2).close(); print("TCP OK")' "$2" "$3"
}
PG_IP=$(ip_of "$PG" "$P"_data)
REDIS_IP=$(ip_of "$REDIS" "$P"_data)
BROKER_IP=$(ip_of "$BROKER" "$P"_messages)
```

`network ls --filter` выбирает проект, `network inspect` показывает состав сетей. `iptables -S` проверяет наличие цепочки, `cat` печатает bridge-настройку, ожидается `1`. `ps -q` отдаёт ID, `inspect --format` извлекает имя образа и адреса. `fw` запускает скрипт от root и сохраняет адрес Docker Engine, в том числе нестандартный сокет в WSL. `probe` запускает краткоживущий контейнер в сетевом пространстве указанного сервиса. `--rm` удаляет его после выхода. Python открывает TCP-соединение по IP с тайм-аутом 2 с, поэтому результат не зависит от DNS.

```bash
probe "$REDIS" "$PG_IP" 5432
probe "$PG" "$REDIS_IP" 6379
fw apply
fw status | tee reports/04-before.txt
probe "$API" "$PG_IP" 5432
probe "$API" "$REDIS_IP" 6379
probe "$API" "$BROKER_IP" 5672
probe "$WORKER" "$BROKER_IP" 5672
probe "$REDIS" "$PG_IP" 5432
probe "$PG" "$REDIS_IP" 6379
probe "$WORKER" "$PG_IP" 5432
fw status | tee reports/04-after.txt
fw apply
fw remove
probe "$REDIS" "$PG_IP" 5432
probe "$PG" "$REDIS_IP" 6379
```

Первые два соединения до правил проходят. `apply` добавляет правила проекта, `status` печатает счётчики. Четыре разрешённых `probe` после `apply` дают `TCP OK`. Следующие три команды выполняются отдельно и **должны** завершиться ошибкой. Для двух прямых соединений PostgreSQL/Redis сравните оба счётчика `DROP`. Worker→PostgreSQL проверяет отдельную изоляцию сети. `remove` удаляет только цепочку проекта, два контрольных соединения снова проходят. Повторный `apply` заменяет правила и может обнулить счётчики. После перезапуска Docker либо пересоздания PostgreSQL/Redis перечитайте IP, повторите `apply` и тот же тест. При запуске Kind используйте имя проекта `helpdesk-kind`. [Docker и iptables](https://docs.docker.com/engine/network/firewall-iptables/).

## №5. Сбои, перезапуск, резервные копии и показатели

### Проверка деградации зависимостей

На тестовом стенде `load` уже есть заявка `$TICKET`. Каждый сбой испытывайте отдельно. `stop` останавливает выбранный сервис вручную, `start` запускает существующий контейнер. Между опытами дождитесь спрямления журналов и успешного запроса.

```bash
load stop redis
curl -fsS -u "$OWNER:$OWNER_PW" "$LOAD_URL/tickets/$TICKET" | jq '{id,status}'
load logs --since 2m api-1 api-2 | grep -E 'cache_read_failed|ticket_read'
load start redis

load stop postgres
for path in health ready; do
  load exec -T api-1 python -c \
    'import sys; from urllib.request import urlopen; from urllib.error import HTTPError; exec("try: print(urlopen(sys.argv[1], timeout=8).status)\nexcept HTTPError as error: print(error.code)")' \
    "http://127.0.0.1:8000/$path"
done
curl -sS -o /dev/null -w '%{http_code}\n' "$LOAD_URL/"
load start postgres

load stop rabbitmq
LOST=$(curl -fsS -u "$OWNER:$OWNER_PW" --json '{"title":"Проверка сбоя брокера","description":"Данные учебного стенда"}' \
  "$LOAD_URL/tickets" | jq -er .id)
curl -fsS -u "$OWNER:$OWNER_PW" "$LOAD_URL/tickets/$LOST" | jq '{id,status}'
load logs --since 2m api-1 api-2 worker | grep -E 'event_publish_failed|worker_broker_unavailable'
load start rabbitmq
```

- После отключения Redis чтение даёт 200 и журнал `data_source=postgresql`. `grep` помогает найти предупреждение. Измените только одну зависимость за раз.
- `for` по очереди передаёт в диагностический Python два URL. `HTTPError` позволяет вывести код ошибочного ответа. При остановке PostgreSQL получаем `200` на `/health` и `503` на `/ready`. Повторите внешний GET после исключения обеих реплик HAProxy, ожидается `503`. `curl -o /dev/null -w` показывает только статус, `-f` здесь не нужен. После `start` повторяйте контрольный запрос до `200`.
- `LOST` — номер заявки, которую API записал при недоступном брокере. Её чтение проходит. Журнал должен показывать `event_publish_failed` с этим ID. После запуска брокера дождитесь готовности и повторите POST с другим заголовком. Найдите `event_processed` для **нового** ID. Событие первой заявки может быть пропущено, потому что БД и брокер не участвуют в общей транзакции.

### Очередь переживает пересоздание

```bash
load stop worker
DURABLE=$(curl -fsS -u "$OWNER:$OWNER_PW" --json '{"title":"Проверка очереди","description":"Данные учебного стенда"}' \
  "$LOAD_URL/tickets" | jq -er .id)
load exec -T rabbitmq rabbitmqctl list_queues name durable messages_ready messages_unacknowledged
load up -d --force-recreate --wait rabbitmq
load exec -T rabbitmq rabbitmqctl list_queues name durable messages_ready messages_unacknowledged
load start worker
load logs --since 3m worker | grep "\"ticket_id\": $DURABLE,"
```

Пока Worker остановлен, API публикует событие, `messages_ready` растёт. `--force-recreate` заменяет контейнер брокера с тем же именованным томом. После готовности сообщение ожидает. После запуска Worker дождитесь строки `event_processed` и повторите `list_queues`. Для доказательства приложите ID, два состояния очереди и запись обработки.

### Автоматический перезапуск и MTTR

`stop` удобен для имитации недоступности, но ручная остановка подавляет автоперезапуск. Чтобы проверить `restart: unless-stopped`, завершите основной процесс **изнутри тестового контейнера** и наблюдайте счётчик. Для опытов с Nginx и HAProxy по HTTPS переключитесь через `load down` и `dc up -d --wait`. В следующем блоке команды запускаются **по одной**, после каждой ждите полного восстановления.

```bash
dc exec -T api-1 sh -c 'kill -TERM 1'
dc exec -T worker sh -c 'kill -TERM 1'
dc exec -T redis redis-cli shutdown nosave
dc exec -T postgres sh -ec 'su-exec postgres pg_ctl stop -D "$PGDATA" -m fast'
dc exec -T rabbitmq rabbitmqctl stop
dc exec -T haproxy sh -c 'kill -TERM 1'
dc exec -T nginx nginx -s quit
```

`kill -TERM 1` посылает корректный сигнал главному процессу контейнера. `redis-cli shutdown nosave` останавливает тестовый Redis без сохранения кэша. `su-exec postgres` меняет пользователя, `pg_ctl stop -D` указывает каталог БД, `-m fast` быстро завершает сессии, сохраняя согласованность PostgreSQL. `rabbitmqctl stop` останавливает узел. `nginx -s quit` просит Nginx завершиться штатно. Ошибка `exec` при исчезновении контейнера возможна, оценивать успех нужно по восстановлению сервиса.

```bash
SERVICE=api-1
CID=$(dc ps -q "$SERVICE")
date -u +%FT%TZ
docker inspect --format 'restart={{.RestartCount}} running={{.State.Running}} {{if .State.Health}}health={{.State.Health.Status}}{{end}}' "$CID"
curl -sS --max-time 8 --cacert "$CA" -o /dev/null -w '%{http_code}\n' "$URL/"
```

Подставьте сервис в `SERVICE`. Снимите `date -u` и `inspect` до воздействия и повторите после него. `--format` выводит число перезапусков, состояние и healthcheck. `--max-time` ограничивает один запрос. При одном сбойном API внешний ответ может оставаться 200, тогда запишите **отсутствие наблюдаемого простоя** и замерьте готовность именно этого экземпляра внутренним `/ready` из №2. Для Worker контроль восстановления — обработка новой заявки, для Redis — новый cache hit, для брокера — доставка, для PostgreSQL — `/ready` и чтение записей, для прокси — успешный внешний запрос. Nginx ограничивает частоту проверок по IP. Для точных частых замеров используйте внутренние проверки либо выдерживайте лимит.

| Показатель | Как посчитать и что сдавать |
|---|---|
| MTTR ≤ 5 минут после отказа процесса | Сумма интервалов между отказом и первым подтверждённым восстановлением, делённая на число опытов. Приложите исходные времена, контрольную операцию и ошибку измерения от частоты опроса |
| MTBF 168 часов | Время наблюдаемой работы между отказами по заранее фиксированному определению отказа. Из нескольких секунд лабораторного отказа показатель 168 часов не выводится. При нуле отказов укажите длительность наблюдения и «цель не подтверждена» |
| RPO ≤ 24 часов | Время отказа минус время последней восстановимой копии/точки данных. Покажите дату архива и фактически восстановленные записи. Расписание само по себе цель не доказывает |
| CLI | Впишите формулировку преподавателя, единицы, цель и исполненный тест |
| Время restore | Отдельный замер из `elapsed_seconds`. Не смешивайте с перезапуском PostgreSQL |

Шаблон строки для отчёта. Компонент, воздействие, UTC начала, первый успешный тест, длительность, запросы, доступные во время сбоя, номера логов/скриншотов.

### Backup, retention и восстановление

Выберите закрытую контрольную заявку. Установите `CONTROL_ID` по выводу `check_api.py`, например `1` на чистой БД. Резервное копирование выполняйте на Linux, где Unix-права bind-mount совпадают с правами пользователя.

```bash
CONTROL_ID=1
mkdir -p -m 700 backups
export BACKUP_UID="$(id -u)" BACKUP_GID="$(id -g)"
dc exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT count(*) AS users FROM users" -c "SELECT count(*) AS tickets FROM tickets"'
dc exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT id, status FROM tickets WHERE id = $1"' check "$CONTROL_ID"
dc --profile jobs run --rm -T backup
ls -l backups
ARCHIVE=$(find backups -maxdepth 1 -name 'tickets-*.dump' -printf '%f\n' | sort | tail -n 1)
dc --profile jobs run --rm -T backup bash /scripts/restore.sh "/backups/$ARCHIVE" \
  "tickets_restore_$(date -u +%Y%m%d%H%M%S)" "$CONTROL_ID" | tee reports/05-restore.txt
TZ=UTC stat -c '%y %s %n' "backups/$ARCHIVE"
sha256sum "backups/$ARCHIVE"
```

- `mkdir -m 700` ограничивает доступ к новому каталогу, `id -u/-g` возвращают UID/GID для контейнера задания. `psql -U/-d/-c` выбирает пользователя, БД и SQL. Во втором вызове `sh -c` имя `check` занимает `$0`, проверенный числовой ID передаётся как `$1`. Вывод нужен до снятия копии.
- `--profile jobs` включает вспомогательный сервис, `run --rm -T` создаёт одноразовый контейнер. Скрипт пишет архив на хост. `ls -l` показывает файлы, `find -maxdepth 1` выбирает только имя архивов верхнего уровня, `sort | tail -n 1` берёт последнее имя по UTC-штампу.
- `restore.sh` получает путь внутри контейнера, **новое** имя БД и ID. `date -u +…` генерирует суффикс. Сравните количества, ID, статус. `stat -c` выводит UTC-время изменения, размер и имя, `sha256sum` — контрольную сумму архива. Проверьте копию на отдельном носителе повторным `sha256sum` по её пути и сопоставьте хеши.
- Для теста retention сделайте восемь успешных копий в **тестовом** каталоге с разными секундами. Проверьте `find backups -maxdepth 1 -name 'tickets-*.dump' | wc -l`. `wc -l` считает строки, ожидается 7. Зафиксируйте список архивов, затем запустите `dc --profile jobs run --rm -T -e PGHOST=invalid-db.invalid backup`. `-e` временно меняет адрес для одного задания. Оно должно завершиться ошибкой и не поменять список успешных архивов.
- Ежедневный запуск задаётся в crontab пользователя с доступом к Docker. `crontab -e` открывает редактор, `crontab -l` показывает установленное расписание. Пример ниже запускает в 03:00, `bash -o pipefail -c` сохраняет ошибку backup при передаче вывода в `systemd-cat`, который пишет в journald с тегом. `journalctl -t ticketservice-backup --since today` извлекает записи этого задания за сегодня. Для конкретного теста можно выполнить команду из cron вручную и отдельно убедиться, что расписание установлено.

```cron
0 3 * * * /bin/bash -o pipefail -c 'cd /srv/ticketservice && docker compose -p helpdesk-check --profile jobs run --rm -T backup 2>&1 | systemd-cat -t ticketservice-backup'
```

Подставьте абсолютный путь и имя проекта. Cron читает `.env` и не наследует интерактивный экспорт, поэтому UID/GID и параметры БД должны быть доступны и при запуске по расписанию. [Практика резервного копирования в репозитории](application.md).

## №6. Два экземпляра, отказ и Locust

### Вариант Compose

```bash
dc down
load up -d --wait api-1 api-2 worker haproxy
for n in {1..10}; do curl -fsSi "$LOAD_URL/" | grep -i '^x-instance:'; done
load stop api-1
for n in {1..10}; do curl -sSi "$LOAD_URL/" | grep -Ei '^HTTP/|^x-instance:'; sleep 1; done
load start api-1
for n in {1..10}; do curl -sSi "$LOAD_URL/" | grep -Ei '^HTTP/|^x-instance:'; sleep 1; done
```

После готовности обоих экземпляров первая серия показывает оба `X-Instance`. `for` повторяет запрос, `grep -i` ищет заголовок без учёта регистра, `-E` позволяет искать статус и экземпляр. `sleep 1` даёт время проверкам здоровья. После остановки пять подряд успешных ответов должны быть от `api-2`. Запишите переходные ошибки, если они были. После `start` оба имени снова встречаются. Для проверки исключения по **readiness** остановите PostgreSQL по №5, покажите успешный внутренний `/health` и недоступный `/ready`, затем восстановите БД.

### Вариант Kubernetes kind

Запускайте команды на ревизии с исправленным `infra/kind/connect.sh`. В исходном `b096ac1` случайные аргументы `+` в строке поиска Prometheus прерывают подготовку Secret.

```bash
load down
kind create cluster --config infra/kind/cluster.yml --wait 120s
kd() { docker compose -p helpdesk-kind -f docker-compose.yml -f compose.kind.yml "$@"; }
kube() { kubectl --context kind-helpdesk-pods -n helpdesk "$@"; }
kd up -d --wait postgres redis rabbitmq
sh infra/kind/connect.sh
docker build -t helpdesk-kind-app:local .
kind load docker-image helpdesk-kind-app:local --name helpdesk-pods
kube apply -f infra/kind/api.yml
kube rollout status deployment/api-1 --timeout=90s
kube rollout status deployment/api-2 --timeout=90s
kd up -d --wait
kube get pods,services -o wide
```

- `kind create cluster` берёт описанную одноузловую конфигурацию. `kd` выбирает нужные Compose-файлы, `kube` фиксирует context и namespace.
- `sh infra/kind/connect.sh` подключает ноду к сетям данных и сообщений, получает адреса сервисов и HAProxy, создаёт namespace и обновляет Kubernetes Secret. Токены и Secret не выводите в отчёт.
- `docker build -t` строит тег из текущего каталога, `kind load docker-image` импортирует его в containerd ноды. `kubectl apply` создаёт две Deployment и два NodePort. `rollout status` ждёт готовности, `get -o wide` печатает поды, ноду, сервисы и порты.
- Проверьте оба `X-Instance` через `curl -fsSi --cacert "$CA" "$URL/"`, соблюдая WAF. `kube scale deployment/api-1 --replicas=0` выключает один под. Дождитесь его удаления в `kube get pods`, повторите GET, ожидается `api-2`. `kube scale deployment/api-1 --replicas=1` возвращает под. После `rollout status` и успешных проверок HAProxy оба имени возвращаются. `30081/30082` существуют внутри kind, на внешнем хосте сопоставление этих портов не задано.
- После пересоздания зависимостей или подключения мониторинга из [инструкции kind](kind.md) обновите Secret тем же скриптом и вызовите `kube rollout restart deployment`. `rollout restart` пересоздаёт поды, чтобы они получили новые переменные. Для выключения `kind delete cluster --name helpdesk-pods` удаляет тестовую ноду, затем `kd down` снимает Compose-часть.

### Locust и статистика HAProxy

Для Compose используйте `load`. Если преподавателю нужны отчёты **на подах**, подготовьте отдельный loopback-вход из блока ниже. Внешний HTTPS-вход и его WAF остаются в штатной конфигурации.

```bash
python3 -m venv .local/locust-venv
.local/locust-venv/bin/python -m pip install locust==2.37.5
export LOCUST_TICKET_USER="$OWNER" LOCUST_TICKET_PASSWORD="$OWNER_PW" LOCUST_TICKET_ID="$TICKET"
hap_metrics() {
  load exec -T api-2 python -c "from urllib.request import urlopen; print(urlopen('http://haproxy:8404/metrics', timeout=5).read().decode())"
}
run_load() {
  local scenario="$1"
  export LOCUST_INSTANCE_CSV="$PWD/reports/$scenario-instances.csv"
  hap_metrics > "reports/$scenario-haproxy-before.txt"
  .local/locust-venv/bin/locust -f load/locustfile.py --headless -u 10 -r 10 -t 2m \
    --host "$LOAD_URL" --csv "reports/$scenario" --html "reports/$scenario.html"
  hap_metrics > "reports/$scenario-haproxy-after.txt"
}

load stop api-1
run_load one
load start api-1
# Дождитесь двух X-Instance по проверке выше.
run_load two
# Во втором терминале через 60 секунд от начала следующего прогона остановите api-1.
run_load failover
load start api-1
```

- `venv` создаёт изолированное окружение, `pip install` ставит указанную версию. Тестовые переменные указывают владельца и одну карточку для всех трёх прогонов. `hap_metrics` читает внутренний Prometheus endpoint HAProxy через `api-2`, который не останавливаем в этих опытах.
- `local` ограничивает имя сценария телом функции. `>$file` сохраняет снимок счётчиков до/после. `-f` указывает сценарий, `--headless` отключает UI, `-u 10` задаёт 10 пользователей, `-r 10` — скорость их запуска, `-t 2m` — две минуты. `--host` задаёт адрес, `--csv` и `--html` сохраняют отчёты. Отдельный файл со статистикой `X-Instance` пишет сам Locust.
- В режиме `failover` во втором терминале выполните `docker compose -p helpdesk-check -f docker-compose.yml -f load/compose.yaml stop api-1` примерно на 60-й секунде. Зафиксируйте фактическое время. Для режима Kind применяйте `scale deployment/api-1` вместо `stop/start`, а снимки метрик снимайте из контейнера в одной сети с HAProxy.
- Снимите общий RPS, p95 в мс, долю ошибок `100 × failures / requests` и число успешных ответов от каждого экземпляра. Для распределения попыток сравните дельты серверных счётчиков HAProxy. Сохраняйте одинаковые тестовые данные, настройки и длительность. Отличие результатов само по себе не доказывает ускорение, если ограничение находится в PostgreSQL, CPU или проверке паролей.

| Сценарий | RPS | p95, мс | Ошибки, % | api-1/api-2 | Время отключения |
|---|---:|---:|---:|---|---|
| Один | — | — | — | — | до начала |
| Два | — | — | — | — | — |
| Отказ | — | — | — | — | фактическое UTC |

#### Нагрузка на поды через выделенный loopback-вход

Выполняйте на изолированном kind-стенде с двумя готовыми подами. Тестовый HAProxy будет сам устанавливать адрес клиента только на время проверки. Backend, алгоритм и health checks остаются такими же, как при HTTPS. Поскольку пересоздание HAProxy может изменить его адрес в сети kind, обновите Secret и дождитесь rollout до начала измерения.

```bash
awk '{print} /http-request del-header X-Real-IP unless from_nginx/ {print "    http-request set-header X-Real-IP %[src] unless from_nginx"}' +  infra/haproxy/haproxy.cfg > .local/kind-load-haproxy.cfg
cat > .local/kind-load.yaml <<'YAML'
services:
  haproxy:
    ports:
      - "127.0.0.1:8000:8080"
    volumes:
      - ./.local/kind-load-haproxy.cfg:/usr/local/etc/haproxy/haproxy.cfg:ro
YAML
kload() { docker compose -p helpdesk-kind -f docker-compose.yml -f compose.kind.yml -f .local/kind-load.yaml "$@"; }
kload up -d --no-deps --force-recreate haproxy
sh infra/kind/connect.sh
kube rollout restart deployment
kube rollout status deployment/api-1 --timeout=90s
kube rollout status deployment/api-2 --timeout=90s
curl -fsSi "$LOAD_URL/"
```

`awk` копирует конфигурацию и добавляет правило, которое ставит `X-Real-IP` по фактическому адресу для тестовых обращений не от Nginx. HAProxy по-прежнему удаляет пришедший от такого клиента заголовок перед установкой своего. Here-document `cat <<'YAML'` пишет локальный override. `kload` подключает его последним, `--no-deps` затрагивает только HAProxy, `--force-recreate` гарантирует замену контейнера. Следуйте обычным шагам создания тестового владельца и заявки, а затем тем же трём прогонам Locust. Снимки вместо `hap_metrics` можно брать командой ниже из Nginx в общей сети edge. Для остановки/возврата экземпляра используйте `kube scale` и дождитесь прекращения/возобновления готовности по описанному сценарию kind.

```bash
hap_metrics() { kd exec -T nginx curl -fsS http://haproxy:8404/metrics; }
kd up -d --no-deps --force-recreate haproxy
sh infra/kind/connect.sh
kube rollout restart deployment
```

Первая строка переопределяет функцию для **времени замеров**. Остальные три выполняются **после всех замеров**, чтобы возвратить конфиг HAProxy без loopback-порта, обновить доверенный адрес и заново запустить поды. Затем проверьте `kd ps`, оба rollout и штатный HTTPS. На хосте оставляйте либо Compose-режим нагрузочного теста, либо этот режим kind, чтобы порт 8000 был свободен.

## №7. Учётные записи, доступ по ролям и IP, HTTPS и CRL

Сценарий `check_api.py` в №3 проверяет основной набор ролей. Прогоните дополнительно следующие контрольные точки и записывайте **HTTP-статус и фактическую роль**. Для HTTP Basic пароль передаётся только в отдельном loopback-тесте или через HTTPS. Для ручной демонстрации на HTTPS используйте Swagger UI по `/docs`, кнопку **Authorize** и паузу после десяти запросов. Полный сценарий выдаёт больше десяти запросов быстро, поэтому штатный WAF ограничит его.

| Контроль | Ожидание |
|---|---|
| Неавторизованный `GET /tickets` | 401 и `WWW-Authenticate: Basic` |
| Администратор создаёт `user`, `support` и при необходимости второго `admin` | 201, ответ содержит ID, имя, роль |
| Обычный пользователь пытается создать аккаунт или изменить роль | 403 |
| Автор читает свою карточку, посторонний пользователь после прогрева карточки поддержкой читает чужую | 200 и 403 соответственно. Чужой ID отсутствует в списке |
| User, support и admin создают заявки | 201, `author_id` определяется учётной записью из Basic |
| Support и admin читают чужие заявки и меняют статус по порядку | 200. User на PATCH получает 403. Пропущенный переход даёт 409 |
| Повышение постороннего user до support | Следующее чтение ранее запрещённой карточки даёт 200 |
| Повтор имени и понижение последнего администратора | 409. Отдельно проверьте, что пароли и хеши отсутствуют в ответах |

Для дополнительных действий используйте тот же шаблон `curl -u USER:PW -X PATCH --json …` из №3. Ответы `/users` выдаются только по POST и PATCH. Значение роли для последнего теста меняется через `PATCH /users/ID/role` с телом `{"role":"support"}`. Проверку пароля в БД делайте по булеву признаку, не распечатывая хеши.

```bash
load exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT role, count(*), bool_and(left(password_hash,9) = chr(36) || '\''argon2id'\'') AS argon2id FROM users GROUP BY role"'
load down
dc up -d --wait
dc ps
for path in health ready metrics; do
  curl -sS --cacert "$CA" -o /dev/null -w "$path %{http_code}\n" "$URL/$path"
done
```

SQL проверяет начало хеша как булево и группирует по роли. `chr(36)` формирует знак доллара, `left(…,9)` берёт префикс `$argon2id`, `bool_and` требует совпадение для всех строк группы. `dc ps` показывает опубликованный порт Nginx. `for` опрашивает три внутренних пути через публичный вход, все три должны дать 404. При отдельно запущенном мониторинге Grafana публикуется по HTTPS на loopback, Graylog имеет отдельную локальную панель HTTP на 9000. Порты API, PostgreSQL, Redis, RabbitMQ, Prometheus и HAProxy для основного внешнего входа не опубликованы.

### ACL и подстановка адреса клиента

На отдельном Compose-стенде создайте два временных клиента в сети edge. Они подключаются к тому же TLS listener, но имеют разные реальные IP. В уже настроенном Linux-стенде можно вместо них использовать две настоящие тестовые машины, если Nginx видит их разные адреса.

```bash
EDGE="$P"_edge
NGINX_ID=$(dc ps -q nginx)
CLIENT_IMAGE=$(docker inspect --format '{{.Config.Image}}' "$NGINX_ID")
docker run -d --name "$P-client-a" --network "$EDGE" --mount "type=bind,source=$CA,target=/tmp/ca.crt,readonly" \
  --entrypoint sleep "$CLIENT_IMAGE" 1200
docker run -d --name "$P-client-b" --network "$EDGE" --mount "type=bind,source=$CA,target=/tmp/ca.crt,readonly" \
  --entrypoint sleep "$CLIENT_IMAGE" 1200
edge_ip() { docker inspect --format "{{(index .NetworkSettings.Networks \"$EDGE\").IPAddress}}" "$1"; }
IP_A=$(edge_ip "$P-client-a")
IP_B=$(edge_ip "$P-client-b")
NGINX_IP=$(edge_ip "$NGINX_ID")
edge_get() {
  local client="$1"; shift
  docker exec "$P-client-$client" curl -sS --cacert /tmp/ca.crt \
    --resolve "localhost:8443:$NGINX_IP" -o /dev/null -w '%{http_code}\n' "$@" https://localhost:8443/
}
ALLOWED_CLIENT_CIDRS="$IP_A/32" dc up -d --wait api-1 api-2
edge_get a
edge_get b
edge_get b -H "X-Real-IP: $IP_A"
dc up -d --wait api-1 api-2
```

- `docker run -d --name --network` создаёт по контейнеру с известным именем. Публичный CA монтируется read-only, `--entrypoint sleep` удерживает контейнеры активными 1200 с. `edge_ip` берёт их фактические адреса. `local` и `shift` выделяют имя клиента, остаток передаётся curl.
- `--resolve` фиксирует IP назначения, сохраняя проверяемое TLS-имя `localhost`. `-H` передаёт контрольный заголовок. Переменная `ALLOWED_CLIENT_CIDRS` при первом пересоздании ограничивается одним клиентским адресом, затем последний `up` возвращает обычную конфигурацию из `.env`. Если параметр уже экспортирован в сессии, сначала убедитесь, что его значение соответствует обычной конфигурации.
- Для A ожидается 200, для B — 403 от приложения. Попытка B передать заголовок с адресом A всё равно даёт 403. Сверьте Nginx access log и разные IP. Проверяйте эти три запроса в свежем окне WAF. Контейнеры можно оставить до теста №8.

### Плановая замена и отзыв

```bash
live_cert() {
  openssl s_client -connect 127.0.0.1:8443 -servername localhost \
    -CAfile "$CA" -verify_return_error </dev/null |
    openssl x509 -noout -serial -dates -subject
}
live_cert | tee reports/07-tls-before.txt
cp .local/tls/server.crt "$HELPDESK_CA_DIR/revoked-server.crt"
issue_tls
dc exec -T nginx nginx -t
dc exec -T nginx nginx -s reload
live_cert | tee reports/07-tls-after.txt
openssl ca -config infra/tls/openssl-ca.cnf \
  -revoke "$HELPDESK_CA_DIR/revoked-server.crt" -crl_reason keyCompromise
openssl ca -config infra/tls/openssl-ca.cnf -gencrl -out "$HELPDESK_CA_DIR/ca.crl"
openssl verify -crl_check -CAfile "$CA" -CRLfile "$HELPDESK_CA_DIR/ca.crl" "$HELPDESK_CA_DIR/revoked-server.crt"
openssl verify -crl_check -CAfile "$CA" -CRLfile "$HELPDESK_CA_DIR/ca.crl" .local/tls/server.crt
```

- `s_client -connect` открывает живое TLS-соединение, `-servername` передаёт SNI, `-verify_return_error` завершает проверку при проблеме доверия. `</dev/null` закрывает stdin. `openssl x509 -noout -serial -dates -subject` печатает реквизиты без PEM. При изменённом HTTPS-порте поправьте `-connect`.
- `cp` сохраняет старый **публичный** сертификат. Функция из №0 выпускает новую пару. `nginx -t` проверяет конфигурацию и доступ к файлам, `-s reload` применяет её без остановки проекта. Сравните серийный номер и срок. При работающей Grafana примените `mon restart grafana`, чтобы она перечитала пару.
- `ca -revoke` отмечает старый сертификат в базе УЦ, `-gencrl` выпускает новый CRL. `verify -crl_check -CRLfile` проверяет полученный список. Старый сертификат должен дать ошибку `certificate revoked` и ненулевой выход, новый — `OK`. Передавайте обновлённый CRL проверяющему клиенту. Обычный `curl --cacert` здесь доказывает доверие, а тест отзыва выполняется отдельной командой с CRL. [OpenSSL verify](https://docs.openssl.org/3.5/man1/openssl-verify/).

## №8. Три правила WAF

Дождитесь 61 секунды после последних запросов обоих тестовых клиентов из №7. Восстановите обычный allowlist. Держите Swagger закрытым. Фиксируйте статусы с временем и вывод access log. Положительные и отрицательные тесты размера и метода проводите в отдельном окне от проверки лимита.

```bash
sleep 61
for n in {1..11}; do printf '%s ' "$(date -u +%T)"; edge_get a; done | tee reports/08-rate.txt
edge_get b
sleep 61
edge_get a
edge_get a -X TRACE
edge_get a -X PUT
```

`sleep` ждёт выхода старых запросов из окна, `date -u +%T` показывает UTC-время, `edge_get` даёт HTTP-статус. A должен получить десять 200 и один 429, B — 200 до истечения окна A, затем A снова 200. `TRACE` отбрасывает Nginx с 405, `PUT` блокирует ModSecurity с 403 и правилом `10001`. GET прошёл, POST и PATCH проверяются следующими положительными запросами.

```bash
python3 - <<'PY'
from pathlib import Path
body = b'{"title":"WAF check","description":"control"}'
for size in (102400, 102401):
    Path(f".local/waf-{size}.json").write_bytes(body.ljust(size, b" "))
PY
wc -c .local/waf-102400.json .local/waf-102401.json
curl -sS --cacert "$CA" -u "$OWNER:$OWNER_PW" --json @.local/waf-102400.json \
  -w '\nHTTP %{http_code}\n' "$URL/tickets"
curl -sS --cacert "$CA" -u "$OWNER:$OWNER_PW" --json @.local/waf-102401.json \
  -o /dev/null -w '%{http_code}\n' "$URL/tickets"
curl -sS --cacert "$CA" -u "$BOOTSTRAP_ADMIN_USERNAME:$BOOTSTRAP_ADMIN_PASSWORD" \
  -X PATCH --json '{"status":"closed"}' -w '\nHTTP %{http_code}\n' "$URL/tickets/$TICKET"
dc logs --since 5m nginx | grep -E '10001|10002|status=(403|405|413|429)' | tee reports/08-waf.txt
docker stop "$P-client-a" "$P-client-b"
docker rm "$P-client-a" "$P-client-b"
```

- Here-document `<<'PY'` передаёт текст Python в stdin без подстановок Bash. `ljust` дополняет правильный JSON пробелами до точной длины. `wc -c` считает байты. Первый POST с 102400 байт должен дать 201, второй с 102401 — 413 и ModSecurity `10002`. Если повторяете с chunked-телом, проверяйте сам факт блокировки и отсутствие upstream. Точный код может отличаться от ветки с Content-Length.
- PATCH возвращает 200, если `$TICKET` после №3 остаётся `in_progress`. Если он уже `closed`, создайте новую заявку, переведите в `in_progress` и повторите. HTTP 409 при неправильном переходе означает решение приложения, а не WAF.
- `logs` и `grep` сохраняют доказательства. Для заблокированных на входе запросов ищите `upstream=-`. При IP-ACL приложения будет upstream `403`. `docker stop/rm` останавливают и удаляют только два явно созданных тестовых клиента, освобождая сеть проекта.

## №9. Prometheus, экспортёры и Grafana

```bash
dc down
mon up -d --build --wait
mon exec -T prometheus promtool check config /etc/prometheus/prometheus.yml
mon exec -T prometheus wget -qO- http://127.0.0.1:9090/api/v1/targets > reports/09-targets.json
jq -r '.data.activeTargets[] | [.labels.job,.labels.instance,.health,.lastError] | @tsv' reports/09-targets.json
pq() {
  local encoded
  encoded=$(jq -rn --arg expression "$1" '$expression|@uri')
  mon exec -T prometheus wget -qO- "http://127.0.0.1:9090/api/v1/query?query=$encoded" | jq '.data.result'
}
pq 'up'
pq 'pg_up or redis_up or nginx_up'
pq 'sum(ticket_created_total)'
pq 'sum by (result) (ticket_cache_reads_total)'
pq 'sum by (type) (ticket_worker_messages_total)'
```

`mon up` включает дополнительные сети, тома и экспортёры. `promtool check config` проверяет конфигурацию. `wget -qO-` тихо выводит тело API в stdout, `>` сохраняет снимок. `jq -r … @tsv` строит таблицу. Функция `pq` кодирует PromQL для URL и возвращает результаты запроса. Для Grafana откройте `https://localhost:3443` с доверенным CA, войдите как `admin`, откройте папку Helpdesk и панель «Состояние стенда».

| Цели | Что приложить к `up` |
|---|---|
| linux, containers | `node_cpu_seconds_total`, `node_memory_MemAvailable_bytes`, `container_memory_working_set_bytes` |
| postgres, redis, nginx | `pg_up`, `redis_up`, `nginx_up` равны 1 |
| rabbitmq, haproxy | `rabbitmq_queue_messages` и `haproxy_server_http_responses_total` по двум серверам |
| api ×2 | Две серии, `ticket_created_total`, `ticket_closed_total`, `ticket_cache_reads_total`, `ticket_api_request_duration_seconds_bucket` |
| worker | `ticket_worker_messages_total` по типам после доставки |
| prometheus, grafana | Собственные серии и доступный Grafana dashboard |
| graylog, fluent-bit, mongodb | После №10 добавить оверлей и проверить три scrape-цели |
| Data Node | cAdvisor и доступные показатели со стороны поисковой системы. Отдельный exporter в проекте отсутствует |

Снимите счётчики `pq` до и после одной новой заявки, двух чтений карточки и перехода до закрытия. Используйте `curl` из №3 с заменой `"$LOAD_URL"` на `"$URL"` и с `--cacert "$CA"`. Оставляйте место в окне WAF. Для закрытия сначала отправьте `in_progress`, затем `closed` под поддержкой или администратором. Подождите около 30 секунд до нового снимка. `created` и `closed` увеличатся на один, cache miss и hit вырастут, Worker получит создание и смены статуса. Для Worker серия по конкретному типу появляется после первого обработанного события.

Покажите на графиках доступность, CPU, память, распределение между экземплярами, p95, кэш и длину очереди. Временно остановленный Worker и одна новая заявка дают наглядный рост длины очереди. Возобновите Worker и дождитесь её опустошения. Если очередь быстро обработана между опросами, отсутствие всплеска ожидаемо. Для p95 используйте подходящую длительность выборки и `histogram_quantile(0.95, sum by (le) (rate(ticket_api_request_duration_seconds_bucket[5m])))`. `up=1` означает, что scrape прошёл, состояние зависимости проверяйте специализированной метрикой. [Типы метрик Prometheus](https://prometheus.io/docs/concepts/metric_types/).

## №10. Graylog и два уведомления

На Linux Engine проверьте journald, параметр памяти и проектные конфиги. Для MongoDB/Graylog/Data Node нужны отдельные ресурсы хоста. В тесте сохраняются локальные тома, чтобы preflight не повторялся после обычного `down`.

```bash
sysctl vm.max_map_count
journalctl -u docker.service -n 10
openssl rand -hex 32
read -rsp 'Пароль администратора Graylog: ' graylog_password
printf '\n'
printf '%s' "$graylog_password" | sha256sum
unset graylog_password
```

`sysctl` читает параметр ядра. Нужно минимум 262144. При меньшем значении на учебном Linux-хосте `sudo sysctl -w vm.max_map_count=262144` устанавливает его до перезапуска, постоянная настройка хоста ведётся отдельно. `journalctl -u -n` читает последние записи юнита Docker. `openssl rand -hex 32` создаёт 64 символа для `GRAYLOG_PASSWORD_SECRET`. `sha256sum` получает хеш пароля без перевода строки, в `GRAYLOG_ROOT_PASSWORD_SHA2` записывается только первое шестнадцатеричное поле. `unset` удаляет временную переменную. Это настройки контейнера Graylog, отдельно от Argon2id приложения. Материалы с секретами не сохраняйте.

```bash
gl() { docker compose --env-file .env -p ticketservice-logging -f monitoring/compose.yaml "$@"; }
jmon() { dc -f docker-compose.yml -f compose.monitoring.yml -f monitoring/journald.yaml -f monitoring/exporters-journald.yaml "$@"; }

gl up -d
gl logs graylog
jmon up -d --build --wait
export MONITORING_NETWORK="$P"_metrics
docker compose --env-file .env -p ticketservice-logging -f monitoring/compose.yaml -f monitoring/prometheus.yaml up -d
gl ps
jmon ps
```

`--env-file` указывает корневой `.env`. `gl up` запускает MongoDB, Data Node, Graylog, Fluent Bit и webhook. `logs graylog` нужен для локального preflight, временные данные входа из него не прикладывайте к отчёту. На `http://127.0.0.1:9000` пройдите настройку CA и Data Node, войдите администратором. В **System → Inputs** создайте глобальный **GELF TCP** на `0.0.0.0:12201`. `jmon up` применяет драйвер journald к приложению и экспортёрам. Оверлей `monitoring/prometheus.yaml` подключает цели логирования к сети `MONITORING_NETWORK`. `ps` подтверждает фактические имена источников. [Graylog в Docker](https://go2docs.graylog.org/current/downloading_and_installing_graylog/graylog_and_docker.htm).

Если для нового локального стенда в `.env` установлено
`GRAYLOG_SELFSIGNED_STARTUP=true`, Graylog сам подготовит сертификаты для
Data Node. После запуска войдите под заданной парой администратора
и создайте GELF input. [Источник настройки](../monitoring/README.md).

### Полнота журналов

```bash
jmon logs --since 10m api-1 api-2 worker nginx haproxy
gl logs --since 10m fluent-bit
journalctl -t ticketservice-backup --since today
journalctl -t ticketservice-load --since today
```

`logs --since` ограничивает время, `journalctl -t` выбирает метку процесса или задания. Для передачи короткого результата нагрузки из уже готового отчёта используйте `printf '%s\n' 'Locust run two: report saved' | systemd-cat -t ticketservice-load`. `systemd-cat` отмечает запись; этот маркер дополняет HTML/CSV, доказательством производительности остаётся отчёт Locust.

1. В Graylog выберите интервал после запуска Fluent Bit. Настроено чтение с хвоста, старый журнал может отсутствовать.
2. По `source:"ФАКТИЧЕСКОЕ-ИМЯ-КОНТЕЙНЕРА"` найдите каждый источник из `gl ps` и `jmon ps`. Покажите API ×2, Worker, Nginx/WAF, HAProxy, PostgreSQL, Redis, RabbitMQ, Prometheus, Grafana, Node Exporter, cAdvisor, PostgreSQL/Redis/Nginx Exporter, MongoDB, MongoDB Exporter, Data Node, Graylog, Fluent Bit и webhook. Добавьте `source:"docker.service"` или `source:"systemd-journald.service"` при наличии таких записей, а также `ticketservice-backup` и `ticketservice-load`.
3. Для тихого компонента спровоцируйте штатное событие на тестовом стенде, например запрос или его плановый перезапуск, и проверьте диапазон времени. Lua намеренно фильтрует часть логов Graylog/Fluent Bit и подозрительные строки. Отсутствие результата разберите по цепочке Docker → journal → Fluent Bit → GELF input → индекс → временной фильтр. Зафиксируйте источник, если он остался непроверенным.
4. На примерах покажите timestamp, source, level, message, `event_type` и при необходимости `client_ip`. Создайте заявку с безвредным уникальным текстом, убедитесь, что её ID виден в `event_type:ticket_read` и `event_type:event_processed`, а текст заявки, реальные пароли и Authorization отсутствуют в собранных сообщениях. Не помещайте реальные секреты в запросы поиска.

### Два события и две доставки

В Graylog добавьте в **URL Allowlist** точный `http://webhook:8080/`. Создайте **HTTP Notification** на этот URL и один раз запустите пробную отправку. Затем создайте два определения **Filter & Aggregation** с потоком **All messages**, окном 1 минута и запуском каждые 10 секунд. Прикрепите уведомление к обоим.

| Название | Поиск | Группировка | Порог |
|---|---|---|---|
| Alert — сбой БД | `event_type:database_unavailable` | без группировки | count() ≥ 3 |
| Warning — подозрительные входы | `event_type:auth_failed AND _exists_:client_ip` | `client_ip` | count() ≥ 5 |

```bash
jmon stop postgres
for n in {1..3}; do
  jmon exec -T api-1 python -c \
    'from urllib.request import urlopen; from urllib.error import HTTPError; exec("try: print(urlopen(\"http://127.0.0.1:8000/ready\", timeout=8).status)\nexcept HTTPError as error: print(error.code)")'
done
jmon start postgres

sleep 61
for n in {1..5}; do
  curl -sS --cacert "$CA" -u "$OWNER:wrong-password-for-demo" \
    -o /dev/null -w '%{http_code}\n' "$URL/tickets"
done
gl logs --since 10m webhook | grep 'graylog_notification_received' | tee reports/10-notifications.txt
```

- `stop/start` затрагивают только тестовую БД. Цикл делает три независимых внутренних запроса readiness. Python печатает коды, ожидается по 503. Внутренние проверки HAProxy тоже могут добавить событий. Дождитесь восстановления БД до второй проверки.
- `sleep 61` даёт старому окну WAF опустеть. Пять запросов тем же существующим учебным аккаунтом с неверным паролем дают 401 с одного IP. При 429 запрос не дошёл до приложения, при 503 дождитесь восстановления БД.
- Подождите несколько интервалов агрегации и повторите `logs`. В Graylog найдите два **разных** определения и их event ID. В выводе webhook найдите те же ID, названия и `graylog_notification_received`. Приёмник отвечает 204 корректному уведомлению. Тестовая отправка из UI доказывает маршрут, две записи с ID сработавших правил — работу условий. Повторные совпадения возможны из-за перекрывающихся окон. [Определения событий Graylog](https://go2docs.graylog.org/current/interacting_with_your_log_data/event_definitions.html).

## Завершение и материалы на защиту

```bash
jmon down
docker compose --env-file .env -p ticketservice-logging -f monitoring/compose.yaml -f monitoring/prometheus.yaml down
git status --short
```

`down` останавливает выбранный режим и убирает его ресурсы, оставляя тома. Если использовали только `dc` или `load`, выполните соответствующий `down`. Если цепочка Firewall осталась, снимите её командой `fw remove` из №4. `git status` помогает проверить, что в коммит не попали рабочие секреты. Сдайте таблицу PASS/FAIL/BLOCKED/NOT RUN, коммит, сведения о платформе, скриншоты по каждому номеру, сырые обезличенные доказательства, результаты нагрузки, замеры, ответы преподавателя и список оставшихся ограничений.
