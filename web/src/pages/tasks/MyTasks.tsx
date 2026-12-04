// Спека 4, часть 1: вкладка инспектора «Заявки» — план на сегодня, завтра и позже.
import { useCallback, useEffect, useRef, useState } from 'react';
import { errorText, tasksApi } from './api';
import type { Bucket, DoneResult, EffortMark, MyTasksResponse, Task } from './api';
import {
  BigButton,
  ConfirmDialog,
  DaysLeft,
  EmptyState,
  Hint,
  LoadingLine,
  Mark,
  Notice,
  PointsBadge,
  SeverityBadge,
  countDays,
  countTasks,
  dayWords,
  weekdayWords,
} from './kit';
import type { TaskTabProps } from './kit';
import { NormLine, TaskCardDialog, TaskMarks } from './TaskCard';

const MINE = '__mine';
const GROUPS: { key: Bucket; title: string }[] = [
  { key: 'today', title: 'Сегодня' },
  { key: 'tomorrow', title: 'Завтра' },
  { key: 'later', title: 'Позже' },
];

type Msg = { kind: 'ok' | 'error'; text: string };
type Act = { kind: 'done' | 'cant' | 'visited' | 'card'; task: Task };

function TaskRow({ t, busy, onStart, onAct }: { t: Task; busy: boolean; onStart: (t: Task) => void; onAct: (a: Act) => void }) {
  return (
    <li className="tk-task">
      <div className="tk-task-main">
        <div className="tk-task-address">{t.address}</div>
        <div className="tk-task-sub">
          {t.municipality ? `Округ: ${t.municipality}` : 'Округ не указан'} · Тема: {t.group_name}
        </div>
        <div className="tk-badges">
          <SeverityBadge level={t.severity} name={t.severity_name} />
          <PointsBadge points={t.points} kind={t.class} />
          <DaysLeft days={t.days_left} />
          <TaskMarks t={t} />
          {t.visited_at ? (
            <Mark>Выезд состоялся</Mark>
          ) : t.visit_due ? (
            <Mark tone={t.visit_late ? 'alert' : 'info'}>
              Выезд желателен до {dayWords(t.visit_due)} ({weekdayWords(t.visit_due)}){t.visit_late ? ' — этот день прошёл' : ''}
            </Mark>
          ) : null}
        </div>
        {t.why && (
          <p className="tk-why">
            <b>Почему здесь:</b> {t.why}
          </p>
        )}
        <NormLine t={t} />
        {t.excerpt && <p className="tk-excerpt">«{t.excerpt}»</p>}
        {t.uk_name && <p className="tk-line">Управляющая компания: {t.uk_name}</p>}
      </div>
      <div className="tk-task-actions">
        {t.status === 'assigned' ? (
          <BigButton variant="primary" disabled={busy} onClick={() => onStart(t)}>
            {busy ? 'Берём в работу…' : 'Взять в работу'}
          </BigButton>
        ) : (
          <BigButton variant="primary" onClick={() => onAct({ kind: 'done', task: t })}>
            Закрыть заявку
          </BigButton>
        )}
        {t.visit_due && !t.visited_at && (
          <BigButton variant="quiet" onClick={() => onAct({ kind: 'visited', task: t })}>
            Отметить выезд
          </BigButton>
        )}
        <BigButton variant="quiet" onClick={() => onAct({ kind: 'cant', task: t })}>
          Не успеваю
        </BigButton>
        <BigButton variant="quiet" onClick={() => onAct({ kind: 'card', task: t })}>
          Подробнее
        </BigButton>
      </div>
    </li>
  );
}

