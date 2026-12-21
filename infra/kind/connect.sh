#!/bin/sh
set -eu

project=helpdesk-kind
node=helpdesk-pods-control-plane
context=kind-helpdesk-pods

compose() {
    docker compose -p "$project" -f docker-compose.yml -f compose.kind.yml "$@"
}

for network in "${project}_data" "${project}_messages"; do
    if [ "$(docker inspect --format "{{with index .NetworkSettings.Networks \"$network\"}}yes{{end}}" "$node")" != yes ]; then
        docker network connect "$network" "$node"
    fi
done

service_ip() {
    container=$(compose ps -q "$1")
    if [ -z "$container" ]; then
        echo "$1 must be running in $project" >&2
        return 1
    fi
    docker inspect --format "{{(index .NetworkSettings.Networks \"${project}_$2\").IPAddress}}" "$container"
}

postgres=$(service_ip postgres data)
redis=$(service_ip redis data)
rabbitmq=$(service_ip rabbitmq messages)

# NodePort preserves the peer IP with externalTrafficPolicy: Local.
if [ -z "$(compose ps -q haproxy)" ]; then
    compose up -d --no-deps haproxy
fi
kind_ip() {
    docker inspect --format '{{with index .NetworkSettings.Networks "kind"}}{{.IPAddress}}{{end}}' "$1"
}
haproxy=$(kind_ip "$(compose ps -q haproxy)")
if [ -z "$haproxy" ]; then
    echo "HAProxy must be attached to the kind network" >&2
    exit 1
fi
internal="127.0.0.1/32,::1/128,$haproxy/32"
prometheus=$(docker ps -q \
    --filter "label=com.docker.compose.project=$project" \
    --filter "label=com.docker.compose.service=prometheus")
if [ -n "$prometheus" ]; then
    prometheus_ip=$(kind_ip "$prometheus")
    if [ -n "$prometheus_ip" ]; then
        internal="$internal,$prometheus_ip/32"
    fi
fi

kubectl --context "$context" create namespace helpdesk --dry-run=client -o yaml |
    kubectl --context "$context" apply -f -

config=$(compose --profile compose-api config --format json)
secret=$(printf '%s\n' "$config" |
    jq -ce --arg pg "$postgres" --arg redis "$redis" --arg rabbit "$rabbitmq" \
      --arg proxy "$haproxy" --arg internal "$internal" '
      {
        apiVersion: "v1",
        kind: "Secret",
        metadata: { name: "dependencies" },
        type: "Opaque",
        data: (
          .services["api-1"].environment + {
            POSTGRES_HOST: $pg,
            REDIS_URL: ("redis://" + $redis + ":6379/0"),
            RABBITMQ_HOST: $rabbit,
            TRUSTED_PROXY_IPS: $proxy,
            INTERNAL_CIDRS: $internal
          }
          | map_values(tostring | @base64)
        )
      }')
printf '%s\n' "$secret" |
    kubectl --context "$context" -n helpdesk apply --server-side -f -
