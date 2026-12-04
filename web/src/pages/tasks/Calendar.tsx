// Спека 4: вкладка инспектора «Календарь» — выезды на две недели по дням, первые и повторные отдельно.
// Дату выезда можно перенести прямо отсюда. Просроченные даты сервер кладёт в сегодняшний день.
import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { errorText, tasksApi } from './api';
import type { CalendarDay, CalendarResponse, Task } from './api';
import { BigButton, DaysLeft, Hint, LoadingLine, Mark, Notice, SeverityBadge, countDays, dayNear, dayWords, weekdayWords } from './kit';
import type { TaskTabProps } from './kit';
import { TaskCardDialog } from './TaskCard';
import { RescheduleDialog } from './VisitDialogs';
import type { Workdays } from './VisitDialogs';

/** сколько дней показываем */
const SHOWN = 14;
/** сколько дней спрашиваем: остальное нужно только чтобы знать выходные в окне переноса */
const ASKED = 35;

type Act = { kind: 'move' | 'card'; task: Task };

function VisitRow({ t, onAct }: { t: Task; onAct: (a: Act) => void }) {
  return (
    <li className="tk-cal-row">
      <div className="tk-cal-row-main">
        <div className="tk-cal-address">{t.address}</div>
        <div className="tk-task-sub">
          {t.group_name}
          {t.district ? ` · Район: ${t.district}` : ''}
        </div>
        <div className="tk-badges">
          {t.arrived && <Mark tone="ok">Вы на месте — отметьте итог на вкладке «Заявки»</Mark>}
          {t.visit_overdue_days > 0 && <Mark tone="alert">Дата выезда прошла {countDays(t.visit_overdue_days)} назад</Mark>}
          <SeverityBadge level={t.severity} name={t.severity_name} />
          <DaysLeft days={t.days_left} />
        </div>
      </div>
      <div className="tk-cal-row-actions">
        {!t.arrived && <BigButton onClick={() => onAct({ kind: 'move', task: t })}>Перенести</BigButton>}
        <BigButton variant="quiet" onClick={() => onAct({ kind: 'card', task: t })}>
          Открыть
        </BigButton>
      </div>
    </li>
  );
}

function DayCard({ d, today, onAct }: { d: CalendarDay; today: string; onAct: (a: Act) => void }) {
  const isToday = d.date === today;
  const n = d.first.length + d.repeat.length;
  const near = dayNear(d.date, today);
  const date = dayWords(d.date);
  return (
    <li className={`tk-cal-day${isToday ? ' today' : ''}${d.workday ? '' : ' rest'}${n === 0 ? ' empty' : ''}`}>
      <h2 className="tk-cal-title">
        <span>
          {near !== date && <b className="tk-cal-near">{near === 'сегодня' ? 'Сегодня' : 'Завтра'}, </b>}
          {date}, {weekdayWords(d.date)}
        </span>
        {!d.workday && <Mark>выходной</Mark>}
        {n > 0 && <span className="tk-group-count">выездов: {n}</span>}
      </h2>
      {n === 0 ? (
        <p className="tk-cal-none">Выездов нет</p>
      ) : (
        <>
          <h3 className="tk-sub-title">
            Первые выезды <span className="tk-group-count">— {d.first.length === 0 ? 'нет' : d.first.length}</span>
          </h3>
          {d.first.length > 0 && (
            <ul className="tk-cal-list">
              {d.first.map((t) => (
                <VisitRow key={t.task_id} t={t} onAct={onAct} />
              ))}
            </ul>
          )}
          <h3 className="tk-sub-title tk-sub-repeat">
            Повторные выезды <span className="tk-group-count">— {d.repeat.length === 0 ? 'нет' : d.repeat.length}</span>
          </h3>
          {d.repeat.length > 0 && (
            <ul className="tk-cal-list">
              {d.repeat.map((t) => (
                <VisitRow key={t.task_id} t={t} onAct={onAct} />
              ))}
            </ul>
          )}
        </>
      )}
    </li>
  );
}

export default function Calendar({ onChanged }: TaskTabProps) {
  const [data, setData] = useState<CalendarResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [act, setAct] = useState<Act | null>(null);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const my = ++seq.current;
    try {
      const res = await tasksApi.calendar(ASKED);
      if (seq.current !== my) return;
      setData(res);
      setError(null);
    } catch (e) {
      if (seq.current === my) setError(errorText(e));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!msg) return;
    const t = window.setTimeout(() => setMsg(null), 8000);
    return () => window.clearTimeout(t);
  }, [msg]);

  if (!data) {
    if (error) {
      return (
        <Notice kind="error" action={<BigButton onClick={() => void load()}>Повторить</BigButton>}>
          {error}
        </Notice>
      );
    }
    return <LoadingLine>Загружаем календарь…</LoadingLine>;
  }

  const today = data.today;
  const workdays: Workdays = Object.fromEntries(data.days.map((d) => [d.date, d.workday]));
  const days = data.days.slice(0, SHOWN);
  const total = days.reduce((n, d) => n + d.first.length + d.repeat.length, 0);

  return (
    <div className="tk-tab">
      <Hint
        id="calendar"
        lines={[
          'Здесь ваши выезды на две недели вперёд. Первые и повторные выезды показаны отдельно.',
          'Планы изменились — нажмите «Перенести» и выберите новый день.',
          'Отметить «Я на месте» и итог выезда можно на вкладке «Заявки».',
        ]}
      />

      <div className="tk-cal-top">
        <p className="tk-summary">
          Новых заявок без даты: <b>{data.new_without_date}</b>.{' '}
          {data.new_without_date > 0 ? 'Возьмите их в работу и укажите дату выезда.' : 'Все ваши заявки уже с датой выезда.'}
        </p>
        <Link to="/tasks/my" className="tk-btn tk-btn-secondary">
          Перейти к заявкам
        </Link>
      </div>

      {error && (
        <Notice kind="error" action={<BigButton onClick={() => void load()}>Повторить</BigButton>}>
          Календарь не обновился: {error} Показаны прежние данные.
        </Notice>
      )}

      {total === 0 && <p className="tk-line">На ближайшие две недели выездов не назначено.</p>}

      <ol className="tk-cal">
        {days.map((d) => (
          <DayCard key={d.date} d={d} today={today} onAct={setAct} />
        ))}
      </ol>

      {msg && (
        <Notice kind="ok" floating onClose={() => setMsg(null)}>
          {msg}
        </Notice>
      )}

      {act?.kind === 'card' && <TaskCardDialog taskId={act.task.task_id} title={act.task.address} onClose={() => setAct(null)} />}
      {act?.kind === 'move' && (
        <RescheduleDialog
          task={act.task}
          today={today}
          workdays={workdays}
          onCancel={() => setAct(null)}
          onDone={(text) => {
            setAct(null);
            setMsg(text);
            void load();
            onChanged();
          }}
        />
      )}
    </div>
  );
}