/** Окно «Закрыть заявку»: итог, что сделано, и была ли работа тяжелее оценки. */
function CloseDialog({ task, onDone, onCancel }: { task: Task; onDone: () => void; onCancel: () => void }) {
  const [result, setResult] = useState<DoneResult | null>(null);
  const [effort, setEffort] = useState<EffortMark | ''>('');
  const results: { value: DoneResult; title: string; text: string }[] = [
    { value: 'solved', title: 'Проблема решена', text: 'Нарушение устранено, заявителю можно ответить «решено».' },
    { value: 'not_solved', title: 'Не решена, назначены меры', text: 'Проблема осталась. Ниже обязательно напишите, какие меры назначены.' },
  ];
  const efforts: { value: EffortMark | ''; label: string }[] = [
    { value: '', label: 'не отвечать' },
    { value: 'easier', label: 'легче' },
    { value: 'as_rated', label: 'как оценено' },
    { value: 'harder', label: 'тяжелее' },
  ];
  return (
    <ConfirmDialog
      title="Закрыть заявку"
      confirmLabel="Закрыть заявку"
      canConfirm={result !== null}
      textLabel="Что сделано / какие меры назначены"
      textRequired={result === 'not_solved'}
      textMinLength={5}
      onCancel={onCancel}
      onConfirm={async (text) => {
        if (!result) return;
        await tasksApi.done(task.task_id, { result, result_text: text, effort_mark: effort || undefined });
        onDone();
      }}
    >
      <p className="tk-line">
        Заявка по адресу <b>{task.address}</b> уйдёт из вашего списка. Вернуть её обратно будет нельзя.
      </p>
      <fieldset className="tk-fieldset">
        <legend>Чем закончилось (выберите одно)</legend>
        <div className="tk-radio-cards">
          {results.map((r) => (
            <label key={r.value} className={`tk-radio-card${result === r.value ? ' on' : ''}`}>
              <input type="radio" name="tk-result" checked={result === r.value} onChange={() => setResult(r.value)} />
              <span>
                <b>{r.title}</b>
                <span className="tk-radio-text">{r.text}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className="tk-fieldset">
        <legend>Оказалось ли работы больше, чем оценила система? (необязательно)</legend>
        <div className="tk-radio-row">
          {efforts.map((e) => (
            <label key={e.value || 'none'} className={`tk-radio-chip${effort === e.value ? ' on' : ''}`}>
              <input type="radio" name="tk-effort" checked={effort === e.value} onChange={() => setEffort(e.value)} />
              {e.label}
            </label>
          ))}
        </div>
      </fieldset>
    </ConfirmDialog>
  );
}

export default function MyTasks({ onChanged }: TaskTabProps) {
  const [mun, setMun] = useState('');
  const [sev, setSev] = useState(0);
  const [due, setDue] = useState<'' | 'week'>('');
  const [data, setData] = useState<MyTasksResponse | null>(null);
  const [todayCount, setTodayCount] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<Msg | null>(null);
  const [act, setAct] = useState<Act | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [showLater, setShowLater] = useState(false);
  const territories = useRef<string[]>([]);
  const seq = useRef(0);

  const filtered = mun !== '' || sev !== 0 || due !== '';

  const load = useCallback(async () => {
    const my = ++seq.current;
    setLoading(true);
    try {
      const municipality = mun === MINE ? territories.current.join(';') : mun;
      // Число заявок «на сегодня» в сводке не должно зависеть от отбора, а сервер присылает
      // только отобранные группы — поэтому при включённом отборе спрашиваем ещё и полный список.
      const [res, full] = await Promise.all([
        tasksApi.my({ municipality, severity: sev, due }),
        filtered ? tasksApi.my() : Promise.resolve(null),
      ]);
      if (seq.current !== my) return;
      territories.current = res.my_territories ?? [];
      setData(res);
      setTodayCount(res.me.today_count ?? (full ?? res).groups.today.length);
      setError(null);
    } catch (e) {
      if (seq.current === my) setError(errorText(e));
    } finally {
      if (seq.current === my) setLoading(false);
    }
  }, [mun, sev, due, filtered]);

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

  const start = async (t: Task) => {
    setBusyId(t.task_id);
    try {
      await tasksApi.start(t.task_id);
      after(`Заявка по адресу ${t.address} взята в работу.`);
    } catch (e) {
      setMsg({ kind: 'error', text: errorText(e) });
    } finally {
      setBusyId(null);
    }
  };

  const reset = () => {
    setMun('');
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
  const days = Math.max(1, Math.round(me.days));
  const hasTerritories = data.my_territories.length > 0;

  return (
    <div className="tk-tab">
      <Hint
        id="my"
        lines={[
          'Начинайте с группы «Сегодня»: система уже расставила заявки по серьёзности и срокам.',
          'Нажмите «Взять в работу», когда начали заниматься заявкой, и «Закрыть заявку», когда закончили.',
          'У каждой заявки написано, почему она стоит на этом месте.',
          'Если не успеваете — нажмите «Не успеваю» и напишите почему: администратор решит, что делать.',
        ]}
      />

      <p className="tk-summary">
        {data.total > 0 ? (
          <>
            У вас <b>{countTasks(data.total)}</b>, работы примерно на <b>{countDays(days)}</b>. На сегодня — <b>{countTasks(todayCount)}</b>.{' '}
          </>
        ) : (
          <>У вас сейчас нет заявок. </>
        )}
        За неделю закрыто <b>{me.done_week}</b>.
      </p>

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
          <BigButton
            className={mun === MINE ? 'on' : ''}
            aria-pressed={mun === MINE}
            onClick={() => setMun(mun === MINE ? '' : MINE)}
          >
            {mun === MINE ? 'Только мой округ: включено' : 'Только мой округ'}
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
            <BigButton onClick={reset}>Сбросить</BigButton>
          </>
        )}
        {loading && <span className="tk-filters-count">Обновляем список…</span>}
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
          У вас {countTasks(data.total)}, но ни одна не подходит под выбранные округ, серьёзность и срок.
        </EmptyState>
      ) : (
        GROUPS.map((g) => {
          const items = data.groups[g.key] ?? [];
          const collapsed = g.key === 'later' && !showLater && items.length > 0;
          return (
            <section key={g.key} className="tk-group" aria-label={g.title}>
              <h2 className="tk-group-title">
                {g.title} <span className="tk-group-count">— {countTasks(items.length)}</span>
              </h2>
              {items.length === 0 ? (
                <p className="tk-group-empty">
                  {g.key === 'today'
                    ? filtered
                      ? 'На сегодня по такому отбору заявок нет.'
                      : 'На сегодня заявок нет. Можно взять заявку из группы «Завтра».'
                    : g.key === 'tomorrow'
                      ? 'На завтра заявок пока нет.'
                      : 'На более поздние дни заявок нет.'}
                </p>
              ) : collapsed ? (
                <BigButton onClick={() => setShowLater(true)}>Показать ещё {countTasks(items.length)}</BigButton>
              ) : (
                <>
                  <ul className="tk-list">
                    {items.map((t) => (
                      <TaskRow key={t.task_id} t={t} busy={busyId === t.task_id} onStart={start} onAct={setAct} />
                    ))}
                  </ul>
                  {g.key === 'later' && <BigButton onClick={() => setShowLater(false)}>Свернуть группу «Позже»</BigButton>}
                </>
              )}
            </section>
          );
        })
      )}

      {msg && (
        <Notice kind={msg.kind} floating onClose={() => setMsg(null)}>
          {msg.text}
        </Notice>
      )}

      {act?.kind === 'card' && <TaskCardDialog taskId={act.task.task_id} title={act.task.address} onClose={() => setAct(null)} />}

      {act?.kind === 'done' && (
        <CloseDialog task={act.task} onCancel={() => setAct(null)} onDone={() => after(`Заявка по адресу ${act.task.address} закрыта.`)} />
      )}

      {act?.kind === 'visited' && (
        <ConfirmDialog
          title="Отметить выезд"
          confirmLabel="Да, выезд состоялся"
          onCancel={() => setAct(null)}
          onConfirm={async () => {
            await tasksApi.visited(act.task.task_id);
            after(`Выезд по адресу ${act.task.address} отмечен.`);
          }}
        >
          <p className="tk-line">
            В заявке по адресу <b>{act.task.address}</b> будет записано, что выезд состоялся сегодня. Заявка останется у вас в работе. Убрать
            эту отметку потом нельзя.
          </p>
        </ConfirmDialog>
      )}

      {act?.kind === 'cant' && (
        <ConfirmDialog
          title="Не успеваю"
          confirmLabel="Сообщить администратору"
          textLabel="Напишите, почему не успеваете"
          textRequired
          textMinLength={5}
          onCancel={() => setAct(null)}
          onConfirm={async (text) => {
            await tasksApi.cant(act.task.task_id, text);
            after('Администратор увидит ваше сообщение. Заявка пока остаётся у вас.');
          }}
        >
          <p className="tk-line">
            Заявка по адресу <b>{act.task.address}</b> <b>остаётся у вас</b>. Администратор прочитает ваше сообщение и решит: передать её
            другому инспектору или оставить.
          </p>
        </ConfirmDialog>
      )}
    </div>
  );
}
