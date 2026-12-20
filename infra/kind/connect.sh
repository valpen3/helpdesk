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

kubectl --context "$context" create namespace helpdesk --dry-run=client -o yaml |
    kubectl --context "$context" apply -f -

config=$(compose --profile compose-api config --format json)
secret=$(printf '%s\n' "$config" |
    jq -ce --arg pg "$postgres" --arg redis "$redis" --arg rabbit "$rabbitmq" '
      {
        apiVersion: "v1",
        kind: "Secret",
        metadata: { name: "dependencies" },
        type: "Opaque",
        data: (
          .services["api-1"].environment + {
            POSTGRES_HOST: $pg,
            REDIS_URL: ("redis://" + $redis + ":6379/0"),
            RABBITMQ_HOST: $rabbit
          }
          | map_values(tostring | @base64)
        )
      }')
printf '%s\n' "$secret" |
    kubectl --context "$context" -n helpdesk apply --server-side -f -
