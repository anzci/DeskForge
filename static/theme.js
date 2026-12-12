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
    document.querySelector('meta[name="theme-color"]').content = dark ? '#111e26' : '#f2f4ef';
    toggle?.setAttribute('aria-pressed', String(dark));
  }

  applyTheme();
  system.addEventListener('change', applyTheme);
  document.addEventListener('DOMContentLoaded', () => {
    toggle = document.querySelector('.theme-toggle');
    applyTheme();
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
