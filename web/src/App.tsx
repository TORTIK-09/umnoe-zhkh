import { lazy, Suspense, useEffect, useState } from 'react';
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { ChevronDown } from 'lucide-react';
import { IS_MOCK, api, clearAuthSession, getAuthToken, isTabInitialized, markTabInitialized, switchCity } from './api';
import type { Cities, Meta, PortalEmail, PortalUser } from './api';
import { fmtNum, plural } from './lib';
import { AppProvider, useApp, useMetaLoader } from './state';
import { ErrorBoundary, ErrorBox, Loading } from './ui';
import { TimeBar } from './TimeBar';
import { WorkspaceNavigation } from './StaffNavigation';
import { Brand } from './Brand';
import { Priorities } from './pages/Priorities';
import { Appeals } from './pages/Appeals';
import { NewTopics } from './pages/NewTopics';
import { AuthPage } from './pages/AuthPage';
import { CitizenPortal } from './pages/CitizenPortal';
import { WorkerPage } from './pages/WorkerPage';
import { ProfilePage } from './pages/ProfilePage';
import { MenuSearch } from './menu';
import { Assistant } from './Assistant';

const MapPage = lazy(() => import('./pages/MapPage').then(({ MapPage }) => ({ default: MapPage })));
const House = lazy(() => import('./pages/House').then(({ House }) => ({ default: House })));
const Proof = lazy(() => import('./pages/Proof').then(({ Proof }) => ({ default: Proof })));
const AdminUsersPage = lazy(() => import('./pages/AdminUsersPage').then(({ AdminUsersPage }) => ({ default: AdminUsersPage })));
const TasksPage = lazy(() => import('./pages/tasks/TasksPage'));
const OrgsFrame = lazy(() => import('./pages/real/OrgsFrame'));
const AiSettings = lazy(() => import('./pages/AiSettings'));
const SystemSettings = lazy(() => import('./pages/SystemSettings'));
const AnswersCases = lazy(() => import('./pages/real/AnswersCases').then(({ AnswersCases }) => ({ default: AnswersCases })));
const AnswersSummary = lazy(() => import('./pages/real/AnswersSummary').then(({ AnswersSummary }) => ({ default: AnswersSummary })));
const AnswersProof = lazy(() => import('./pages/real/AnswersProof').then(({ AnswersProof }) => ({ default: AnswersProof })));

const OVERSIGHT_NAV = [
  { to: '/tasks', label: 'Заявки' },
  { to: '/', label: 'Приоритеты' },
  { to: '/map', label: 'Карта' },
  { to: '/appeals', label: 'Все обращения' },
  { to: '/topics', label: 'Новые темы' },
  { to: '/proof', label: 'Качество расчёта' },
  { to: '/answers', label: 'Контроль ответов' },
  { to: '/orgs', label: 'Рейтинг управляющих компаний' },
  { to: '/worker', label: 'Обработка жалоб' },
];

const PROFILE_LINK = { to: '/profile', label: 'Профиль' };

const ADMIN_NAV = [
  ...OVERSIGHT_NAV,
  { to: '/admin', label: 'Пользователи и почта' },
  { to: '/settings', label: 'Настройки системы' },
  PROFILE_LINK,
];

const ADMINISTRATOR_NAV = [...OVERSIGHT_NAV, PROFILE_LINK];

const USER_NAV: { to: string; label: string }[] = [
  { to: '/portal', label: 'Мои обращения' },
  { to: '/profile', label: 'Профиль' },
];

const WORKER_NAV = [
  { to: '/tasks', label: 'Заявки' },
  { to: '/map', label: 'Карта' },
  { to: '/profile', label: 'Профиль' },
];

function DatasetSwitch({ fallback }: { fallback?: string }) {
  const [data, setData] = useState<Cities | null>(null);
  useEffect(() => {
    let alive = true;
    api.cities().then((c) => alive && setData(c)).catch(() => {});
    return () => {
      alive = false;
    };
  }, []);
  if (!data || data.cities.length < 2) return fallback ? <b className="workspace-city">{fallback}</b> : null;
  const cur = data.cities.find((c) => c.key === data.current);
  return (
    <div className="city-switch" title={cur?.about}>
      <select value={data.current} onChange={(e) => switchCity(e.target.value)} aria-label="Набор данных">
        {data.cities.map((c) => (
          <option key={c.key} value={c.key}>
            {c.name}
          </option>
        ))}
      </select>
    </div>
  );
}

function WorkspaceTerritory({ meta }: { meta: Meta }) {
  const districts = meta.work_districts ?? [];
  const territories = meta.territories ?? [];
  const real = meta.kind === 'real';
  const groups = [
    { names: districts, single: 'Район', heading: 'Районы', units: ['район', 'района', 'районов'] as const },
    real
      ? { names: territories, single: 'Муниципалитет', heading: 'Муниципалитеты', units: ['муниципалитет', 'муниципалитета', 'муниципалитетов'] as const }
      : { names: territories, single: 'Территория', heading: 'Территории', units: ['территория', 'территории', 'территорий'] as const },
  ].filter(({ names }) => names.length > 0);
  const primary = groups[0];
  if (!primary) return null;

  if (primary.names.length === 1 && territories.length <= 1) {
    const name = primary.names[0];
    const nameIncludesDistrict = districts.length > 0 && /(^|\s)район(\s|$)/iu.test(name);
    return (
      <span className="workspace-territory" title={name}>
        {!nameIncludesDistrict && <span>{primary.single}</span>}
        <strong>{name}</strong>
      </span>
    );
  }

  const count = primary.names.length;
  const [one, few, many] = primary.units;
  return (
    <details className="workspace-territory">
      <summary>
        {count === 1 ? primary.names[0] : `${count} ${plural(count, one, few, many)}`}
        <ChevronDown size={16} aria-hidden="true" />
      </summary>
      <div className="workspace-territory-list">
        {groups.map(({ heading, names }) => (
          <div key={heading}>
            <strong>{heading}</strong>
            <ul>{names.map((name) => <li key={name}>{name}</li>)}</ul>
          </div>
        ))}
      </div>
    </details>
  );
}

