import { useState } from 'react';
import type { ReactNode } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import {
  Building, ChartColumn, ClipboardCheck, ClipboardList, FileChartColumn, House, LogOut, Map, MessageSquare, PanelLeft,
  Settings2, Tag, UserRound, Users, Wrench,
} from 'lucide-react';
import type { PortalUser } from './api';
import { Brand } from './Brand';

const ICONS: Record<string, typeof House> = {
  '/': ChartColumn,
  '/tasks': ClipboardList,
  '/map': Map,
  '/appeals': MessageSquare,
  '/topics': Tag,
  '/proof': FileChartColumn,
  '/answers': ClipboardCheck,
  '/orgs': Building,
  '/admin': Users,
  '/settings': Settings2,
  '/worker': Wrench,
  '/portal': House,
  '/profile': UserRound,
};

function sectionFor(to: string) {
  if (['/tasks', '/', '/map'].includes(to)) return 'Проверки';
  if (['/appeals', '/topics'].includes(to)) return 'Темы и сообщения';
  if (['/answers', '/orgs', '/proof'].includes(to)) return 'Контроль';
  if (to === '/profile') return '';
  return 'Управление';
}

export function WorkspaceNavigation({ user, onLogout, links, tools }: {
  user: PortalUser;
  onLogout: () => void;
  links: { to: string; label: string }[];
  tools: ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(() => window.matchMedia('(max-width: 660px)').matches);
  const toggleLabel = collapsed ? 'Развернуть меню' : 'Свернуть меню';
  const { pathname } = useLocation();
  const sections = links.length > 3
    ? ['Проверки', 'Темы и сообщения', 'Контроль', 'Управление', ''].map((title) => ({ title, items: links.filter(({ to }) => sectionFor(to) === title) }))
    : [{ title: '', items: links }];
  return (
    <>
      <aside className="staff-sidebar" data-collapsed={collapsed}>
        <div className="staff-brand"><Brand /></div>
        <nav id="staff-menu" className="staff-nav" aria-label="Рабочие разделы">
          {sections.filter(({ items }) => items.length).map(({ title, items }) => (
            <div className="staff-nav-group" key={title}>
              {title && <div className="staff-nav-label">{title}</div>}
              {items.map(({ to, label }) => {
                const Icon = ICONS[to] ?? House;
                const houseDetail = to === '/' && pathname.startsWith('/house/');
                return (
                  <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => isActive || houseDetail ? 'active' : undefined}
                    onClick={() => {
                      if (window.matchMedia('(max-width: 660px)').matches) setCollapsed(true);
                    }} aria-label={label} title={collapsed ? label : undefined}>
                    <Icon size={18} strokeWidth={1.7} aria-hidden="true" />
                    <span>{label}</span>
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>
        <div className="staff-sidebar-footer">
          <div className="staff-identity">
            <span>{user.full_name}</span>
            <small>{user.role_label}</small>
          </div>
          <button type="button" className="staff-signout" onClick={onLogout} aria-label="Выйти" title={collapsed ? 'Выйти' : undefined}>
            <LogOut size={18} strokeWidth={1.7} aria-hidden="true" />
            <span>Выйти</span>
          </button>
        </div>
      </aside>
      <header className="staff-topbar">
        <button type="button" className="staff-menu-toggle" onClick={() => setCollapsed(!collapsed)}
          aria-controls="staff-menu" aria-expanded={!collapsed} aria-label={toggleLabel} title={toggleLabel}>
          <PanelLeft size={18} strokeWidth={1.7} aria-hidden="true" />
          <span>Меню</span>
        </button>
        <div className="staff-topbar-tools">{tools}</div>
      </header>
    </>
  );
}
