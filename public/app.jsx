// 入口: 挂载 VariantD (SportsBoard Dashboard)

const APP_THEME_COOKIE = 'sk-theme-d';

function readInitialThemeCookie() {
  try {
    const value = document.cookie
      .split('; ')
      .find((item) => item.startsWith(`${APP_THEME_COOKIE}=`))
      ?.split('=')
      .slice(1)
      .join('=');
    const theme = value ? decodeURIComponent(value) : '';
    return theme === 'dark' || theme === 'light' ? theme : 'light';
  } catch {
    return 'light';
  }
}

(function initTheme() {
  document.documentElement.setAttribute('data-theme', readInitialThemeCookie());
})();

const rootEl = document.getElementById('root');
const root = ReactDOM.createRoot(rootEl);
root.render(<VariantD />);
