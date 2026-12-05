import React from 'react';
import { createRoot } from 'react-dom/client';
import { HashRouter } from 'react-router-dom';

// Шрифты лежат в сборке (кириллица + латиница), без обращений к CDN.
import '@fontsource/golos-text/cyrillic-400.css';
import '@fontsource/golos-text/cyrillic-500.css';
import '@fontsource/golos-text/cyrillic-600.css';
import '@fontsource/golos-text/cyrillic-700.css';
import '@fontsource/golos-text/latin-400.css';
import '@fontsource/golos-text/latin-500.css';
import '@fontsource/golos-text/latin-600.css';
import '@fontsource/golos-text/latin-700.css';
import '@fontsource/jetbrains-mono/cyrillic-400.css';
import '@fontsource/jetbrains-mono/cyrillic-500.css';
import '@fontsource/jetbrains-mono/cyrillic-700.css';
import '@fontsource/jetbrains-mono/latin-400.css';
import '@fontsource/jetbrains-mono/latin-500.css';
import '@fontsource/jetbrains-mono/latin-700.css';
import './styles.css';
import './staff.css';
import './pages/classic-workspace.css';

import { App } from './App';
import { ThemeProvider } from './theme';
import './controls.css';

// Пока вкладка была открыта, сайт пересобрали: старых частей страниц на сервере уже нет, и экран не
// загрузится. Один раз перезагружаем страницу сами; если не помогло — об этом скажет экран ошибки.
window.addEventListener('vite:preloadError', (event) => {
  try {
    const last = Number(sessionStorage.getItem('domovoy-reloaded-at') || 0);
    if (Date.now() - last < 30_000) return;
    sessionStorage.setItem('domovoy-reloaded-at', String(Date.now()));
  } catch {
    return;
  }
  event.preventDefault();
  window.location.reload();
});

// Установка на телефон (спека 6, быстрый путь): служебный сценарий даёт значок на экране, запуск без адресной
// строки и экран «Нет связи». Данные он не кэширует. Работает только по HTTPS или на localhost.
if (import.meta.env.PROD && 'serviceWorker' in navigator && window.isSecureContext) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('./sw.js').catch(() => {
      /* без него сайт работает как обычно */
    });
  });
}

const root = document.getElementById('root');
if (root) {
  createRoot(root).render(
    <React.StrictMode>
      <HashRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <ThemeProvider><App /></ThemeProvider>
      </HashRouter>
    </React.StrictMode>,
  );
}
