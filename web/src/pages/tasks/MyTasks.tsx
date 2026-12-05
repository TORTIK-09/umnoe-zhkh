// Спека 4, часть 1: вкладка инспектора «Заявки». Сверху — выезды на сегодня (первые и повторные
// отдельно), ниже — новые заявки, в конце — выезды, назначенные на другие дни.
// У каждой заявки одно главное действие: взять в работу → я на месте → решена / не решена.
import { useCallback, useEffect, useRef, useState } from 'react';
import { CalendarDays, ChevronRight, CircleAlert, ClipboardList, MapPin, Search } from 'lucide-react';
import owl from '../../assets/mudry-nadzor-mark.png';
import { fmtNum } from '../../lib';
import { errorText, tasksApi } from './api';
import type { MyTasksResponse, Task } from './api';
import { BigButton, EmptyState, LoadingLine, Notice, SeverityBadge, countDays, countTasks, dayFull, dayNear, dayWords, weekdayWords } from './kit';
import type { TaskTabProps } from './kit';
import { TaskCardDialog, taskTitle } from './TaskCard';
import { CantDialog, NoVisitDialog, NotSolvedDialog, RescheduleDialog, SolvedDialog, TakeDialog, useWorkdays } from './VisitDialogs';

const MINE = '__mine';
/** сколько новых заявок показываем сразу; остальные — по кнопке */
const NEW_FIRST = 8;

type Msg = { kind: 'ok' | 'error'; text: string };
type ActKind = 'take' | 'no_visit' | 'solved' | 'not_solved' | 'reschedule' | 'cant' | 'card';
type Act = { kind: ActKind; task: Task };

function visitLabel(task: Task, today: string) {
  if (task.unknown) return 'Итог выезда не отмечен';
  if (task.status !== 'in_work') return null;
  if (task.visit_overdue_days > 0) return `Дата выезда прошла ${countDays(task.visit_overdue_days)} назад`;
  if (!task.visit_planned) return 'Дата выезда не указана';
  const type = task.repeat_visit ? 'Повторный выезд' : 'Выезд';
  const when = dayNear(task.visit_planned, today);
  return `${type}: ${when}${task.visit_planned === today ? '' : `, ${weekdayWords(task.visit_planned)}`}`;
}

function rowKey(task: Task) {
  return JSON.stringify([taskTitle(task), task.address, task.severity, task.due_at]);
}

