// Меню «Домового»: разделы по ролям, поиск по разделам и группа с выпадающим списком.
import { useEffect, useMemo, useRef, useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import type { UserRole } from './api';

/** Пункт меню: ссылка или группа. `words` — как ещё человек может назвать раздел (для поиска). */
export type NavLeaf = { to: string; label: string; hint?: string; words?: string };
export type NavEntry = NavLeaf | { label: string; items: NavLeaf[] };

const HOUSES_GROUP: NavEntry = {
  label: 'Дома и обращения',
  items: [
    { to: '/', label: 'Приоритеты проверок', hint: 'какие дома проверять в первую очередь', words: 'риск рейтинг домов очередь проверок опасные дома план на неделю главная' },
    { to: '/map', label: 'Карта', hint: 'дома на карте города', words: 'карта города районы где находится' },
    { to: '/appeals', label: 'Обращения', hint: 'все обращения жителей', words: 'жалобы заявления письма жителей список обращений' },
    { to: '/topics', label: 'Новые темы', hint: 'о чём начали писать чаще', words: 'всплеск тренды рост жалоб новые проблемы' },
    { to: '/proof', label: 'Доказательство', hint: 'насколько точен расчёт', words: 'точность проверка расчёта качество модели отчёт' },
  ],
};
const CONTROL_GROUP: NavEntry = {
  label: 'Контроль',
  items: [
    { to: '/answers', label: 'Контроль ответов', hint: 'как организации отвечают жителям', words: 'ответы отписки сроки ответа не ответили просрочка' },
    { to: '/orgs', label: 'Рейтинг компаний', hint: 'управляющие компании области', words: 'ук управляющие компании жэу тсж рейтинг организаций худшие лучшие' },
  ],
};
const PORTAL_GROUP: NavEntry = {
  label: 'Портал жителя',
  items: [
    { to: '/worker', label: 'Жалобы с портала', hint: 'жалобы, поданные через портал', words: 'жалобы на исправление портал работник исправить' },
    { to: '/portal', label: 'Подать обращение', hint: 'так портал видит житель', words: 'написать жалобу создать обращение заявление житель' },
  ],
};
const TASKS: NavLeaf = { to: '/tasks', label: 'Заявки', hint: 'заявки инспекторов', words: 'задачи работа инспекторы очередь' };

const NAV: Record<UserRole, NavEntry[]> = {
  admin: [
    TASKS,
    HOUSES_GROUP,
    CONTROL_GROUP,
    PORTAL_GROUP,
    {
      label: 'Управление',
      items: [
        { to: '/admin', label: 'Пользователи', hint: 'учётные записи, роли, блокировка', words: 'сотрудники аккаунты создать пользователя инспектора добавить права роли заблокировать' },
        { to: '/settings', label: 'Настройки системы', hint: 'почта, нейросеть', words: 'настройки параметры конфигурация smtp почта нейросеть ии' },
      ],
    },
  ],
  administrator: [TASKS, HOUSES_GROUP, CONTROL_GROUP, PORTAL_GROUP],
  worker: [
    { to: '/tasks/my', label: 'Мои заявки', hint: 'выезды на сегодня и новые заявки', words: 'задачи работа выезды сегодня взять в работу список' },
    { to: '/tasks/calendar', label: 'Календарь выездов', hint: 'выезды на две недели вперёд', words: 'расписание план даты когда ехать перенести' },
    PORTAL_GROUP,
  ],
  user: [{ to: '/portal', label: 'Мои обращения', hint: 'подать жалобу и следить за ответом', words: 'жалоба подать заявление статус' }],
};

/** Что ещё можно найти поиском, хотя отдельного пункта в меню нет. */
const EXTRA: Record<UserRole, NavLeaf[]> = {
  admin: [
    { to: '/tasks/review', label: 'Заявки: на рассмотрении', words: 'новые заявки ждут ответа муниципалитет передать инспектору отозвать отклонить' },
    { to: '/tasks/out-of-scope', label: 'Заявки: не по теме', words: 'перенаправить чужие не наши не по полномочиям мусор' },
    { to: '/tasks/load', label: 'Заявки: нагрузка инспекторов', words: 'загрузка перегруз кто занят выровнять переброс отсутствует отпуск больничный' },
    { to: '/tasks/districts', label: 'Заявки: районы и улицы', words: 'справочник улиц район улица добавить' },
    { to: '/settings/mail', label: 'Настройки: почта', words: 'smtp письма отправитель почтовый сервер журнал писем email' },
    { to: '/settings/ai', label: 'Настройки: нейросеть', words: 'ии искусственный интеллект модель подключение адрес службы' },
    { to: '/answers/summary', label: 'Контроль ответов: сводка', words: 'итоги статистика ответов' },
    { to: '/network-accidents', label: 'Сетевые аварии', words: 'сетевая авария аварии улицы сроки массовая отбивка шаблон' },
  ],
  administrator: [
    { to: '/tasks/review', label: 'Заявки: на рассмотрении', words: 'новые заявки ждут ответа муниципалитет передать инспектору отозвать отклонить' },
    { to: '/tasks/out-of-scope', label: 'Заявки: не по теме', words: 'перенаправить чужие не наши не по полномочиям мусор' },
    { to: '/tasks/load', label: 'Заявки: нагрузка инспекторов', words: 'загрузка перегруз кто занят выровнять переброс отсутствует отпуск больничный' },
    { to: '/tasks/districts', label: 'Заявки: районы и улицы', words: 'справочник улиц район улица добавить' },
    { to: '/answers/summary', label: 'Контроль ответов: сводка', words: 'итоги статистика ответов' },
    { to: '/network-accidents', label: 'Сетевые аварии', words: 'сетевая авария аварии улицы сроки массовая отбивка шаблон' },
  ],
  worker: [],
  user: [],
};
const PROFILE: NavLeaf = { to: '/profile', label: 'Мой профиль', hint: 'имя, почта, пароль', words: 'личный кабинет сменить пароль мои данные аккаунт телефон' };

export function navFor(role: UserRole, hidden: Set<string>): NavEntry[] {
  return NAV[role]
    .map((n) => ('items' in n ? { ...n, items: n.items.filter((i) => !hidden.has(i.to)) } : n))
    .filter((n) => ('items' in n ? n.items.length > 0 : !hidden.has(n.to)));
}

export function isOn(to: string, pathname: string): boolean {
  if (to === '/') return pathname === '/' || pathname.startsWith('/house/');
  if (to === '/tasks/my') return pathname === '/tasks' || pathname === '/tasks/' || pathname.startsWith('/tasks/my');
  return pathname === to || pathname.startsWith(to + '/');
}

// ---------------------------------------------------------------- поиск по меню

const EN = "qwertyuiop[]asdfghjkl;'zxcvbnm,.`";
const RU = 'йцукенгшщзхъфывапролджэячсмитьбюё';

/** «pfzdrb» → «заявки»: человек набрал русское слово в английской раскладке. */
function toRussianKeys(s: string): string {
  return [...s].map((ch) => (EN.includes(ch) ? RU[EN.indexOf(ch)] : ch)).join('');
}

function norm(s: string): string {
  return s.toLowerCase().replace(/ё/g, 'е').replace(/[^a-zа-я0-9]+/g, ' ').trim();
}

/** Грубая основа слова: «заявками» и «заявки» должны находить «заявка». */
function stem(w: string): string {
  return w.length > 4 ? w.replace(/(ами|ями|ого|ему|ыми|ими|ах|ях|ов|ев|ей|ой|ий|ый|ая|яя|ое|ее|ые|ие|ам|ям|ом|ем|ую|юю|а|я|ы|и|у|ю|е|о|ь)$/, '') : w;
}

function distance(a: string, b: string, max: number): number {
  if (Math.abs(a.length - b.length) > max) return max + 1;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    prev = cur;
  }
  return prev[b.length];
}

