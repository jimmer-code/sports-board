import React from 'react';
import { createRoot } from 'react-dom/client';

import './theme.css';
import './variant-d.css';
import VariantD from './variant-d.jsx';


function initTheme() {
  try {
    const saved = localStorage.getItem('sk-theme-d') || 'dark';
    document.documentElement.setAttribute('data-theme', saved);
  } catch {
    // localStorage may be unavailable in constrained browser contexts.
  }
}


initTheme();

const rootEl = document.getElementById('root');
const root = createRoot(rootEl);
root.render(<VariantD />);
