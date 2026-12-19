# Personal Alpine packages live on the same limited disk as the user's files.
export PATH="$HOME/.local/apk/usr/bin:$HOME/.local/apk/bin:$PATH"
export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:+$LD_LIBRARY_PATH:}$HOME/.local/apk/usr/lib:$HOME/.local/apk/lib"

apk() {
    local root="$HOME/.local/apk"
    if [[ ! -f "$root/lib/apk/db/installed" ]]; then
        mkdir -p "$root/etc/apk" "$root/var/cache/apk" || return
        cp -r /etc/apk/keys "$root/etc/apk/" || return
        sed 's|https://dl-cdn.alpinelinux.org/|https://mirrors.edge.kernel.org/|' \
            /etc/apk/repositories > "$root/etc/apk/repositories" || return
        /sbin/apk --root "$root" --repositories-file /dev/null add --initdb --no-network --no-scripts --quiet || return
    fi
    case "$1" in
        add)
            shift
            /sbin/apk --root "$root" add --no-scripts --no-chown "$@"
            ;;
        del|upgrade|fix)
            local action="$1"
            shift
            /sbin/apk --root "$root" "$action" --no-scripts "$@"
            ;;
        *) /sbin/apk --root "$root" "$@" ;;
    esac
}

# Erase the screen and VTE scrollback. Bash command history is separate.
clear() {
    printf '\033[3J\033[H\033[2J'
}

clean() {
    clear
}
