# Вариант с двумя подами kind

Подготовьте `.env` и [сертификат для Nginx](tls.md). Понадобятся Linux Docker
Engine, Docker Compose, kind, kubectl и jq. В этом варианте PostgreSQL, Redis,
RabbitMQ, HAProxy, Nginx и Worker остаются в Compose. Два экземпляра API
запускаются в Kubernetes, по одному поду на Deployment.

Запускайте команды из корня репозитория.

```sh
kind create cluster --config infra/kind/cluster.yml --wait 120s
alias helpdesk-kind='docker compose -p helpdesk-kind -f docker-compose.yml -f compose.kind.yml'
helpdesk-kind up -d --wait postgres redis rabbitmq

sh infra/kind/connect.sh
docker build -t helpdesk-kind-app:local .
kind load docker-image helpdesk-kind-app:local --name helpdesk-pods
kubectl --context kind-helpdesk-pods -n helpdesk apply -f infra/kind/api.yml
kubectl --context kind-helpdesk-pods -n helpdesk rollout status deployment/api-1
kubectl --context kind-helpdesk-pods -n helpdesk rollout status deployment/api-2

helpdesk-kind up -d --wait
kubectl --context kind-helpdesk-pods -n helpdesk get pods,services
curl --cacert .local/ca/ca.crt -i https://localhost:8443/
```

HAProxy проверяет `/ready` на двух отдельных NodePort и передаёт имя
обслужившего экземпляра в `X-Instance`. NodePort доступны внутри сети kind.
В конфигурации кластера нет публикации портов подов на хосте. Снаружи
запросы к API проходят через Nginx и HTTPS.

Для проверки отказа выполните
`kubectl --context kind-helpdesk-pods -n helpdesk scale deployment/api-1 --replicas=0`
и убедитесь, что после проверок HAProxy запросы обслуживает `api-2`.
Верните первый под командой с `--replicas=1`.

После пересоздания PostgreSQL, Redis или RabbitMQ повторите `connect.sh`
и выполните `kubectl --context kind-helpdesk-pods -n helpdesk rollout restart deployment`,
чтобы поды получили актуальные адреса. После пересборки образа повторите
`kind load docker-image` и перезапустите Deployment той же командой.

Worker запускается вместе с остальными сервисами Compose. Для мониторинга
используйте такой порядок конфигураций, чтобы Prometheus собирал точки обоих
подов через разные NodePort. После его запуска обновите Secret с внутренним
адресом Prometheus и перезапустите поды.

```sh
docker compose -p helpdesk-kind \
  -f docker-compose.yml -f compose.monitoring.yml -f compose.kind.yml \
  -f compose.kind.monitoring.yml up -d --wait
sh infra/kind/connect.sh
kubectl --context kind-helpdesk-pods -n helpdesk rollout restart deployment
```

Для проверки правил межсетевого экрана используйте
`sudo env DOCKER_HOST="${DOCKER_HOST:-unix:///var/run/docker.sock}" sh infra/firewall/data-network.sh apply helpdesk-kind`
на Linux-хосте Docker с iptables, включая Ubuntu WSL с нативным Engine.
Перед остановкой удалите правила командой с `remove`.

Удалите учебный кластер командой `kind delete cluster --name helpdesk-pods`,
затем остановите Compose той же командой с `down`.
