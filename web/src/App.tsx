import { useEffect, useMemo, useState } from 'react';
import { NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { IS_MOCK, api, clearAuthSession, getAuthToken, isTabInitialized, markTabInitialized, switchCity } from './api';
import type { Cities, PortalEmail, PortalUser } from './api';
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
import { AuthPage, LiquidBackdrop } from './pages/AuthPage';
import { CitizenPortal } from './pages/CitizenPortal';
import { WorkerPage } from './pages/WorkerPage';
import { AdminUsersPage } from './pages/AdminUsersPage';
import { ProfilePage } from './pages/ProfilePage';
import TasksPage from './pages/tasks/TasksPage';
import { NetworkAccidentsPage } from './pages/tasks/NetworkAccidents';
import OrgsFrame from './pages/real/OrgsFrame';
import SystemSettings from './pages/SystemSettings';
import { MenuSearch, NavGroup, isOn, navFor } from './menu';
import { AnswersCases } from './pages/real/AnswersCases';
import { AnswersSummary } from './pages/real/AnswersSummary';
import { AnswersProof } from './pages/real/AnswersProof';

/** Выбор города: настоящие данные или вымышленный город. Скрыт, если город на сервере один. */
function CitySwitch({ floating }: { floating?: boolean }) {
  const [data, setData] = useState<Cities | null>(null);
  useEffect(() => {
    let alive = true;
    api.cities().then((c) => alive && setData(c));
    return () => {
      alive = false;
    };
  }, []);
  if (!data || data.cities.length < 2) return null;
  const cur = data.cities.find((c) => c.key === data.current);
  return (
    <label className={floating ? 'city-switch city-switch-floating' : 'city-switch'} title={cur?.about}>
      <span className="city-switch-label">Город</span>
      <select value={data.current} onChange={(e) => switchCity(e.target.value)} aria-label="Выбор города">
        {data.cities.map((c) => (
          <option key={c.key} value={c.key}>
            {c.name}
          </option>
        ))}
      </select>
    </label>
  );
}

const ANALYTICS_PATHS = new Set(['/', '/map', '/appeals', '/topics', '/proof']);

function Brand({ onClick }: { onClick?: () => void }) {
  return (
    <button type="button" className="brand" onClick={onClick} title="На главную">
      <svg viewBox="0 0 28 28" width="26" height="26" aria-hidden="true">
        <path d="M3.5 13.5 14 4l10.5 9.5V24h-21z" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round" />
        <rect x="11.5" y="15" width="5" height="9" className="brand-door" />
      </svg>
      <span>Домовой</span>
    </button>
  );
}

/** Кнопка «меню сверху / меню слева». Выбор запоминается за учётной записью. */
function LayoutToggle({ side, toggle }: { side: boolean; toggle: () => void }) {
  const label = side ? 'Перенести меню наверх' : 'Перенести меню влево';
  return (
    <button className="icon-btn layout-toggle" onClick={toggle} title={label} aria-label={label}>
      <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6">
        <rect x="2.5" y="3.5" width="15" height="13" rx="2" />
        {side ? <path d="M2.5 8h15" /> : <path d="M8 3.5v13" />}
      </svg>
    </button>
  );
}

/** Узкий ли экран: на телефоне меню всегда за кнопкой. */
function usePhone(): boolean {
  const [phone, setPhone] = useState(() => window.matchMedia('(max-width: 720px)').matches);
  useEffect(() => {
    const m = window.matchMedia('(max-width: 720px)');
    const on = () => setPhone(m.matches);
    m.addEventListener('change', on);
    return () => m.removeEventListener('change', on);
  }, []);
  return phone;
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

function isRouteAllowedForRole(pathname: string, role: PortalUser['role']): boolean {
  if (pathname === '/profile') return true;
  if (role === 'admin') return true;
  if (role === 'administrator') {
    // пользователи и настройки системы — только у главного админа
    return pathname !== '/admin' && !pathname.startsWith('/admin/') && pathname !== '/ai' && pathname !== '/settings' && !pathname.startsWith('/settings/');
  }
  if (role === 'worker') {
    return pathname === '/worker' || pathname === '/portal' || pathname === '/tasks' || pathname.startsWith('/tasks/');
  }
  return pathname === '/portal';
}

function defaultHomeForRole(role: PortalUser['role']): string {
  if (role === 'admin' || role === 'administrator') return '/';
  if (role === 'worker') return '/tasks';
  return '/portal';
}

function Shell({
  user,
  onUserUpdated,
  onLogout,
  welcomeMail,
  onClearWelcomeMail,
}: {
  user: PortalUser;
  onUserUpdated: (u: PortalUser) => void;
  onLogout: () => void;
  welcomeMail?: PortalEmail | null;
  onClearWelcomeMail?: () => void;
}) {
  const { meta, theme, toggleTheme } = useApp();
  const loc = useLocation();
  const nav = useNavigate();
  const [roleBlockBanner, setRoleBlockBanner] = useState<string | null>(null);
  // на телефоне разделы и выход спрятаны за кнопкой «Меню» (на широком экране кнопки нет)
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => setMenuOpen(false), [loc.pathname]);

  // разделы, для которых в выбранном городе нет данных (карта, отчёт о качестве), не показываем
  const hidden = useMemo(() => {
    const h = new Set<string>();
    if (meta.has_map === false) h.add('/map');
    if (meta.has_proof === false) h.add('/proof');
    return h;
  }, [meta.has_map, meta.has_proof]);
  const navItems = navFor(user.role, hidden);
  const phone = usePhone();
  const side = user.menu_layout === 'side';
  const inline = side || phone; // пункты групп видны сразу, без выпадающих списков

  // Переезд меню: новое меню выезжает со своей стороны, а страница и «машина времени»
  // плавно сдвигаются с прежнего места (вверх — когда меню уходит влево, вниз — когда возвращается наверх).
  const [switching, setSwitching] = useState<'to-side' | 'to-top' | null>(null);
  useEffect(() => {
    if (!switching) return;
    const t = window.setTimeout(() => setSwitching(null), 600);
    return () => window.clearTimeout(t);
  }, [switching]);

  const toggleLayout = () => {
    const next = side ? 'top' : 'side';
    const bar = document.querySelector<HTMLElement>('.topbar');
    // с какого места страница начнёт движение: высота верхнего меню и ширина бокового
    document.documentElement.style.setProperty('--menu-shift-y', `${side ? 56 : (bar?.offsetHeight ?? 56)}px`);
    document.documentElement.style.setProperty('--menu-shift-x', `${side ? (bar?.offsetWidth ?? 264) : 264}px`);
    setSwitching(next === 'side' ? 'to-side' : 'to-top');
    onUserUpdated({ ...user, menu_layout: next });
    api.setMenuLayout(next).catch(() => {}); // не сохранилось — вид останется до конца сеанса
  };

  const showTimeBar =
    (user.role === 'admin' || user.role === 'administrator') &&
    (ANALYTICS_PATHS.has(loc.pathname) || loc.pathname.startsWith('/house/'));

  // Защита от пересылки ссылок между пользователями с разными ролями
  useEffect(() => {
    const p = loc.pathname;
    if (!isRouteAllowedForRole(p, user.role)) {
      const target = defaultHomeForRole(user.role);
      if (p !== '/') {
        setRoleBlockBanner(
          `Защита от пересылки ссылок: прямая ссылка «${p}» недоступна для вашей роли (${user.role_label}). Выполнен переход в ваш рабочий раздел.`,
        );
      }
      nav(target, { replace: true });
      return;
    }
    api.verifyLink(p).catch((err) => {
      if (err && typeof err === 'object' && 'status' in err && (err as { status: number }).status === 401) {
        onLogout();
      }
    });
  }, [loc.pathname, user.role]);

  return (
    <div className="app" data-role={user.role} data-menu={side ? 'side' : 'top'} data-switching={switching ?? undefined}>
      <LiquidBackdrop />
      <header className={menuOpen ? 'topbar menu-open' : 'topbar'}>
        <Brand onClick={() => nav(defaultHomeForRole(user.role))} />
        <button type="button" className="nav-toggle" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>
          <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">
            {menuOpen ? (
              <path d="M5 5l10 10M15 5 5 15" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            ) : (
              <path d="M3 5.5h14M3 10h14M3 14.5h14" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            )}
          </svg>
          {menuOpen ? 'Закрыть' : 'Меню'}
        </button>
        <MenuSearch role={user.role} hidden={hidden} />
        <nav className="nav" aria-label="Разделы">
          {navItems.map((n) =>
            'items' in n ? (
              <NavGroup key={n.label} label={n.label} items={n.items} pathname={loc.pathname} inline={inline} />
            ) : (
              <NavLink key={n.to} to={n.to} className={isOn(n.to, loc.pathname) ? 'on' : ''}>
                {n.label}
              </NavLink>
            ),
          )}
        </nav>
        <div className="topbar-right">
          {IS_MOCK && (
            <span className="badge-mock" title="Данные сгенерированы в браузере, сервер не используется">
              демо-данные
            </span>
          )}
          <CitySwitch />
          <span className="city">
            <b>{meta.city || 'Город'}</b>
            {(meta.territories ?? []).length > 0 && (
              <span className="territory" title="Закреплённые за вами территории">
                {(meta.territories ?? []).join(', ')} ·{' '}
              </span>
            )}
            <span className="num">{fmtNum(meta.houses)}</span> домов · <span className="num">{fmtNum(meta.appeals)}</span> обращений
          </span>
          <div className="user-pill">
            <span className="user-pill-role">{user.role_label}</span>
            <button type="button" className="user-pill-name" title="Открыть настройки профиля" onClick={() => nav('/profile')}>
              {user.full_name}
            </button>
            <button type="button" className="btn btn-small" onClick={onLogout}>
              Выйти
            </button>
          </div>
          <div className="topbar-tools">
            <LayoutToggle side={side} toggle={toggleLayout} />
            <ThemeToggle theme={theme} toggle={toggleTheme} />
          </div>
        </div>
      </header>
      {showTimeBar && <TimeBar />}
      <main className="main">
        {roleBlockBanner && (
          <div className="security-alert" role="alert" style={{ marginBottom: '0.9rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem' }}>
              <span>{roleBlockBanner}</span>
              <button type="button" className="btn btn-small" onClick={() => setRoleBlockBanner(null)}>
                Понятно
              </button>
            </div>
          </div>
        )}
        <ErrorBoundary resetKey={loc.pathname}>
          <Routes>
            {(user.role === 'admin' || user.role === 'administrator') && (
              <>
                <Route path="/" element={<Priorities />} />
                <Route path="/map" element={<MapPage />} />
                <Route path="/house/:id" element={<House />} />
                <Route path="/appeals" element={<Appeals />} />
                <Route path="/topics" element={<NewTopics />} />
                <Route path="/proof" element={<Proof />} />
                <Route path="/orgs" element={<OrgsFrame />} />
                <Route path="/answers" element={<AnswersCases />} />
                <Route path="/answers/summary" element={<AnswersSummary />} />
                <Route path="/answers/proof" element={<AnswersProof />} />
                <Route path="/network-accidents" element={<NetworkAccidentsPage />} />
              </>
            )}
            {user.role === 'admin' && <Route path="/admin" element={<AdminUsersPage />} />}
            {user.role === 'admin' && <Route path="/settings/*" element={<SystemSettings />} />}
            {user.role === 'admin' && <Route path="/ai" element={<Navigate to="/settings/ai" replace />} />}
            {(user.role === 'worker' || user.role === 'administrator' || user.role === 'admin') && (
              <Route path="/worker" element={<WorkerPage user={user} />} />
            )}
            {(user.role === 'worker' || user.role === 'administrator' || user.role === 'admin') && (
              <Route path="/tasks/*" element={<TasksPage user={user} />} />
            )}
            <Route
              path="/portal"
              element={
                <CitizenPortal
                  user={user}
                  initialMail={welcomeMail}
                  onClearInitialMail={onClearWelcomeMail}
                />
              }
            />
            <Route path="/profile" element={<ProfilePage user={user} onUserUpdated={onUserUpdated} />} />
            <Route path="*" element={<Navigate to={defaultHomeForRole(user.role)} replace />} />
          </Routes>
        </ErrorBoundary>
      </main>
    </div>
  );
}

export function App() {
  const [theme, toggleTheme] = useTheme();
  const [user, setUser] = useState<PortalUser | null>(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [blockedLink, setBlockedLink] = useState<string | null>(null);
  const [welcomeMail, setWelcomeMail] = useState<PortalEmail | null>(null);
  const loc = useLocation();
  const nav = useNavigate();

  useEffect(() => {
    const token = getAuthToken();
    const tabReady = isTabInitialized();
    const initialHashPath = loc.pathname;

    if (!token || !tabReady) {
      if (initialHashPath && initialHashPath !== '/' && initialHashPath !== '/login') {
        setBlockedLink(initialHashPath);
      }
      clearAuthSession();
      setAuthChecking(false);
      return;
    }

    api
      .authMe()
      .then((res) => {
        markTabInitialized();
        setUser(res.user);
      })
      .catch(() => {
        if (initialHashPath && initialHashPath !== '/') {
          setBlockedLink(initialHashPath);
        }
        clearAuthSession();
        setUser(null);
      })
      .finally(() => {
        setAuthChecking(false);
      });
  }, []);

  const handleAuthSuccess = (loggedUser: PortalUser, mail?: PortalEmail | null) => {
    setBlockedLink(null);
    setWelcomeMail(mail ?? null);
    nav(defaultHomeForRole(loggedUser.role), { replace: true });
    setUser(loggedUser);
  };

  const handleLogout = () => {
    api.authLogout().catch(() => {});
    clearAuthSession();
    setUser(null);
    setWelcomeMail(null);
    nav('/', { replace: true });
  };

  if (authChecking) {
    return (
      <div className="boot">
        <Brand />
        <div className="boot-text">Проверка авторизации и подписи сессии…</div>
      </div>
    );
  }

  if (!user) {
    return (
      <>
        <CitySwitch floating />
        <AuthPage
          onAuth={handleAuthSuccess}
          blockedLink={blockedLink}
          theme={theme}
          toggleTheme={toggleTheme}
        />
      </>
    );
  }

  return (
    <AuthenticatedApp
      user={user}
      onUserUpdated={setUser}
      onLogout={handleLogout}
      theme={theme}
      toggleTheme={toggleTheme}
      welcomeMail={welcomeMail}
      onClearWelcomeMail={() => setWelcomeMail(null)}
    />
  );
}

function AuthenticatedApp({
  user,
  onUserUpdated,
  onLogout,
  theme,
  toggleTheme,
  welcomeMail,
  onClearWelcomeMail,
}: {
  user: PortalUser;
  onUserUpdated: (u: PortalUser) => void;
  onLogout: () => void;
  theme: 'light' | 'dark';
  toggleTheme: () => void;
  welcomeMail?: PortalEmail | null;
  onClearWelcomeMail?: () => void;
}) {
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
      <Shell
        user={user}
        onUserUpdated={onUserUpdated}
        onLogout={onLogout}
        welcomeMail={welcomeMail}
        onClearWelcomeMail={onClearWelcomeMail}
      />
    </AppProvider>
  );
}
