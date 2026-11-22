import { NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { IS_MOCK } from './api';
import { fmtNum } from './lib';
import { AppProvider, useApp, useMetaLoader, useTheme } from './state';
import { ErrorBoundary, ErrorBox } from './ui';
import { TimeBar } from './TimeBar';
import { Priorities } from './pages/Priorities';
import { MapPage } from './pages/MapPage';
import { House } from './pages/House';
import { Appeals } from './pages/Appeals';
import { NewTopics } from './pages/NewTopics';
import { Proof } from './pages/Proof';

const NAV: { to: string; label: string }[] = [
  { to: '/', label: 'Приоритеты' },
  { to: '/map', label: 'Карта' },
  { to: '/appeals', label: 'Обращения' },
  { to: '/topics', label: 'Новые темы' },
  { to: '/proof', label: 'Доказательство' },
];

function Brand() {
  return (
    <div className="brand">
      <svg viewBox="0 0 28 28" width="26" height="26" aria-hidden="true">
        <path d="M3.5 13.5 14 4l10.5 9.5V24h-21z" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round" />
        <rect x="11.5" y="15" width="5" height="9" className="brand-door" />
      </svg>
      <span>Домовой</span>
    </div>
  );
}

function ThemeToggle({ theme, toggle }: { theme: string; toggle: () => void }) {
  return (
    <button className="icon-btn" onClick={toggle} title={theme === 'dark' ? 'Светлая тема' : 'Тёмная тема'} aria-label="Переключить тему">
      <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
        {theme === 'dark' ? (
          <g fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
            <circle cx="10" cy="10" r="3.6" />
            <path d="M10 2.2v2M10 15.8v2M2.2 10h2M15.8 10h2M4.5 4.5l1.4 1.4M14.1 14.1l1.4 1.4M4.5 15.5l1.4-1.4M14.1 5.9l1.4-1.4" />
          </g>
        ) : (
          <path d="M16.2 12.1A6.8 6.8 0 0 1 7.9 3.8a6.8 6.8 0 1 0 8.3 8.3z" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
        )}
      </svg>
    </button>
  );
}

function Shell() {
  const { meta, theme, toggleTheme } = useApp();
  const loc = useLocation();
  return (
    <div className="app">
      <header className="topbar">
        <Brand />
        <nav className="nav" aria-label="Разделы">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === '/'} className={({ isActive }) => (isActive || (n.to === '/' && loc.pathname.startsWith('/house/')) ? 'on' : '')}>
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="topbar-right">
          {IS_MOCK && (
            <span className="badge-mock" title="Данные сгенерированы в браузере, сервер не используется">
              демо-данные
            </span>
          )}
          <span className="city">
            <b>{meta.city || 'Город'}</b>
            <span className="num">{fmtNum(meta.houses)}</span> домов · <span className="num">{fmtNum(meta.appeals)}</span> обращений
          </span>
          <ThemeToggle theme={theme} toggle={toggleTheme} />
        </div>
      </header>
      <TimeBar />
      <main className="main">
        <ErrorBoundary resetKey={loc.pathname}>
          <Routes>
            <Route path="/" element={<Priorities />} />
            <Route path="/map" element={<MapPage />} />
            <Route path="/house/:id" element={<House />} />
            <Route path="/appeals" element={<Appeals />} />
            <Route path="/topics" element={<NewTopics />} />
            <Route path="/proof" element={<Proof />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </ErrorBoundary>
      </main>
    </div>
  );
}

export function App() {
  const [theme, toggleTheme] = useTheme();
  const meta = useMetaLoader();
  if (!meta.data) {
    return (
      <div className="boot">
        <Brand />
        {meta.error ? (
          <ErrorBox message={meta.error} onRetry={meta.reload} />
        ) : (
          <div className="boot-text">Загружаем справочники…</div>
        )}
      </div>
    );
  }
  const m = meta.data;
  if (typeof m.date_min !== 'string' || typeof m.date_max !== 'string') {
    return (
      <div className="boot">
        <Brand />
        <ErrorBox message="Сервер не сообщил диапазон дат (date_min, date_max). Пересоберите базу данных." onRetry={meta.reload} />
      </div>
    );
  }
  return (
    <AppProvider meta={m} theme={theme} toggleTheme={toggleTheme}>
      <Shell />
    </AppProvider>
  );
}