/** Насколько слово запроса подходит к слову раздела: 0 — никак. */
function wordScore(q: string, w: string): number {
  if (w === q) return 10;
  if (w.startsWith(q)) return 8;
  const qs = stem(q);
  const ws = stem(w);
  if (qs.length >= 3 && (ws.startsWith(qs) || qs.startsWith(ws))) return 7;
  if (q.length >= 3 && w.includes(q)) return 5;
  const max = q.length >= 7 ? 2 : q.length >= 4 ? 1 : 0; // опечатки
  if (max && distance(qs, ws.slice(0, qs.length + max), max) <= max) return 3;
  return 0;
}

interface Target extends NavLeaf {
  group?: string;
}

function score(query: string, t: Target): number {
  const label = norm(t.label).split(' ');
  const rest = norm(`${t.group ?? ''} ${t.hint ?? ''} ${t.words ?? ''}`).split(' ');
  let total = 0;
  for (const q of query.split(' ')) {
    const inLabel = Math.max(0, ...label.map((w) => wordScore(q, w)));
    const inRest = Math.max(0, ...rest.map((w) => wordScore(q, w)));
    const best = Math.max(inLabel * 2, inRest);
    if (!best) return 0; // каждое слово запроса должно к чему-то подойти
    total += best;
  }
  return total;
}

