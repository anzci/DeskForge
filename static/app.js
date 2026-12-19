(() => {
  const system = matchMedia('(prefers-color-scheme: dark)');
  const key = 'deskforge-theme';
  let preference;
  let toggle;

  try {
    preference = localStorage.getItem(key);
  } catch {
    // The theme can still be changed for the current page.
  }

  function applyTheme() {
    const dark = preference === 'dark' || (preference !== 'light' && system.matches);
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    const color = document.querySelector('meta[name="theme-color"]');
    if (color) color.content = dark ? '#111e26' : '#f2f4ef';
    toggle?.setAttribute('aria-pressed', String(dark));
  }

  applyTheme();
  system.addEventListener('change', applyTheme);
  document.addEventListener('DOMContentLoaded', () => {
    toggle = document.querySelector('.theme-toggle');
    applyTheme();
    if (!toggle) return;
    toggle.hidden = false;
    toggle.addEventListener('click', () => {
      preference = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      try {
        localStorage.setItem(key, preference);
      } catch {
        // Storage is optional for switching themes.
      }
      applyTheme();
    });
  });
})();

document.addEventListener("DOMContentLoaded", () => {
  if (!document.querySelector("#desktop-card")) return;
  const table = document.querySelector('#users');
  const refresh = document.querySelector('#refresh');
  const checked = document.querySelector('#checked');
  const current = document.querySelector('#status');
  const card = document.querySelector('#desktop-card');
  const accountTable = document.querySelector('#account-table');
  const numbers = new Intl.NumberFormat('ru', { maximumFractionDigits: 1 });
  const checkTime = new Intl.DateTimeFormat('ru', { timeStyle: 'medium' });
  let pending = false;
  const login = document.querySelector('.identity div').firstChild.textContent.trim();

  function showState(element, state) {
    element.textContent = state;
    element.className = state === 'Работает' ? 'state ready' : 'state';
  }

  async function removeAccount(account, button) {
    if (!confirm(`Удалить аккаунт «${account.username}»? Рабочий стол и все файлы на личном диске будут удалены без возможности восстановления.`)) return;
    const result = document.querySelector('#account-result');
    button.disabled = true;
    try {
      const csrf = document.querySelector('.actions input[name="csrf"]').value;
      const response = await fetch(`/admin/accounts/${account.desktop_id}/delete`, {
        method: 'POST',
        body: new URLSearchParams({csrf})
      });
      if (!response.ok) throw new Error();
      result.textContent = `Аккаунт «${account.username}» удалён.`;
      button.closest("tr").remove();
      await check();
    } catch {
      result.textContent = 'Удалить аккаунт не удалось. Обновите список и попробуйте снова.';
      button.disabled = false;
    }
  }

  function resourceLabels(metrics) {
    const limit = metrics?.memory_limit_mib;
    return [
      Number.isFinite(metrics?.cpu) ? `${numbers.format(metrics.cpu)} %` : '—',
      Number.isFinite(metrics?.memory) && limit > 0 ? `${numbers.format(metrics.memory * limit / 100)} / ${numbers.format(limit)} МиБ` : '—'
    ];
  }

  function showMetrics(metrics) {
    const [cpu, memory] = resourceLabels(metrics);
    document.querySelector('#cpu-value').textContent = cpu;
    document.querySelector('#ram-value').textContent = memory;
    for (const [id, usage] of [['cpu-bar', metrics?.cpu], ['ram-bar', metrics?.memory]]) {
      const bar = document.getElementById(id);
      bar.classList.toggle("metric-unavailable", !Number.isFinite(usage));
      if (Number.isFinite(usage)) {
        bar.value = usage;
        bar.setAttribute('aria-valuetext', id === 'cpu-bar' ? cpu : memory);
      }
    }
  }

  function showDisk(disk) {
    const bar = document.querySelector('#disk-bar');
    const label = document.querySelector('#disk-value');
    const unavailable = !disk?.total;
    bar.classList.toggle('metric-unavailable', unavailable);
    label.textContent = unavailable ? '— / 2 ГиБ' :
      `${numbers.format(disk.used / 2 ** 20)} / ${numbers.format(disk.total / 2 ** 20)} МиБ`;
    if (!unavailable) {
      bar.value = disk.used / disk.total * 100;
      bar.setAttribute('aria-valuetext', label.textContent);
    }
  }

  function showAccounts(accounts) {
    // Keep the existing buttons in place while refreshing numbers and status.
    if (accounts.length !== table.rows.length ||
        accounts.some((account, index) => table.rows[index].dataset.id !== account.desktop_id)) {
      table.replaceChildren();
      for (const account of accounts) {
        const row = table.insertRow();
        row.dataset.id = account.desktop_id;
        row.insertCell().textContent = account.username;
        row.insertCell().appendChild(document.createElement('span'));
        row.insertCell().className = 'table-resources';
        const actions = row.insertCell();
        if (account.username !== login) {
          const button = actions.appendChild(document.createElement('button'));
          button.type = 'button';
          button.className = 'as-link';
          button.textContent = 'Удалить';
          button.setAttribute('aria-label', `Удалить аккаунт ${account.username}`);
          button.addEventListener('click', () => removeAccount(account, button));
        }
      }
    }
    accounts.forEach((account, index) => {
      const row = table.rows[index];
      showState(row.cells[1].firstElementChild, account.status);
      const [cpu, memory] = resourceLabels(account.metrics);
      row.cells[2].textContent = account.metrics ? `CPU ${cpu} · ОЗУ ${memory}` : '—';
    });
  }

  async function check() {
    if (pending) return;
    pending = true;
    if (refresh) refresh.disabled = true;
    try {
      const response = await fetch(table ? '/admin/desktops' : '/status', {cache: 'no-store'});
      if (!response.ok) throw new Error();
      const data = await response.json();
      let desktop = data;
      const disk = table ? await fetch('/status', {cache: 'no-store'})
        .then(reply => reply.ok ? reply.json() : null)
        .then(info => info?.disk)
        .catch(() => null) : data.disk;
      if (table) {
        showAccounts(data.accounts);
        desktop = data.accounts.find(account => account.username === login);
        checked.textContent = 'Обновлено в ' + checkTime.format(new Date());
      }
      const state = desktop?.status ?? 'Нет данных';
      showState(current, state);
      showMetrics(desktop?.metrics);
      showDisk(disk);
      document.querySelector('#connect').hidden = state !== 'Работает';
      const running = state === 'Работает' || state === 'Нет отклика';
      const start = document.querySelector('#retry');
      start.hidden = state === 'Работает';
      start.disabled = running;
      start.textContent = ['Остановлен', 'Не создан'].includes(state) ? 'Запустить' : 'Повторить запуск';
      document.querySelector('#stop').disabled = !running;
      document.querySelector('#restart').disabled = !running;
    } catch {
      showState(current, 'Нет данных');
      showMetrics(null);
      showDisk(null);
      if (table) {
        table.querySelectorAll('tr[aria-hidden]').forEach(row => row.remove());
        checked.textContent = 'Не удалось обновить список. Нажми «Обновить».';
      }
    } finally {
      pending = false;
      card.classList.remove('loading');
      card.setAttribute('aria-busy', 'false');
      accountTable?.setAttribute('aria-busy', 'false');
      if (refresh) refresh.disabled = false;
    }
  }

  document.querySelector('.actions form').addEventListener('submit', event => {
    const action = event.submitter?.value;
    const question = {stop: 'Остановить рабочий стол?', restart: 'Перезагрузить рабочий стол?'}[action];
    if (question && !confirm(`${question} Сохранённые файлы останутся. Открытые приложения закроются.`)) {
      event.preventDefault();
    }
  });
  refresh?.addEventListener('click', check);
  window.addEventListener('pageshow', check);
  setInterval(() => {
    if (!document.hidden && !refresh?.disabled) check();
  }, 5000);
});

document.addEventListener("DOMContentLoaded", async () => {
  if (!document.querySelector("#screen")) return;
  const {default: RFB} = await import('/desktop/core/rfb.js');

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
});
