// Спека 4, часть 1: страница «Заявки». Вкладки зависят от роли; имя вкладки стоит в адресе
// (/tasks/review), поэтому ссылкой можно поделиться, а обновление страницы вкладку не сбрасывает.
import { useState } from 'react';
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
import Letters from './Letters';
import OutOfScope from './OutOfScope';
import Load from './Load';

interface Tab {
  /** часть адреса после /tasks/ */
  slug: string;
  label: string;
  /** число на вкладке; undefined — без числа */
  count: (s: Summary) => number | undefined;
  view: ComponentType<TaskTabProps>;
}

const INSPECTOR_TABS: Tab[] = [
  { slug: 'my', label: 'Заявки', count: (s) => s.mine, view: MyTasks },
  { slug: 'out-of-scope', label: 'Не по теме', count: (s) => s.out_of_scope, view: OutOfScope },
  { slug: 'letters', label: 'Письма', count: () => undefined, view: Letters },
];
const ADMIN_TABS: Tab[] = [
  { slug: 'review', label: 'На рассмотрении', count: (s) => s.review, view: Review },
  { slug: 'out-of-scope', label: 'Не по теме', count: (s) => s.out_of_scope, view: OutOfScope },
  { slug: 'load', label: 'Нагрузка', count: () => undefined, view: Load },
];

export default function TasksPage({ user }: { user: PortalUser }) {
  const loc = useLocation();
  const tabs = user.role === 'worker' ? INSPECTOR_TABS : ADMIN_TABS;
  const slug = loc.pathname.replace(/^\/tasks\/?/, '').split('/')[0];
  const tab = tabs.find((t) => t.slug === slug) ?? tabs[0];

  const summary = useApi(() => tasksApi.summary(), []);
  // после «перейти к следующему дню» вкладка открывается заново — со свежими данными
  const [epoch, setEpoch] = useState(0);
  const [askNextDay, setAskNextDay] = useState(false);
  const [dayMsg, setDayMsg] = useState<string | null>(null);

  const s = summary.data;
  const View = tab.view;

  return (
    <div className="page tk tk-page">
      <header className="tk-head">
        <h1>Заявки</h1>
        {s && (
          <div className="tk-today">
            Сегодня: {s.weekday}, {dayWords(s.today, true)}
          </div>
        )}
        {s?.demo && user.role === 'admin' && (
          <BigButton className="tk-btn-small" onClick={() => setAskNextDay(true)}>
            Показ: перейти к следующему дню
          </BigButton>
        )}
      </header>

      <nav className="tk-tabs" aria-label="Разделы заявок">
        {tabs.map((t) => {
          const n = s ? t.count(s) : undefined;
          return (
            <NavLink key={t.slug} to={`/tasks/${t.slug}`} className={t.slug === tab.slug ? 'tk-tabs-item on' : 'tk-tabs-item'} aria-current={t.slug === tab.slug ? 'page' : undefined}>
              {t.label}
              {n !== undefined && (
                <span className="tk-tabs-count">
                  <span className="tk-visually-hidden">, заявок: </span>
                  {n}
                </span>
              )}
            </NavLink>
          );
        })}
      </nav>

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
