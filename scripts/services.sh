#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

monitoring=(prometheus loki promtail grafana-server node_exporter)
user_units=(deskforge-portal deskforge-agent.socket deskforge-agent podman-exporter)
local_database="$PWD/instance/pgdata"

show_status() {
    local scope=$1 unit state
    shift
    for unit in "$@"; do
        if [[ "$scope" == user ]]; then
            state=$(systemctl --user is-active "$unit") || true
        else
            state=$(systemctl is-active "$unit") || true
        fi
        printf '%-25s %s\n' "$unit" "${state:-unknown}"
    done
}

stop_desktops() {
    local containers name disk_units unit
    containers=$(podman ps --format '{{.Names}}')
    while IFS= read -r name; do
        if [[ "$name" =~ ^deskforge-[[:xdigit:]]{8}(-[[:xdigit:]]{4}){3}-[[:xdigit:]]{12}$ ]]; then
            podman stop --ignore --time 15 "$name"
        fi
    done <<< "$containers"

    disk_units=$(systemctl --user list-units --plain --no-legend --no-pager 'deskforge-*-disk.service')
    while read -r unit _; do
        if [[ "$unit" =~ ^deskforge-[[:xdigit:]]{8}(-[[:xdigit:]]{4}){3}-[[:xdigit:]]{12}-disk\.service$ ]]; then
            systemctl --user stop "$unit"
        fi
    done <<< "$disk_units"
}

case "${1:-}" in
    start)
        systemctl --user start deskforge-portal
        sudo systemctl start "${monitoring[@]}"
        systemctl --user start podman-exporter
        ;;
    stop)
        sudo -v
        systemctl --user stop deskforge-portal deskforge-agent.socket deskforge-agent podman-exporter
        stop_desktops
        if [[ -f "$local_database/PG_VERSION" ]] &&
            pg_ctl -D "$local_database" status >/dev/null; then
            pg_ctl -D "$local_database" -m fast -w stop
        fi
        sudo systemctl stop "${monitoring[@]}"
        ;;
    status)
        show_status user "${user_units[@]}"
        show_status system "${monitoring[@]}"
        if [[ -f "$local_database/PG_VERSION" ]] &&
            pg_ctl -D "$local_database" status >/dev/null; then
            printf '%-25s %s\n' 'PostgreSQL DeskForge' active
        else
            printf '%-25s %s\n' 'PostgreSQL DeskForge' inactive
        fi
        ;;
    *)
        printf 'Использование: %s {start|stop|status}\n' "$0" >&2
        exit 2
        ;;
esac
