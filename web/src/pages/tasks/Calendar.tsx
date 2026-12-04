// Спека 4: вкладка инспектора «Календарь». Основной вид — сетка по неделям, как в привычном календаре:
// наведение на день показывает выезды, нажатие открывает день ниже. Второй вид — список по дням.
// Выбор вида запоминается за инспектором.
// Дату выезда можно перенести прямо отсюда. Просроченные даты сервер кладёт в сегодняшний день.
import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { errorText, tasksApi } from './api';
import type { CalendarDay, CalendarResponse, Task } from './api';
import { BigButton, DaysLeft, LoadingLine, Mark, Notice, SeverityBadge, countDays, dayNear, dayWords, weekdayWords } from './kit';
import type { TaskTabProps } from './kit';
import { TaskCardDialog } from './TaskCard';
import { RescheduleDialog } from './VisitDialogs';
import type { Workdays } from './VisitDialogs';

/** сколько дней показываем списком */
const SHOWN = 14;
/** сколько дней спрашиваем: сетка на пять недель и выходные для окна переноса */
const ASKED = 42;
const WEEKDAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];
const MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];

function addDays(iso: string, n: number): string {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + n);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
/** 0 — понедельник … 6 — воскресенье */
function weekdayIndex(iso: string): number {
  return (new Date(`${iso}T12:00:00`).getDay() + 6) % 7;
}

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

