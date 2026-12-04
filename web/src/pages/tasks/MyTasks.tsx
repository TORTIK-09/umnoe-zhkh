// Спека 4, часть 1: вкладка инспектора «Заявки». Сверху — выезды на сегодня (первые и повторные
// отдельно), ниже — новые заявки, в конце — выезды, назначенные на другие дни.
// У каждой заявки одно главное действие: взять в работу → решена / не решена.
// Если в день выезда итог не отмечен, заявка становится «Неизвестно» и встаёт в самый верх.
import { useCallback, useEffect, useRef, useState } from 'react';
import { errorText, tasksApi } from './api';
import type { MyTasksResponse, Task } from './api';
import { BigButton, DaysLeft, EmptyState, Hint, LoadingLine, Mark, Notice, SeverityBadge, countDays, countTasks, dayFull, dayNear, weekdayWords } from './kit';
import type { TaskTabProps } from './kit';
import { NormLine, TaskCardDialog, TaskMarks } from './TaskCard';
import { CantDialog, NoVisitDialog, NotSolvedDialog, RescheduleDialog, SolvedDialog, TakeDialog, useWorkdays } from './VisitDialogs';

const MINE = '__mine';
/** сколько новых заявок показываем сразу; остальные — по кнопке */
const NEW_FIRST = 8;

type Msg = { kind: 'ok' | 'error'; text: string };
type ActKind = 'take' | 'no_visit' | 'solved' | 'not_solved' | 'reschedule' | 'cant' | 'card';
type Act = { kind: ActKind; task: Task };

/** Когда выезд — пометкой со словом и цветом. */
function VisitMark({ t, today }: { t: Task; today: string }) {
  if (t.unknown) return <Mark tone="alert">Неизвестно: выезд был назначен {countDays(t.visit_overdue_days)} назад, итог не отмечен</Mark>;
  if (t.status !== 'in_work') return null;
  if (!t.visit_planned) return <Mark tone="warn">Дата выезда не указана</Mark>;
  return (
    <Mark tone={t.visit_planned === today ? 'warn' : 'info'}>
      {t.repeat_visit ? 'Повторный выезд' : 'Выезд'}: {dayNear(t.visit_planned, today)}
      {t.visit_planned === today ? '' : `, ${weekdayWords(t.visit_planned)}`}
    </Mark>
  );
}

