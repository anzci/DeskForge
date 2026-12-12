import RFB from '/desktop/core/rfb.js';

const screen = document.querySelector('#screen');
const label = document.querySelector('#connection');
const url = new URL('/desktop/socket', location.href);
url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
let attempts = 0;
let client;
let timer;

function connect() {
  client = new RFB(screen, url.href, {shared: true});
  client.scaleViewport = true;
  client.addEventListener('connect', () => {
    label.textContent = 'Alpine Linux';
    attempts = 0;
    client.focus();
  });
  client.addEventListener('disconnect', () => {
    if (++attempts > 3) {
      label.textContent = 'Нет связи. Проверьте стол в кабинете.';
      return;
    }
    label.textContent = 'Восстанавливаем соединение…';
    timer = setTimeout(connect, attempts * 1500);
  });
}

document.querySelector('#fullscreen').addEventListener('click', async () => {
  await screen.requestFullscreen();
  client.focus();
});
window.addEventListener('pagehide', () => {
  attempts = 4;
  clearTimeout(timer);
  client.disconnect();
});
window.addEventListener('pageshow', event => {
  if (event.persisted) location.reload();
});
connect();
