// 入口: 挂载 VariantD (SportsBoard Dashboard)

(function initTheme() {
  try {
    const saved = localStorage.getItem('sk-theme-d') || 'dark';
    document.documentElement.setAttribute('data-theme', saved);
  } catch {}
})();

const rootEl = document.getElementById('root');
const root = ReactDOM.createRoot(rootEl);
root.render(<VariantD />);
