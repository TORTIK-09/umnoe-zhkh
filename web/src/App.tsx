import { useEffect, useRef, useState } from 'react';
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
import OrgsFrame from './pages/real/OrgsFrame';
import AiSettings from './pages/AiSettings';
import { AnswersCases } from './pages/real/AnswersCases';
import { AnswersSummary } from './pages/real/AnswersSummary';
import { AnswersProof } from './pages/real/AnswersProof';

/** Пункт верхнего меню: ссылка или группа с выпадающим списком. */
type NavLeaf = { to: string; label: string; hint?: string };
type NavEntry = NavLeaf | { label: string; items: NavLeaf[] };

const HOUSES_GROUP: NavEntry = {
  label: 'Дома и обращения',
  items: [
    { to: '/', label: 'Приоритеты проверок', hint: 'какие дома проверять в первую очередь' },
    { to: '/map', label: 'Карта', hint: 'дома на карте города' },
    { to: '/appeals', label: 'Обращения', hint: 'все обращения жителей' },
    { to: '/topics', label: 'Новые темы', hint: 'о чём начали писать чаще' },
    { to: '/proof', label: 'Доказательство', hint: 'насколько точен расчёт' },
  ],
};
const CONTROL_GROUP: NavEntry = {
  label: 'Контроль',
  items: [
    { to: '/answers', label: 'Контроль ответов', hint: 'как организации отвечают жителям' },
    { to: '/orgs', label: 'Рейтинг компаний', hint: 'управляющие компании области' },
  ],
};
const PORTAL_GROUP: NavEntry = {
  label: 'Портал жителя',
  items: [
    { to: '/worker', label: 'Жалобы с портала', hint: 'жалобы, поданные через портал' },
    { to: '/portal', label: 'Подать обращение', hint: 'так портал видит житель' },
  ],
};

const ADMIN_NAV: NavEntry[] = [
  { to: '/tasks', label: 'Заявки' },
  HOUSES_GROUP,
  CONTROL_GROUP,
  PORTAL_GROUP,
  {
    label: 'Настройки',
    items: [
      { to: '/admin', label: 'Пользователи и почта', hint: 'учётные записи и письма' },
      { to: '/ai', label: 'Нейросеть', hint: 'подключение службы нейросети' },
    ],
  },
];

const ADMINISTRATOR_NAV: NavEntry[] = [{ to: '/tasks', label: 'Заявки' }, HOUSES_GROUP, CONTROL_GROUP, PORTAL_GROUP];

const WORKER_NAV: NavEntry[] = [
  { to: '/tasks', label: 'Заявки' },
  { to: '/worker', label: 'Жалобы на исправление' },
  { to: '/portal', label: 'Подать обращение' },
];

const USER_NAV: NavEntry[] = [
  { to: '/portal', label: 'Подача жалобы и мои обращения' },
];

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

/** Группа разделов в верхнем меню: кнопка и выпадающий список под ней. */
function NavGroup({ label, items, pathname }: { label: string; items: NavLeaf[]; pathname: string }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const isOn = (to: string) => (to === '/' ? pathname === '/' || pathname.startsWith('/house/') : pathname === to || pathname.startsWith(to + '/'));
  const current = items.find((i) => isOn(i.to));
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', away);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('mousedown', away);
      document.removeEventListener('keydown', esc);
    };
  }, [open]);
  return (
    <div className={open ? 'nav-group open' : 'nav-group'} ref={ref}>
      <button type="button" className={current ? 'nav-group-btn on' : 'nav-group-btn'} aria-expanded={open} onClick={() => setOpen(!open)}>
        <span>
          {label}
          {current && <span className="nav-group-cur">: {current.label}</span>}
        </span>
        <svg viewBox="0 0 12 12" width="11" height="11" aria-hidden="true">
          <path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {open && (
        <div className="nav-menu">
          {items.map((i) => (
            <NavLink key={i.to} to={i.to} end={i.to === '/'} className={isOn(i.to) ? 'on' : ''}>
              <b>{i.label}</b>
              {i.hint && <small>{i.hint}</small>}
            </NavLink>
          ))}
        </div>
      )}
    </div>
  );
}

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

function isRouteAllowedForRole(pathname: string, role: PortalUser['role']): boolean {
  if (pathname === '/profile') return true;
  if (role === 'admin') return true;
  if (role === 'administrator') {
    return pathname !== '/admin' && !pathname.startsWith('/admin/') && pathname !== '/ai'; // нейросеть настраивает только главный админ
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
  const hidden = new Set<string>();
  if (meta.has_map === false) hidden.add('/map');
  if (meta.has_proof === false) hidden.add('/proof');
  const navItems = (
    user.role === 'admin'
      ? ADMIN_NAV
      : user.role === 'administrator'
        ? ADMINISTRATOR_NAV
        : user.role === 'worker'
          ? WORKER_NAV
          : USER_NAV
  )
    .map((n) => ('items' in n ? { ...n, items: n.items.filter((i) => !hidden.has(i.to)) } : n))
    .filter((n) => ('items' in n ? n.items.length > 0 : !hidden.has(n.to)));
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
    <div className="app" data-role={user.role}>
      <LiquidBackdrop />
      <header className={menuOpen ? 'topbar menu-open' : 'topbar'}>
        <Brand />
        <button type="button" className="nav-toggle" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>
          {menuOpen ? 'Закрыть меню' : 'Меню'}
        </button>
        <nav className="nav" aria-label="Разделы">
          {navItems.map((n) =>
            'items' in n ? (
              <NavGroup key={n.label} label={n.label} items={n.items} pathname={loc.pathname} />
            ) : (
              <NavLink key={n.to} to={n.to} className={({ isActive }) => (isActive ? 'on' : '')}>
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
          <ThemeToggle theme={theme} toggle={toggleTheme} />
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
              </>
            )}
            {user.role === 'admin' && <Route path="/admin" element={<AdminUsersPage />} />}
            {user.role === 'admin' && <Route path="/ai" element={<AiSettings />} />}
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
