// Спека 4, часть 1: страница «Заявки». Вкладки зависят от роли; имя вкладки стоит в адресе
// (/tasks/review), поэтому ссылкой можно поделиться, а обновление страницы вкладку не сбрасывает.
import { useState } from 'react';
import { CalendarDays } from 'lucide-react';
import { createPortal } from 'react-dom';
import type { ComponentType } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import type { PortalUser } from '../../api';
import { useApi } from '../../state';
import { tasksApi } from './api';
import type { Summary } from './api';
import { BigButton, ConfirmDialog, LoadingLine, Notice, dayWords } from './kit';
import type { TaskTabProps } from './kit';
import MyTasks from './MyTasks';
import Review from './Review';
import Calendar from './Calendar';
import Districts from './Districts';
import OutOfScope from './OutOfScope';
import Load from './Load';
import Accidents from './Accidents';
import Checks from './Checks';

interface Tab {
  /** часть адреса после /tasks/ */
  slug: string;
  label: string;
  count: (s: Summary) => number | undefined;
  /** что значит число — для тех, кто слушает экран */
  countOf?: string;
  view: ComponentType<TaskTabProps>;
}

const INSPECTOR_TABS: Tab[] = [
  { slug: 'my', label: 'Мои заявки', count: (s) => s.mine, view: MyTasks },
  { slug: 'calendar', label: 'Календарь', count: (s) => s.visits_today, countOf: 'выездов сегодня', view: Calendar },
];
const ADMIN_TABS: Tab[] = [
  { slug: 'review', label: 'На рассмотрении', count: (s) => s.review, view: Review },
  { slug: 'out-of-scope', label: 'Не по теме', count: (s) => s.out_of_scope, view: OutOfScope },
  { slug: 'load', label: 'Нагрузка', count: () => undefined, view: Load },
  { slug: 'districts', label: 'Районы', count: () => undefined, view: Districts },
  { slug: 'accidents', label: 'Сетевые аварии', count: () => undefined, view: Accidents },
  { slug: 'checks', label: 'Проверка', count: (s) => s.checks || undefined, countOf: 'расхождений с нейросетью', view: Checks },
];

export default function TasksPage({ user }: { user: PortalUser }) {
  const loc = useLocation();
  const inspector = user.role === 'worker';
  const tabs = inspector ? INSPECTOR_TABS : ADMIN_TABS;
  const slug = loc.pathname.replace(/^\/tasks\/?/, '').split('/')[0];
  const tab = tabs.find((t) => t.slug === slug) ?? tabs[0];
  const journal = inspector && tab.slug === 'my';

  const summary = useApi(() => tasksApi.summary(), []);
  // после «перейти к следующему дню» вкладка открывается заново — со свежими данными
  const [epoch, setEpoch] = useState(0);
  const [askNextDay, setAskNextDay] = useState(false);
  const [dayMsg, setDayMsg] = useState<string | null>(null);

  const s = summary.data;
  const View = tab.view;
  const links = (className: string) =>
    tabs.map((t) => {
      const n = s ? t.count(s) : undefined;
      return (
        <NavLink key={t.slug} to={`/tasks/${t.slug}`} className={t.slug === tab.slug ? `${className} on` : className} aria-current={t.slug === tab.slug ? 'page' : undefined}>
          {t.label}
          {n !== undefined && (
            <span className="tk-tabs-count">
              <span className="tk-visually-hidden">, {t.countOf ?? 'заявок'}: </span>
              {n}
            </span>
          )}
        </NavLink>
      );
    });

  return (
    <div className={`page tk tk-page${inspector ? ' tk-page-inspector' : ''}`}>
      <header className="tk-head">
        <div>
          <h1>{journal ? 'Журнал заявок' : tab.label}</h1>
        </div>
        {s && (
          <time className="tk-today" dateTime={s.today}>
            <CalendarDays size={18} aria-hidden="true" /> {s.weekday}, {dayWords(s.today, true)}
          </time>
        )}
        {s?.demo && user.role === 'admin' && (
          <BigButton className="tk-btn-small" onClick={() => setAskNextDay(true)}>
            Показ: перейти к следующему дню
          </BigButton>
        )}
      </header>

      <nav className={`tk-tabs${inspector ? ' tk-tabs-inspector' : ''}`} aria-label="Разделы заявок">
        {links('tk-tabs-item')}
      </nav>
      {/* на телефоне у инспектора вкладки — две большие кнопки внизу экрана */}
      {inspector &&
        createPortal(
          <nav className="tk tk-bottombar" aria-label="Разделы заявок">
            {links('tk-bottombar-item')}
          </nav>,
          document.body,
        )}

      {dayMsg && (
        <Notice kind="ok" onClose={() => setDayMsg(null)}>
          {dayMsg}
        </Notice>
      )}

      {s ? (
        <View key={`${tab.slug}:${epoch}`} user={user} today={s.today} onChanged={summary.reload} />
      ) : summary.error ? (
        <Notice kind="error" action={<BigButton onClick={summary.reload}>Повторить</BigButton>}>
          {summary.error}
        </Notice>
      ) : (
        <LoadingLine>Загружаем заявки…</LoadingLine>
      )}

      {askNextDay && (
        <ConfirmDialog
          title="Показ: перейти к следующему дню"
          confirmLabel="Перейти к следующему дню"
          onCancel={() => setAskNextDay(false)}
          onConfirm={async () => {
            const res = await tasksApi.nextDay();
            setAskNextDay(false);
            setDayMsg(`Теперь в показе «сегодня» — ${dayWords(res.today, true)}. Сроки и планы пересчитаны.`);
            summary.reload();
            setEpoch((e) => e + 1);
          }}
        >
          <p className="tk-line">
            Это кнопка только для показа. «Сегодня» в системе сдвинется на один день вперёд — для всех, кто сейчас работает с заявками. Сроки
            станут на день ближе, планы инспекторов пересчитаются, а заявки, по которым за три рабочих дня не ответили, перейдут к инспекторам.
          </p>
          <p className="tk-line">Сдвигается только дата показа, часы на компьютере остаются прежними. Вернуться на день назад нельзя.</p>
        </ConfirmDialog>
      )}
    </div>
  );
}
