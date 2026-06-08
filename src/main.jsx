import React from 'react';
import { createRoot } from 'react-dom/client';

import './theme.css';
import './variant-d.css';
import VariantD from './variant-d.jsx';


const THEME_COOKIE = 'sk-theme-d';


function readThemeCookie() {
  try {
    const value = document.cookie
      .split('; ')
      .find((item) => item.startsWith(`${THEME_COOKIE}=`))
      ?.split('=')
      .slice(1)
      .join('=');
    const theme = value ? decodeURIComponent(value) : '';
    return theme === 'dark' || theme === 'light' ? theme : 'light';
  } catch {
    return 'light';
  }
}


function initTheme() {
  document.documentElement.setAttribute('data-theme', readThemeCookie());
}


initTheme();

const rootEl = document.getElementById('root');
const root = createRoot(rootEl);
root.render(<VariantD />);
