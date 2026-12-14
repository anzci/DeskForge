# Erase the screen and VTE scrollback. Bash command history is separate.
clear() {
    printf '\033[3J\033[H\033[2J'
}

clean() {
    clear
}
