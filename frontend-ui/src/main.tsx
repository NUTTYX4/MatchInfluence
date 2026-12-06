import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import './styles/lavender-glass.css';
import { applyVisualPreferences, getPreferences } from './utils/preferences';
import App from './App.tsx';

applyVisualPreferences(getPreferences());

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
