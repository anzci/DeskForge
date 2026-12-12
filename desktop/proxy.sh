#!/bin/bash
set -eu

# pasta forwards 10809 to Fedora. The forwarded port can accept TCP even
# while Happ is closed, so require a response from its HTTP parser.
happ_available() {
    local reply
    reply=$(printf 'OPTIONS * HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n' |
        nc -w 2 127.0.0.1 10809 | head -n 1)
    [[ "$reply" == HTTP/1.* ]]
}

config=/tmp/deskforge-runtime/proxy.conf
previous=""
while true; do
    mode=direct
    if happ_available; then mode=happ; fi
    if [[ "$mode" != "$previous" ]]; then
        cat > "$config.new" <<'CONFIG'
Listen 127.0.0.1
Port 8118
Allow 127.0.0.1
Timeout 120
MaxClients 32
LogLevel Error
DisableViaHeader Yes
CONFIG
        if [[ "$mode" == happ ]]; then
            echo "Upstream http 127.0.0.1:10809" >> "$config.new"
        fi
        mv "$config.new" "$config"
        if [[ -n "$previous" ]]; then
            kill "$proxy_pid" 2>/dev/null || true
            wait "$proxy_pid" || true
        fi
        tinyproxy -d -c "$config" &
        proxy_pid=$!
        previous=$mode
    fi
    if ! kill -0 "$proxy_pid" 2>/dev/null; then previous=""; fi
    sleep 3
done