function TaskRow({ t, today, onAct }: { t: Task; today: string; onAct: (a: Act) => void }) {
  const act = (kind: ActKind) => () => onAct({ kind, task: t });
  return (
    <li className={`tk-task tk-vcard tk-sevline-${t.severity}${t.status !== 'assigned' ? ' tk-vcard-work' : ''}`}>
      <div className="tk-task-main">
        <div className="tk-task-address">{t.address}</div>
        <div className="tk-task-sub">
          {t.group_name}
          {t.district ? ` · Район: ${t.district}` : ''}
          {t.municipality ? ` · Округ: ${t.municipality}` : ''}
        </div>
        <div className="tk-badges">
          <VisitMark t={t} today={today} />
          <SeverityBadge level={t.severity} name={t.severity_name} />
          <DaysLeft days={t.days_left} />
          {t.next_step === 'take' && t.bucket === 'today' && <Mark tone="warn">Рекомендуем взять сегодня</Mark>}
          {t.next_step === 'take' && t.bucket === 'tomorrow' && <Mark>Можно завтра</Mark>}
          <TaskMarks t={t} />
        </div>
        {t.unknown && t.unknown_text && <p className="tk-why">{t.unknown_text}</p>}
        {t.repeat_visit && t.last_note && (
          <p className="tk-lastnote">
            <b>В прошлый раз:</b> {t.last_note}
          </p>
        )}
        {t.why && (
          <p className="tk-why">
            <b>Почему здесь:</b> {t.why}
          </p>
        )}
        {t.cant_comment && (
          <p className="tk-line">
            <b>Вы сообщили «не успеваю»:</b> {t.cant_comment}
          </p>
        )}
        {/* подробности на телефоне убраны под кнопку «Подробнее» — там полный текст */}
        <div className="tk-wide-only">
          <NormLine t={t} />
          {t.excerpt && <p className="tk-excerpt">«{t.excerpt}»</p>}
          {t.uk_name && <p className="tk-line">Управляющая компания: {t.uk_name}</p>}
        </div>
      </div>
      <div className="tk-task-actions">
        {t.next_step === 'take' && (
          <BigButton variant="primary" className="tk-btn-main" onClick={act('take')}>
            Взять в работу
          </BigButton>
        )}
        {t.next_step === 'resolve' && (
          <div className="tk-resolve">
            <BigButton variant="primary" className="tk-btn-main" onClick={act('solved')}>
              Проблема решена
            </BigButton>
            <BigButton className="tk-btn-main tk-btn-strong" onClick={act('not_solved')}>
              Не решена
            </BigButton>
          </div>
        )}
        <div className="tk-task-more">
          {t.unknown && (
            <BigButton variant="quiet" onClick={act('no_visit')}>
              Выезда не было
            </BigButton>
          )}
          {t.can_reschedule && (
            <BigButton variant="quiet" onClick={act('reschedule')}>
              Перенести
            </BigButton>
          )}
          <BigButton variant="quiet" onClick={act('cant')}>
            Не успеваю
          </BigButton>
          <BigButton variant="quiet" onClick={act('card')}>
            Подробнее
          </BigButton>
        </div>
        {t.status === 'in_work' && !t.can_reschedule && <p className="tk-field-note tk-nomove">Дату можно менять не позже чем за 2 дня до выезда.</p>}
      </div>
    </li>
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
  const workdays = useWorkdays();

  const filters = [mun, dis, sev ? 'sev' : '', due].filter(Boolean).length;
  const filtered = filters > 0;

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
  const cancel = () => setAct(null);

  const reset = () => {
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
  const s = data.sections;
  const visitsShown = s.visits_first.length + s.visits_repeat.length;
  const hasTerritories = data.my_territories.length > 0;
  const hasDistricts = data.districts.length > 0;
  const hasMyDistricts = hasDistricts && data.my_districts.length > 0;
  const newItems = showAllNew ? s.new : s.new.slice(0, NEW_FIRST);
  // якорь не трогает адрес страницы (в нём маршрут), а просто подводит к списку
  const jump = (id: string) => (e: { preventDefault: () => void }) => {
    e.preventDefault();
    if (id === 'tk-my-later') setShowScheduled(true);
    window.setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 30);
  };
  const row = (t: Task) => <TaskRow key={t.task_id} t={t} today={today} onAct={setAct} />;

  return (
    <div className="tk-tab">
      {/* четыре числа — сразу видно, сколько чего; нажатие ведёт к нужному списку */}
      <div className="tk-stats">
        <a className="tk-stat tk-stat-main" href="#tk-my-today" onClick={jump('tk-my-today')}>
          <b>{me.visits_today}</b>
          <span>выездов сегодня</span>
        </a>
        <a className="tk-stat" href="#tk-my-new" onClick={jump('tk-my-new')}>
          <b>{me.new}</b>
          <span>новых заявок</span>
        </a>
        <a className="tk-stat" href="#tk-my-later" onClick={jump('tk-my-later')}>
          <b>{me.scheduled}</b>
          <span>на другие дни</span>
        </a>
        <div className="tk-stat tk-stat-quiet">
          <b>{me.done_week}</b>
          <span>решено за неделю</span>
        </div>
      </div>

      <Hint
        id="my-v2"
        title="Как работать с заявками"
        startClosed
        lines={[
          'Сверху — выезды на сегодня. После осмотра нажмите «Проблема решена» или «Не решена» — в тот же день, иначе заявка станет «Неизвестно».',
          'На один день — не больше трёх выездов. Дату выезда можно перенести не позже чем за 2 дня.',
          'Если проблема не решена, напишите, что сделано, и назначьте дату повторного выезда. Заявка остаётся у вас, пока проблема не решена.',
          'Новую заявку берите кнопкой «Взять в работу» и сразу укажите, когда поедете. Дату можно перенести.',
          'Если не успеваете — нажмите «Не успеваю» и напишите почему: администратор решит, что делать.',
        ]}
      />

      <div className={`tk-filterbox tk-filterbox-fold${filtersOpen ? ' open' : ''}`}>
        <BigButton className="tk-filters-toggle" aria-expanded={filtersOpen} onClick={() => setFiltersOpen(!filtersOpen)}>
          {filtersOpen ? 'Свернуть отбор' : filtered ? `Отбор: включён (показано ${data.shown} из ${data.total})` : 'Отбор'}
        </BigButton>
        <div className="tk-filters" role="group" aria-label="Отбор заявок">
          <label className="tk-select">
            <span>Округ</span>
            <select value={mun} onChange={(e) => setMun(e.target.value)}>
              <option value="">все округа</option>
              {hasTerritories && <option value={MINE}>только мой округ</option>}
              {data.municipalities.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>
          {hasTerritories && (
            <BigButton className={mun === MINE ? 'on' : ''} aria-pressed={mun === MINE} onClick={() => setMun(mun === MINE ? '' : MINE)}>
              {mun === MINE ? 'Только мой округ: включено' : 'Только мой округ'}
            </BigButton>
          )}
          {hasDistricts && (
            <label className="tk-select">
              <span>Район</span>
              <select value={dis} onChange={(e) => setDis(e.target.value)}>
                <option value="">все районы</option>
                {hasMyDistricts && <option value={MINE}>только мой район</option>}
                {data.districts.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
            </label>
          )}
          {hasMyDistricts && (
            <BigButton className={dis === MINE ? 'on' : ''} aria-pressed={dis === MINE} onClick={() => setDis(dis === MINE ? '' : MINE)}>
              {dis === MINE ? 'Только мой район: включено' : 'Только мой район'}
            </BigButton>
          )}
          <label className="tk-select">
            <span>Серьёзность</span>
            <select value={sev} onChange={(e) => setSev(Number(e.target.value))}>
              <option value={0}>все</option>
              <option value={4}>4 и выше</option>
              <option value={3}>3 и выше</option>
            </select>
          </label>
          <label className="tk-select">
            <span>Срок</span>
            <select value={due} onChange={(e) => setDue(e.target.value === 'week' ? 'week' : '')}>
              <option value="">все</option>
              <option value="week">меньше недели</option>
            </select>
          </label>
          {filtered && (
            <>
              <span className="tk-filters-count">
                Показано {data.shown} из {data.total}
              </span>
              <BigButton onClick={reset}>Сбросить отбор</BigButton>
            </>
          )}
          {loading && <span className="tk-filters-count">Обновляем список…</span>}
        </div>
      </div>

      {error && (
        <Notice kind="error" action={<BigButton onClick={() => void load()}>Повторить</BigButton>}>
          Список не обновился: {error} Показаны прежние заявки.
        </Notice>
      )}

      {data.total === 0 ? (
        <EmptyState title="У вас нет заявок">
          Новые заявки появятся здесь сами, когда их передаст администратор или система. Делать сейчас ничего не нужно.
        </EmptyState>
      ) : data.shown === 0 ? (
        <EmptyState title="По такому отбору заявок нет" action={<BigButton onClick={reset}>Сбросить отбор</BigButton>}>
          У вас {countTasks(data.total)}, но ни одна не подходит под выбранный отбор.
        </EmptyState>
      ) : (
        <>
          {s.unknown.length > 0 && (
            <section className="tk-todaybox tk-unknownbox" aria-labelledby="tk-my-unknown">
              <h2 id="tk-my-unknown" className="tk-todaybox-title">
                Нет отметки о выезде <span className="tk-group-count">— {s.unknown.length}</span>
              </h2>
              <p className="tk-group-note">День выезда прошёл, а итог не отмечен. Отметьте, решена ли проблема, или укажите, что выезда не было.</p>
              <ul className="tk-list">{s.unknown.map(row)}</ul>
            </section>
          )}
          <section className="tk-todaybox" aria-labelledby="tk-my-today">
            <h2 id="tk-my-today" className="tk-todaybox-title">
              Выезды на сегодня <span className="tk-group-count">— {visitsShown === 0 ? 'нет' : visitsShown}</span>
            </h2>
            {visitsShown === 0 ? (
              <p className="tk-group-empty">
                {filtered
                  ? 'По такому отбору выездов на сегодня нет.'
                  : 'На сегодня выездов нет. Возьмите в работу новую заявку ниже и укажите дату выезда.'}
              </p>
            ) : (
              <>
                <h3 className="tk-sub-title">
                  Первый выезд <span className="tk-group-count">— {s.visits_first.length === 0 ? 'нет' : s.visits_first.length}</span>
                </h3>
                {s.visits_first.length > 0 && <ul className="tk-list">{s.visits_first.map(row)}</ul>}
                <h3 className="tk-sub-title tk-sub-repeat">
                  Повторный выезд — проверить, устранено ли{' '}
                  <span className="tk-group-count">— {s.visits_repeat.length === 0 ? 'нет' : s.visits_repeat.length}</span>
                </h3>
                {s.visits_repeat.length > 0 && <ul className="tk-list">{s.visits_repeat.map(row)}</ul>}
              </>
            )}
          </section>

          <section className="tk-group" aria-labelledby="tk-my-new">
            <h2 id="tk-my-new" className="tk-group-title">
              Новые заявки <span className="tk-group-count">— {s.new.length === 0 ? 'нет' : s.new.length}</span>
            </h2>
            {s.new.length === 0 ? (
              <p className="tk-group-empty">{filtered ? 'По такому отбору новых заявок нет.' : 'Новых заявок нет. Они появятся здесь сами.'}</p>
            ) : (
              <>
                <p className="tk-group-note">Сначала самые срочные. Возьмите заявку в работу и укажите дату выезда.</p>
                <ul className="tk-list">{newItems.map(row)}</ul>
                {s.new.length > NEW_FIRST && (
                  <BigButton className="tk-btn-block" onClick={() => setShowAllNew(!showAllNew)}>
                    {showAllNew ? 'Свернуть: оставить первые заявки' : `Показать ещё ${countTasks(s.new.length - NEW_FIRST)}`}
                  </BigButton>
                )}
              </>
            )}
          </section>

          <section className="tk-group" aria-labelledby="tk-my-later">
            <h2 id="tk-my-later" className="tk-group-title">
              Назначены на другие дни <span className="tk-group-count">— {s.scheduled.length === 0 ? 'нет' : s.scheduled.length}</span>
            </h2>
            {s.scheduled.length === 0 ? (
              <p className="tk-group-empty">Выездов на другие дни нет.</p>
            ) : !showScheduled ? (
              <BigButton className="tk-btn-block" aria-expanded={false} onClick={() => setShowScheduled(true)}>
                Показать {countTasks(s.scheduled.length)}
              </BigButton>
            ) : (
              <>
                {byDate(s.scheduled).map((g) => (
                  <div key={g.date || 'none'} className="tk-dategroup">
                    <h3 className="tk-sub-title">
                      {g.date ? capital(dayFull(g.date, today)) : 'Дата не указана'} <span className="tk-group-count">— {g.items.length}</span>
                    </h3>
                    <ul className="tk-list">{g.items.map(row)}</ul>
                  </div>
                ))}
                <BigButton className="tk-btn-block" aria-expanded onClick={() => setShowScheduled(false)}>
                  Свернуть список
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

      {act?.kind === 'card' && <TaskCardDialog taskId={act.task.task_id} title={act.task.address} onClose={cancel} />}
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
