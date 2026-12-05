// «Настройки системы»: всё, что настраивает главный админ, в одном месте — почта, нейросеть, интеграции, загрузка заявок.
import { NavLink, useLocation } from 'react-router-dom';
import { AdminUsersPage } from './AdminUsersPage';
import AiSettings from './AiSettings';
import Integrations from './Integrations';
import ImportFolder from './ImportFolder';
import './tasks/tasks.css';

const PARTS = [
  { slug: 'mail', label: 'Почта' },
  { slug: 'ai', label: 'Нейросеть' },
  { slug: 'integrations', label: 'Интеграции' },
  { slug: 'import', label: 'Загрузка заявок' },
] as const;

export default function SystemSettings() {
  const loc = useLocation();
  const slug = loc.pathname.replace(/^\/settings\/?/, '').split('/')[0];
  const part = PARTS.find((p) => p.slug === slug) ?? PARTS[0];
  return (
    <div className="tk tk-page">
      <div className="tk-head">
        <h1>Настройки системы</h1>
      </div>
      <nav className="tk-tabs" aria-label="Разделы настроек">
        {PARTS.map((p) => (
          <NavLink key={p.slug} to={`/settings/${p.slug}`} className={p.slug === part.slug ? 'tk-tabs-item on' : 'tk-tabs-item'} aria-current={p.slug === part.slug ? 'page' : undefined}>
            {p.label}
          </NavLink>
        ))}
      </nav>
      <div className="tk-tab">{part.slug === 'ai' ? <AiSettings embedded /> : part.slug === 'integrations' ? <Integrations /> : part.slug === 'import' ? <ImportFolder /> : <AdminUsersPage part="mail" />}</div>
    </div>
  );
}
