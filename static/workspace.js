const table = document.querySelector('#users');
const refresh = document.querySelector('#refresh');
const checked = document.querySelector('#checked');
const current = document.querySelector('#status');
const login = document.querySelector('.identity div').firstChild.textContent.trim();

function showState(element, state) {
  element.textContent = state;
  element.className = state === 'Работает' ? 'state ready' : 'state';
}

async function check() {
  if (refresh) refresh.disabled = true;
  try {
    const response = await fetch(table ? '/admin/desktops' : '/status', {cache: 'no-store'});
    if (!response.ok) throw new Error();
    const data = await response.json();
    let state = data.status;
    if (table) {
      table.replaceChildren();
      for (const account of data.accounts) {
        const row = table.insertRow();
        row.insertCell().textContent = account.username;
        showState(row.insertCell().appendChild(document.createElement('span')), account.status);
        if (account.username === login) state = account.status;
      }
      checked.textContent = 'Проверка графических сеансов в ' + new Date().toLocaleTimeString('ru');
    }
    showState(current, state);
    document.querySelector('#connect').hidden = state !== 'Работает';
    document.querySelector('#retry').hidden = state === 'Работает';
  } catch {
    showState(current, 'Нет данных');
    if (table) {
      table.replaceChildren();
      checked.textContent = 'Не удалось получить данные. Обновите страницу.';
    }
  } finally {
    if (refresh) refresh.disabled = false;
  }
}

document.querySelector('.actions form').addEventListener('submit', event => {
  if (event.submitter.value === 'restart' &&
      !confirm('Перезагрузить рабочий стол? Несохранённые изменения в приложениях будут потеряны.')) {
    event.preventDefault();
  }
});
refresh?.addEventListener('click', check);
window.addEventListener('pageshow', check);
setInterval(() => {
  if (!document.hidden && !refresh?.disabled) check();
}, 30000);
