(() => {
  const root = document.documentElement;
  root.dataset.siteThemeManaged = 'true';
  let saved;
  try {
    saved = localStorage.getItem('theme');
  } catch (error) {
    console.warn('Unable to read the saved site theme.', error);
  }
  let theme = saved === 'light' || saved === 'dark'
    ? saved : window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';

  const applyTheme = () => {
    root.dataset.theme = theme;
    root.dataset.bsTheme = theme;
    const button = document.getElementById('site-theme-toggle');
    if (button) {
      button.textContent = theme === 'dark' ? 'Light mode' : 'Dark mode';
      button.setAttribute('aria-pressed', String(theme === 'dark'));
    }
    window.dispatchEvent(new CustomEvent('site-theme-change', { detail: theme }));
  };

  applyTheme();
  document.addEventListener('DOMContentLoaded', () => {
    applyTheme();
    document.getElementById('site-theme-toggle')?.addEventListener('click', () => {
      theme = theme === 'dark' ? 'light' : 'dark';
      try {
        localStorage.setItem('theme', theme);
      } catch (error) {
        console.warn('Unable to save the site theme.', error);
      }
      applyTheme();
    });
  });
})();