const ANALYTICS_PATHS = new Set(['/', '/map', '/appeals', '/topics', '/proof']);

function isRouteAllowedForRole(pathname: string, role: PortalUser['role']): boolean {
  if (pathname === '/profile') return true;
  if (role === 'admin') return true;
  if (role === 'administrator') {
    return !['/admin', '/ai', '/settings'].some((path) => pathname === path || pathname.startsWith(path + '/'));
  }
  if (role === 'worker') {
    return pathname === '/worker' || pathname === '/portal' || pathname === '/map' || pathname === '/tasks' || pathname.startsWith('/tasks/');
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
  const { meta } = useApp();
  const loc = useLocation();
  const nav = useNavigate();
  const [roleBlockBanner, setRoleBlockBanner] = useState<string | null>(null);
  const staff = user.role === 'worker';

  // разделы, для которых в выбранном городе нет данных (карта, отчёт о качестве), не показываем
  const hidden = new Set<string>();
  // инспектору карта доступна только как карта области (спека 5, пункт 13); схема города — раздел аналитики
  if (meta.has_map === false || (staff && meta.map_kind !== 'region')) hidden.add('/map');
  if (meta.has_proof === false) hidden.add('/proof');
  const navItems = (
    user.role === 'admin'
      ? ADMIN_NAV
      : user.role === 'administrator'
        ? ADMINISTRATOR_NAV
        : staff ? WORKER_NAV : USER_NAV
  ).filter((n) => !hidden.has(n.to));
  const showTimeBar =
    (user.role === 'admin' || user.role === 'administrator') &&
    (ANALYTICS_PATHS.has(loc.pathname) || loc.pathname.startsWith('/house/')) &&
    // карта области показывает сегодняшнее состояние — полоса выбора даты на ней ни на что не влияет
    !(loc.pathname === '/map' && meta.map_kind === 'region');
  // Защита от пересылки ссылок между пользователями с разными ролями
  useEffect(() => {
    const p = loc.pathname;
    if (!isRouteAllowedForRole(p, user.role)) {
      const target = defaultHomeForRole(user.role);
      if (p !== '/') {
        setRoleBlockBanner('У вашей учётной записи нет доступа к этому разделу.');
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
    <div className="staff-shell" data-role={user.role}>
      <WorkspaceNavigation user={user} onLogout={onLogout} links={navItems} tools={
        <>
          <MenuSearch role={user.role} hidden={hidden} />
          {IS_MOCK && (
            <span className="badge-mock" title="Данные сгенерированы в браузере, сервер не используется">
              Демо-данные
            </span>
          )}
          <DatasetSwitch fallback={meta.city} />
          <WorkspaceTerritory meta={meta} />
          {showTimeBar && (
            <span className="workspace-city"><span>{fmtNum(meta.houses)} домов · {fmtNum(meta.appeals)} обращений</span></span>
          )}
        </>
      } />
      <div className="workspace-body">
        {showTimeBar && <TimeBar />}
        <main className="staff-main">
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
            <Suspense fallback={<Loading rows={4} />}>
            {isRouteAllowedForRole(loc.pathname, user.role) && <Routes>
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
              {staff && meta.map_kind === 'region' && <Route path="/map" element={<MapPage canOpenHouse={false} />} />}
              {user.role === 'admin' && <Route path="/admin" element={<AdminUsersPage />} />}
              {user.role === 'admin' && <Route path="/ai" element={<AiSettings />} />}
              {user.role === 'admin' && <Route path="/settings/*" element={<SystemSettings />} />}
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
            </Routes>}
            </Suspense>
          </ErrorBoundary>
        </main>
      </div>
      <Assistant user={user} />
    </div>
  );
}

export function App() {
  const [user, setUser] = useState<PortalUser | null>(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [welcomeMail, setWelcomeMail] = useState<PortalEmail | null>(null);
  const loc = useLocation();
  const nav = useNavigate();
  const blockedLink = loc.pathname === '/' || loc.pathname === '/login' ? null : loc.pathname;

  useEffect(() => {
    const token = getAuthToken();
    const tabReady = isTabInitialized();

    if (!token || !tabReady) {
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
        clearAuthSession();
        setUser(null);
      })
      .finally(() => {
        setAuthChecking(false);
      });
  }, []);

  const handleAuthSuccess = (loggedUser: PortalUser, mail?: PortalEmail | null) => {
    setWelcomeMail(mail ?? null);
    if (!blockedLink) nav(defaultHomeForRole(loggedUser.role), { replace: true });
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
        <div className="boot-text">Открываем приложение…</div>
      </div>
    );
  }

  if (!user) {
    return (
      <AuthPage onAuth={handleAuthSuccess} blockedLink={blockedLink} />
    );
  }

  return (
    <AuthenticatedApp
      user={user}
      onUserUpdated={setUser}
      onLogout={handleLogout}
      welcomeMail={welcomeMail}
      onClearWelcomeMail={() => setWelcomeMail(null)}
    />
  );
}

function AuthenticatedApp({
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
  const meta = useMetaLoader();
  if (!meta.data) {
    return (
      <div className="boot">
        <Brand />
        {meta.error ? (
          <ErrorBox message={meta.error} onRetry={meta.reload} />
        ) : (
          <div className="boot-text">Загружаем данные…</div>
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
    <AppProvider meta={m}>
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
