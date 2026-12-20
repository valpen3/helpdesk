#!/bin/sh
set -eu

if [ "$#" -ne 2 ]; then
    echo "Usage: $0 apply|status|remove COMPOSE_PROJECT_NAME" >&2
    exit 2
fi

action=$1
project=$2
case "$project" in
    ''|*[!a-z0-9_-]*)
        echo "Invalid Compose project name" >&2
        exit 2
        ;;
esac

hash=$(printf '%s' "$project" | sha256sum | cut -c 1-16)
chain="HELPDESK-$hash"

if ! iptables -w -S DOCKER-USER >/dev/null 2>&1; then
    echo "Run on the Linux Docker host with the iptables backend and permission to manage DOCKER-USER" >&2
    exit 1
fi

case "$action" in
    status)
        iptables -w -nvxL "$chain" --line-numbers
        exit
        ;;
    remove)
        if iptables -w -C DOCKER-USER -j "$chain" 2>/dev/null; then
            iptables -w -D DOCKER-USER -j "$chain"
        fi
        if iptables -w -S "$chain" >/dev/null 2>&1; then
            iptables -w -F "$chain"
            iptables -w -X "$chain"
        fi
        exit
        ;;
    apply) ;;
    *)
        echo "Unknown action: $action" >&2
        exit 2
        ;;
esac

if [ "$(cat /proc/sys/net/bridge/bridge-nf-call-iptables)" != 1 ]; then
    echo "Traffic on Docker bridges must pass through iptables" >&2
    exit 1
fi

network=$(docker network ls --no-trunc --quiet \
    --filter "label=com.docker.compose.project=$project" \
    --filter "label=com.docker.compose.network=data")
case "$network" in
    ''|*[!0-9a-f]*)
        echo "Expected exactly one running data network for $project" >&2
        exit 1
        ;;
esac
bridge=$(docker network inspect --format '{{index .Options "com.docker.network.bridge.name"}}' "$network")
if [ -z "$bridge" ]; then
    bridge="br-$(printf '%s' "$network" | cut -c 1-12)"
fi
case "$bridge" in
    *[!a-zA-Z0-9_.-]*)
        echo "Unexpected bridge interface name" >&2
        exit 1
        ;;
esac
network_name=$(docker network inspect --format '{{.Name}}' "$network")

service_ip() {
    container=$(docker ps --quiet \
        --filter "label=com.docker.compose.project=$project" \
        --filter "label=com.docker.compose.service=$1" \
        --filter "network=$network_name")
    case "$container" in
        ''|*[!0-9a-f]*)
            echo "Expected one running $1 container on $network_name" >&2
            return 1
            ;;
    esac
    ip=$(docker inspect --format "{{(index .NetworkSettings.Networks \"$network_name\").IPAddress}}" "$container")
    case "$ip" in
        ''|*[!0-9.]*)
            echo "Expected an IPv4 address for $1" >&2
            return 1
            ;;
    esac
    printf '%s\n' "$ip"
}

postgres=$(service_ip postgres)
redis=$(service_ip redis)
scope="-i $bridge -o $bridge"

# Replace both rules in one filter-table transaction. Other projects' chains are preserved.
iptables-restore -w --noflush <<EOF
*filter
:$chain - [0:0]
-F $chain
-A $chain $scope -s $redis -d $postgres -p tcp --dport 5432 -m conntrack --ctstate NEW -j DROP
-A $chain $scope -s $postgres -d $redis -p tcp --dport 6379 -m conntrack --ctstate NEW -j DROP
COMMIT
EOF

if ! iptables -w -C DOCKER-USER -j "$chain" 2>/dev/null; then
    iptables -w -I DOCKER-USER 1 -j "$chain"
fi