function TaskList({ items, today, onOpen }: { items: Task[]; today: string; onOpen: (task: Task) => void }) {
  const duplicates = new Map<string, number>();
  for (const task of items) {
    const key = rowKey(task);
    duplicates.set(key, (duplicates.get(key) ?? 0) + 1);
  }
  return (
    <div className="request-journal-list">
      <div className="request-list-columns" aria-hidden="true">
        <span>Заявка и адрес</span>
        <span>Срок ответа</span>
        <span>Состояние</span>
      </div>
      <ul role="list">
        {items.map((task) => {
          const overdue = task.days_left !== null && task.days_left < 0;
          const visit = visitLabel(task, today);
          return (
            <li key={task.task_id}>
              <button type="button" className="request-journal-row" onClick={() => onOpen(task)} aria-haspopup="dialog">
                <span className="request-row-subject">
                  <span className="request-row-title">
                    {taskTitle(task)}{(duplicates.get(rowKey(task)) ?? 0) > 1 && <small>№ {task.task_id}</small>}
                  </span>
                  <span className="request-row-location">
                    <span className="request-row-address">
                      <MapPin size={16} aria-hidden="true" />
                      {task.address || task.municipality || 'Адрес не указан'}
                    </span>
                    <SeverityBadge level={task.severity} name={task.severity_name} />
                  </span>
                  {(task.district || task.municipality) && (
                    <small className="request-row-area">{[task.district, task.municipality].filter(Boolean).join(' · ')}</small>
                  )}
                </span>
                <span className="request-row-deadline">
                  {task.due_at ? <time dateTime={task.due_at}>До {dayWords(task.due_at)}</time> : 'Срок не назначен'}
                  {overdue && <small>Просрочено</small>}
                </span>
                <span className="request-row-state">
                  <span className="request-row-status" data-in-work={task.status === 'in_work'}>{task.unknown ? 'Неизвестно' : task.status_name}</span>
                  {visit && <small className="request-visit-label" data-overdue={task.visit_overdue_days > 0}>{visit}</small>}
                  {task.next_step === 'take' && task.bucket === 'today' && <small className="request-visit-label">Лучше взять сегодня</small>}
                  {task.next_step === 'take' && task.bucket === 'tomorrow' && <small className="request-visit-label">Можно взять завтра</small>}
                </span>
                <ChevronRight className="request-row-arrow" size={20} aria-hidden="true" />
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function TaskActions({ task, onAct }: { task: Task; onAct: (a: Act) => void }) {
  const act = (kind: ActKind) => () => onAct({ kind, task });
  if (!task.next_step) return null;
  return (
    <>
      {task.next_step === 'take' && <BigButton variant="primary" onClick={act('take')}>Взять в работу</BigButton>}
      {task.next_step === 'resolve' && (
        <>
          <BigButton variant="primary" onClick={act('solved')}>Проблема решена</BigButton>
          <BigButton onClick={act('not_solved')}>Не решена</BigButton>
          {task.unknown && <BigButton variant="quiet" onClick={act('no_visit')}>Выезда не было</BigButton>}
        </>
      )}
      {task.can_reschedule && (
        <BigButton variant="quiet" onClick={act('reschedule')}>Перенести дату</BigButton>
      )}
      {task.status === 'in_work' && task.visit_planned && !task.can_reschedule && (
        <p className="tk-field-note">Дату можно изменить не позже чем за 2 дня до выезда</p>
      )}
      <BigButton variant="quiet" onClick={act('cant')}>Не успеваю</BigButton>
    </>
  );
}

/** Заявки одного списка, разложенные по дате выезда (порядок — как прислал сервер). */
function byDate(items: Task[]): { date: string; items: Task[] }[] {
  const out: { date: string; items: Task[] }[] = [];
  for (const t of items) {
    const date = t.visit_planned ?? '';
    const last = out[out.length - 1];
    if (last && last.date === date) last.items.push(t);
    else out.push({ date, items: [t] });
  }
  return out;
}

export default function MyTasks({ onChanged }: TaskTabProps) {
  const [search, setSearch] = useState('');
  const [mun, setMun] = useState('');
  const [dis, setDis] = useState('');
  const [sev, setSev] = useState(0);
  const [due, setDue] = useState<'' | 'week'>('');
  const [data, setData] = useState<MyTasksResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<Msg | null>(null);
  const [act, setAct] = useState<Act | null>(null);
  const [showAllNew, setShowAllNew] = useState(false);
  const [showScheduled, setShowScheduled] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const mine = useRef<{ territories: string[]; districts: string[] }>({ territories: [], districts: [] });
  const seq = useRef(0);
  const needsDate = act?.kind === 'take' || act?.kind === 'reschedule' || act?.kind === 'not_solved' || act?.kind === 'no_visit';
  const workdays = useWorkdays(needsDate);

  const query = search.trim().toLocaleLowerCase('ru');
  const filtered = Boolean(query || mun || dis || sev || due);

  const load = useCallback(async () => {
    const my = ++seq.current;
    setLoading(true);
    try {
      const res = await tasksApi.my({
        municipality: mun === MINE ? mine.current.territories.join(';') : mun,
        district: dis === MINE ? mine.current.districts.join(';') : dis,
        severity: sev,
        due,
      });
      if (seq.current !== my) return;
      mine.current = { territories: res.my_territories ?? [], districts: res.my_districts ?? [] };
      setData(res);
      setError(null);
    } catch (e) {
      if (seq.current === my) setError(errorText(e));
    } finally {
      if (seq.current === my) setLoading(false);
    }
  }, [mun, dis, sev, due]);

  useEffect(() => {
    void load();
  }, [load]);

  // сообщение об успехе само уходит через 8 секунд; ошибка висит, пока её не закроют
  useEffect(() => {
    if (msg?.kind !== 'ok') return;
    const t = window.setTimeout(() => setMsg(null), 8000);
    return () => window.clearTimeout(t);
  }, [msg]);

  const after = (text: string) => {
    setAct(null);
    setMsg({ kind: 'ok', text });
    void load();
    onChanged();
  };
  const cancel = () => setAct((current) => current && { kind: 'card', task: current.task });

  const reset = () => {
    setSearch('');
    setMun('');
    setDis('');
    setSev(0);
    setDue('');
  };

  if (!data) {
    if (error) {
      return (
        <Notice kind="error" action={<BigButton onClick={() => void load()}>Повторить</BigButton>}>
          {error}
        </Notice>
      );
    }
    return <LoadingLine>Загружаем заявки…</LoadingLine>;
  }

  const me = data.me;
  const today = data.today;
  const matches = (task: Task) => !query ||
    [taskTitle(task), task.address, task.district, task.municipality].some((value) => value?.toLocaleLowerCase('ru').includes(query));
  const unknown = data.sections.unknown.filter(matches);
  const firstVisits = data.sections.visits_first.filter(matches);
  const repeatVisits = data.sections.visits_repeat.filter(matches);
  const newTasks = data.sections.new.filter(matches);
  const scheduled = data.sections.scheduled.filter(matches);
  const visitsShown = firstVisits.length + repeatVisits.length;
  const shown = unknown.length + visitsShown + newTasks.length + scheduled.length;
  const hasTerritories = data.my_territories.length > 0;
  const hasDistricts = data.districts.length > 0;
  const hasMyDistricts = hasDistricts && data.my_districts.length > 0;
  const newItems = showAllNew ? newTasks : newTasks.slice(0, NEW_FIRST);
  const open = (task: Task) => setAct({ kind: 'card', task });

  return (
    <div className="tk-tab request-journal">
      <section className="request-overview" aria-labelledby="tk-my-overview">
        <h2 id="tk-my-overview">Сводка по моим заявкам</h2>
        <img src={owl} width={96} height={96} alt="" />
        <dl>
          <div className="request-overview-today">
            <dt><CalendarDays size={16} aria-hidden="true" />Выезды сегодня</dt>
            <dd>{fmtNum(me.visits_today)}</dd>
          </div>
          <div>
            <dt>Новые заявки</dt>
            <dd>{fmtNum(me.new)}</dd>
          </div>
          <div>
            <dt>Выезды в другие дни</dt>
            <dd>{fmtNum(me.scheduled)}</dd>
          </div>
          <div className="request-overview-done">
            <dt>Решено за неделю</dt>
            <dd>{fmtNum(me.done_week)}</dd>
          </div>
        </dl>
        {me.unknown > 0 && (
          <p className="request-overview-alert">
            <CircleAlert size={16} aria-hidden="true" />Нет отметки о выезде: <strong>{fmtNum(me.unknown)}</strong>
          </p>
        )}
      </section>
      <div className={`tk-filterbox${filtersOpen ? ' open' : ''}`}>
        <BigButton className="tk-filters-toggle" aria-expanded={filtersOpen} onClick={() => setFiltersOpen(!filtersOpen)}>
          {filtersOpen ? 'Свернуть фильтры' : filtered ? `Фильтры · ${shown} из ${data.total}` : 'Фильтры'}
        </BigButton>
        <div className="tk-filters request-filters" role="group" aria-label="Фильтры заявок">
          <label className="tk-select request-search">
            <span>Поиск</span>
            <span className="request-search-field">
              <Search size={18} aria-hidden="true" />
              <input type="search" placeholder="Адрес или название" value={search} onChange={(e) => setSearch(e.target.value)} />
            </span>
          </label>
          <label className="tk-select">
            <span>Округ</span>
            <select value={mun} onChange={(e) => setMun(e.target.value)}>
              <option value="">Все округа</option>
              {hasTerritories && <option value={MINE}>Мои округа</option>}
              {data.municipalities.map((m) => <option key={m} value={m}>{m}</option>)}
            </select>
          </label>
          {hasDistricts && (
            <label className="tk-select">
              <span>Район</span>
              <select value={dis} onChange={(e) => setDis(e.target.value)}>
                <option value="">Все районы</option>
                {hasMyDistricts && <option value={MINE}>Мои районы</option>}
                {data.districts.map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
            </label>
          )}
          <label className="tk-select">
            <span>Серьёзность</span>
            <select value={sev} onChange={(e) => setSev(Number(e.target.value))}>
              <option value={0}>Любая</option>
              <option value={5}>5 · авария</option>
              <option value={4}>4 и выше</option>
              <option value={3}>3 и выше</option>
            </select>
          </label>
          <label className="tk-select">
            <span>Срок ответа</span>
            <select value={due} onChange={(e) => setDue(e.target.value === 'week' ? 'week' : '')}>
              <option value="">Любой срок</option>
              <option value="week">До 7 дней</option>
            </select>
          </label>
          {filtered && <BigButton variant="quiet" onClick={reset}>Сбросить</BigButton>}
        </div>
      </div>

      <div className="request-list-summary">
        <span role="status"><ClipboardList size={16} aria-hidden="true" />{loading ? 'Обновляем список…' : filtered ? `Показано ${shown} из ${data.total}` : countTasks(data.total)}</span>
      </div>

      {error && (
        <Notice kind="error" action={<BigButton onClick={() => void load()}>Повторить</BigButton>}>
          Список не обновился: {error} Показаны прежние заявки.
        </Notice>
      )}

      {data.total === 0 ? (
        <EmptyState title="У вас нет заявок">Новые заявки появятся здесь после назначения.</EmptyState>
      ) : shown === 0 ? (
        <EmptyState title="По этим фильтрам заявок нет" action={<BigButton onClick={reset}>Сбросить фильтры</BigButton>} />
      ) : (
        <>
          {unknown.length > 0 && (
            <section className="request-section" aria-labelledby="tk-my-unknown">
              <h2 id="tk-my-unknown">Нет отметки о выезде <span>{unknown.length}</span></h2>
              <TaskList items={unknown} today={today} onOpen={open} />
            </section>
          )}
          <section className="request-section" aria-labelledby="tk-my-today">
            <h2 id="tk-my-today">Выезды на сегодня <span>{visitsShown}</span></h2>
            {visitsShown === 0 && <p className="tk-group-empty">На сегодня выездов нет.</p>}
            {firstVisits.length > 0 && (
              <>
                <h3>Первые выезды <span>{firstVisits.length}</span></h3>
                <TaskList items={firstVisits} today={today} onOpen={open} />
              </>
            )}
            {repeatVisits.length > 0 && (
              <>
                <h3>Повторные выезды <span>{repeatVisits.length}</span></h3>
                <TaskList items={repeatVisits} today={today} onOpen={open} />
              </>
            )}
          </section>

          <section className="request-section" aria-labelledby="tk-my-new">
            <h2 id="tk-my-new">Новые заявки <span>{newTasks.length}</span></h2>
            {newTasks.length === 0 ? (
              <p className="tk-group-empty">Новых заявок нет.</p>
            ) : (
              <>
                <TaskList items={newItems} today={today} onOpen={open} />
                {newTasks.length > NEW_FIRST && (
                  <BigButton variant="quiet" aria-expanded={showAllNew} onClick={() => setShowAllNew(!showAllNew)}>
                    {showAllNew ? 'Свернуть список' : `Показать ещё ${countTasks(newTasks.length - NEW_FIRST)}`}
                  </BigButton>
                )}
              </>
            )}
          </section>

          <section className="request-section" aria-labelledby="tk-my-later">
            <h2 id="tk-my-later">Выезды на другие дни <span>{scheduled.length}</span></h2>
            {scheduled.length === 0 ? (
              <p className="tk-group-empty">Выездов на другие дни нет.</p>
            ) : (
              <>
                {showScheduled && byDate(scheduled).map((g) => (
                  <div key={g.date || 'none'}>
                    <h3>{g.date ? capital(dayFull(g.date, today)) : 'Дата не указана'} <span>{g.items.length}</span></h3>
                    <TaskList items={g.items} today={today} onOpen={open} />
                  </div>
                ))}
                <BigButton variant="quiet" aria-expanded={showScheduled} onClick={() => setShowScheduled(!showScheduled)}>
                  {showScheduled ? 'Свернуть список' : `Показать ${countTasks(scheduled.length)}`}
                </BigButton>
              </>
            )}
          </section>
        </>
      )}

      {msg && (
        <Notice kind={msg.kind} floating onClose={() => setMsg(null)}>
          {msg.text}
        </Notice>
      )}

      {act?.kind === 'card' && (
        <TaskCardDialog taskId={act.task.task_id} title={taskTitle(act.task)} onClose={() => setAct(null)}
          actions={(task) => task.next_step ? <TaskActions task={task} onAct={setAct} /> : null} />
      )}
      {act?.kind === 'take' && <TakeDialog task={act.task} today={today} workdays={workdays} onCancel={cancel} onDone={after} />}
      {act?.kind === 'reschedule' && <RescheduleDialog task={act.task} today={today} workdays={workdays} onCancel={cancel} onDone={after} />}
      {act?.kind === 'no_visit' && <NoVisitDialog task={act.task} today={today} workdays={workdays} onCancel={cancel} onDone={after} />}
      {act?.kind === 'solved' && <SolvedDialog task={act.task} onCancel={cancel} onDone={after} />}
      {act?.kind === 'not_solved' && <NotSolvedDialog task={act.task} today={today} workdays={workdays} onCancel={cancel} onDone={after} />}
      {act?.kind === 'cant' && <CantDialog task={act.task} onCancel={cancel} onDone={after} />}
    </div>
  );
}

function capital(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}
