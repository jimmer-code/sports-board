import React from 'react';
import { createRoot } from 'react-dom/client';

import './theme.css';
import './variant-d.css';
import './pitwall.css';
import VariantD from './variant-d.jsx';
import StandingsPage from './standings.jsx';
import F1Page from './f1.jsx';
import F1PitwallPage from './f1-pitwall.jsx';
import { syncThemeColor } from './shared-helpers.jsx';


const THEME_COOKIE = 'sk-theme-d';


function readThemeCookie() {
  try {
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search);
      const paramTheme = params.get('theme');
      if (paramTheme === 'dark' || paramTheme === 'light') return paramTheme;
    }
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
  syncThemeColor();
}


function getRoute() {
  const path = window.location.pathname.replace(/\/+$/, '');
  if (path === '/standings') return 'standings';
  if (path === '/f1/pitwall') return 'f1-pitwall';
  if (path === '/f1') return 'f1';
  return 'schedule';
}


initTheme();

const rootEl = document.getElementById('root');
const root = createRoot(rootEl);
const route = getRoute();
root.render(
  route === 'standings' ? <StandingsPage />
    : route === 'f1-pitwall' ? <F1PitwallPage />
      : route === 'f1' ? <F1Page />
      : <VariantD />
);
