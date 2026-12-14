FROM docker.io/library/alpine:3.22
RUN apk add --no-cache dbus dbus-x11 novnc thunar mousepad xfce4-panel xfce4-session \
    xfce4-settings xfce4-terminal xfdesktop xfwm4 x11vnc xvfb font-dejavu \
    && adduser -D -u 1000 -h /home/deskforge deskforge

ENV DISPLAY=:0 HOME=/home/deskforge

RUN apk add --no-cache adwaita-icon-theme bash xdg-user-dirs xfce4-taskmanager xrdb \
    && sed -i '/^deskforge:/s#:/bin/sh$#:/bin/bash#' /etc/passwd \
    && mkdir -p /tmp/.X11-unix /tmp/.ICE-unix \
    && chmod 1777 /tmp/.X11-unix /tmp/.ICE-unix

COPY --chmod=755 start.sh /usr/local/bin/start-desktop
USER 1000:1000
CMD ["/usr/local/bin/start-desktop"]

USER root
RUN apk add --no-cache dillo ca-certificates curl wget nano git zip unzip xarchiver \
    xfce4-screenshooter ristretto galculator htop openssh-client-default \
    && ln -sf /usr/bin/dillo /usr/local/bin/browser
ENV BROWSER=dillo
USER 1000:1000
WORKDIR /home/deskforge

COPY packages.sh /etc/bash/deskforge-packages.sh

USER root
RUN apk add --no-cache tinyproxy
COPY --chmod=755 proxy.sh /usr/local/bin/deskforge-proxy
ENV http_proxy=http://127.0.0.1:8118 https_proxy=http://127.0.0.1:8118 \
    no_proxy=localhost,127.0.0.1,::1
USER 1000:1000

USER root
RUN apk add --no-cache firefox-esr abiword gnumeric atril \
    gvfs tumbler xfce4-appfinder xfce4-notifyd sqlite make \
    && ln -sf /usr/bin/firefox-esr /usr/local/bin/browser \
    && mkdir -p /etc/firefox/policies
COPY firefox-policies.json /etc/firefox/policies/policies.json
COPY deskforge-firefox.desktop /usr/share/xfce4/helpers/deskforge-firefox.desktop
ENV BROWSER=/usr/local/bin/browser
RUN apk add --no-cache exo xdg-utils
COPY --chmod=755 start-full.sh /usr/local/bin/start-full-desktop
USER 1000:1000
CMD ["/usr/local/bin/start-full-desktop"]

COPY terminal.sh /etc/bash/deskforge-terminal.sh

COPY xfce4-panel.xml /etc/xdg/xfce4/panel/default.xml

# The image has no mail client, so hide its stock menu shortcut.
USER root
RUN sed -i '/<Filename>xfce4-mail-reader\.desktop<\/Filename>/d' /etc/xdg/menus/xfce-applications.menu
USER 1000:1000