/** Сетка на пять недель с понедельника текущей недели. Прошедшие дни недели — пустые клетки. */
function MonthGrid({ days, today, selected, onSelect }: { days: CalendarDay[]; today: string; selected: string; onSelect: (date: string) => void }) {
  const byDate = new Map(days.map((d) => [d.date, d]));
  const start = addDays(today, -weekdayIndex(today));
  const cells = Array.from({ length: 35 }, (_, i) => addDays(start, i));
  return (
    <div className="tk-grid" role="grid" aria-label="Календарь выездов на пять недель">
      {WEEKDAYS.map((w, i) => (
        <div key={w} className={`tk-grid-head${i > 4 ? ' rest' : ''}`} role="columnheader">
          {w}
        </div>
      ))}
      {cells.map((date, i) => {
        const d = byDate.get(date);
        const dayNo = Number(date.slice(8));
        const month = MONTHS[Number(date.slice(5, 7)) - 1];
        if (!d) {
          return (
            <div key={date} className="tk-grid-cell past" role="gridcell" aria-disabled="true">
              <span className="tk-grid-num">{dayNo}</span>
            </div>
          );
        }
        const all = [...d.first, ...d.repeat];
        const overdue = all.some((t) => t.visit_overdue_days > 0);
        const label = `${dayNo} ${month}, ${weekdayWords(date)}: ${all.length === 0 ? 'выездов нет' : `первых выездов ${d.first.length}, повторных ${d.repeat.length}`}`;
        return (
          <div key={date} className={`tk-grid-wrap${i % 7 > 3 ? ' right' : ''}${i >= 21 ? ' up' : ''}`} role="gridcell">
            <button
              type="button"
              className={`tk-grid-cell${date === today ? ' today' : ''}${d.workday ? '' : ' rest'}${date === selected ? ' selected' : ''}${all.length ? ' busy' : ''}`}
              aria-label={label}
              aria-pressed={date === selected}
              onClick={() => onSelect(date)}
            >
              <span className="tk-grid-num">
                {dayNo}
                {(dayNo === 1 || i === 0) && <small> {month}</small>}
                {date === today && <small className="tk-grid-today"> сегодня</small>}
              </span>
              {d.first.length > 0 && (
                <span className="tk-grid-chip first">
                  <b>{d.first.length}</b> <i>{d.first.length === 1 ? 'первый' : 'первых'}</i>
                </span>
              )}
              {d.repeat.length > 0 && (
                <span className="tk-grid-chip repeat">
                  <b>{d.repeat.length}</b> <i>{d.repeat.length === 1 ? 'повторный' : 'повторных'}</i>
                </span>
              )}
              {overdue && <span className="tk-grid-chip late">дата прошла</span>}
              {!d.workday && all.length === 0 && <span className="tk-grid-rest">выходной</span>}
            </button>
            {all.length > 0 && (
              <div className="tk-grid-pop" role="tooltip">
                <b>
                  {dayNo} {month}, {weekdayWords(date)}
                </b>
                <ul>
                  {all.slice(0, 5).map((t) => (
                    <li key={t.task_id} className={`tk-sevline-${t.severity}`}>
                      <span>{t.address}</span>
                      <small>
                        {t.repeat ? 'повторный выезд' : 'первый выезд'} · {t.group_name} · {t.severity_name}
                      </small>
                    </li>
                  ))}
                </ul>
                {all.length > 5 && <small>и ещё {all.length - 5}</small>}
                <small className="tk-grid-pop-hint">Нажмите на день, чтобы перенести дату или открыть заявку</small>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

export default function Calendar({ onChanged }: TaskTabProps) {
  const [data, setData] = useState<CalendarResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [act, setAct] = useState<Act | null>(null);
  const [view, setView] = useState<'grid' | 'list' | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const my = ++seq.current;
    try {
      const res = await tasksApi.calendar(ASKED);
      if (seq.current !== my) return;
      setData(res);
      setView((v) => v ?? res.view);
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
  const mode = view ?? data.view;
  const days = data.days.slice(0, SHOWN);
  const total = days.reduce((n, d) => n + d.first.length + d.repeat.length, 0);
  const selected = picked && data.days.some((d) => d.date === picked) ? picked : today;
  const selectedDay = data.days.find((d) => d.date === selected);

  // одна кнопка меняет вид; выбор сохраняется за инспектором
  const switchView = () => {
    const next = mode === 'grid' ? 'list' : 'grid';
    setView(next);
    tasksApi.setCalendarView(next).catch(() => {}); // не сохранилось — вид останется до перезагрузки
  };

  return (
    <div className="tk-tab">
      <div className="tk-cal-top">
        <p className="tk-summary">
          Новых заявок без даты: <b>{data.new_without_date}</b>.{' '}
          {data.new_without_date > 0 ? (
            <Link to="/tasks/my" className="tk-cal-link">
              Взять в работу и указать дату
            </Link>
          ) : (
            'Все ваши заявки уже с датой выезда.'
          )}
        </p>
        <BigButton onClick={switchView} aria-label={mode === 'grid' ? 'Показать выезды списком' : 'Показать выезды календарём'}>
          <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" style={{ marginRight: 8 }}>
            {mode === 'grid' ? <path d="M4 5h12M4 10h12M4 15h12" /> : <path d="M3.5 4.5h13v11h-13zM3.5 8.5h13M8 4.5v11M12.5 4.5v11" />}
          </svg>
          {mode === 'grid' ? 'Списком' : 'Календарём'}
        </BigButton>
      </div>

      {error && (
        <Notice kind="error" action={<BigButton onClick={() => void load()}>Повторить</BigButton>}>
          Календарь не обновился: {error} Показаны прежние данные.
        </Notice>
      )}

      {mode === 'grid' ? (
        <>
          <MonthGrid
            days={data.days}
            today={today}
            selected={selected}
            onSelect={(d) => {
              setPicked(d);
              // выбранный день открывается под сеткой — подводим к нему, если он ниже края экрана
              window.setTimeout(() => document.getElementById('tk-cal-picked')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 40);
            }}
          />
          <p className="tk-grid-legend">
            <span className="tk-grid-chip first">первые выезды</span>
            <span className="tk-grid-chip repeat">повторные выезды</span>
            <span className="tk-wide-only">Наведите на день — увидите выезды. Нажмите — день откроется ниже.</span>
          </p>
          {selectedDay && (
            <ol className="tk-cal tk-cal-picked" id="tk-cal-picked">
              <DayCard d={selectedDay} today={today} onAct={setAct} />
            </ol>
          )}
        </>
      ) : (
        <>
          {total === 0 && <p className="tk-line">На ближайшие две недели выездов не назначено.</p>}
          <ol className="tk-cal">
            {days.map((d) => (
              <DayCard key={d.date} d={d} today={today} onAct={setAct} />
            ))}
          </ol>
        </>
      )}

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
