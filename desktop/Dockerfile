FROM docker.io/library/alpine:3.22
RUN apk add --no-cache dbus dbus-x11 novnc thunar mousepad xfce4-panel xfce4-session \
    xfce4-settings xfce4-terminal xfdesktop xfwm4 x11vnc xvfb font-dejavu \
    && adduser -D -u 1000 -h /home/deskforge deskforge
COPY --chmod=755 start.sh /usr/local/bin/start-desktop
ENV DISPLAY=:0 HOME=/home/deskforge
USER 1000:1000
CMD ["/usr/local/bin/start-desktop"]