export function searchMenu(raw: string, targets: Target[]): Target[] {
  const direct = norm(raw);
  if (!direct) return [];
  const swapped = norm(toRussianKeys(raw.toLowerCase()));
  return targets
    .map((t) => ({ t, s: Math.max(score(direct, t), swapped !== direct ? score(swapped, t) : 0) }))
    .filter((x) => x.s > 0)
    .sort((a, b) => b.s - a.s)
    .slice(0, 7)
    .map((x) => x.t);
}

export function searchTargets(role: UserRole, hidden: Set<string>): Target[] {
  const out: Target[] = [];
  for (const n of navFor(role, hidden)) {
    if ('items' in n) out.push(...n.items.map((i) => ({ ...i, group: n.label })));
    else out.push(n);
  }
  return [...out, ...EXTRA[role], PROFILE];
}

/** Поле «Найти раздел»: ищет по названию, по смыслу, с опечатками и в чужой раскладке. */
export function MenuSearch({ role, hidden }: { role: UserRole; hidden: Set<string> }) {
  const nav = useNavigate();
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const targets = useMemo(() => searchTargets(role, hidden), [role, hidden]);
  const found = useMemo(() => searchMenu(q, targets), [q, targets]);

  useEffect(() => setAt(0), [q]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        input.current?.focus();
      }
    };
    const away = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('keydown', key);
    document.addEventListener('mousedown', away);
    return () => {
      document.removeEventListener('keydown', key);
      document.removeEventListener('mousedown', away);
    };
  }, []);

  const go = (t: Target) => {
    setQ('');
    setOpen(false);
    input.current?.blur();
    nav(t.to);
  };

  return (
    <div className="menu-search" ref={box}>
      <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
        <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.8" />
        <path d="m13 13 4.5 4.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
      </svg>
      <input
        ref={input}
        type="search"
        value={q}
        placeholder="Найти раздел"
        aria-label="Поиск по разделам меню"
        role="combobox"
        aria-expanded={open && q.trim() !== ''}
        aria-controls="menu-search-list"
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') {
            e.preventDefault();
            setAt((i) => Math.min(i + 1, found.length - 1));
          } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            setAt((i) => Math.max(i - 1, 0));
          } else if (e.key === 'Enter' && found[at]) {
            e.preventDefault();
            go(found[at]);
          } else if (e.key === 'Escape') {
            setQ('');
            setOpen(false);
          }
        }}
      />
      {open && q.trim() !== '' && (
        <div className="menu-search-list" id="menu-search-list" role="listbox">
          {found.length === 0 ? (
            <div className="menu-search-empty">Такого раздела нет. Попробуйте другое слово: «заявки», «почта», «пароль».</div>
          ) : (
            found.map((t, i) => (
              <button key={t.to} type="button" role="option" aria-selected={i === at} className={i === at ? 'on' : ''} onMouseEnter={() => setAt(i)} onClick={() => go(t)}>
                <b>{t.label}</b>
                <small>{[t.group, t.hint].filter(Boolean).join(' · ')}</small>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );
}

/** Группа разделов. `inline` — меню слева или на телефоне: пункты видны сразу, без выпадающего списка. */
export function NavGroup({ label, items, pathname, inline }: { label: string; items: NavLeaf[]; pathname: string; inline: boolean }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const current = items.find((i) => isOn(i.to, pathname));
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

  const links = items.map((i) => (
    <NavLink key={i.to} to={i.to} end={i.to === '/'} className={isOn(i.to, pathname) ? 'on' : ''}>
      <b>{i.label}</b>
      {i.hint && <small>{i.hint}</small>}
    </NavLink>
  ));

  if (inline) {
    return (
      <div className="nav-section">
        <div className="nav-section-title">{label}</div>
        {links}
      </div>
    );
  }
  return (
    <div className={open ? 'nav-group open' : 'nav-group'} ref={ref}>
      <button type="button" className={current ? 'nav-group-btn on' : 'nav-group-btn'} aria-expanded={open} onClick={() => setOpen(!open)}>
        <span>{label}</span>
        <svg viewBox="0 0 12 12" width="11" height="11" aria-hidden="true">
          <path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {open && <div className="nav-menu">{links}</div>}
    </div>
  );
}
