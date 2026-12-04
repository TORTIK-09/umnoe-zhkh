// Спека 4, часть 4: вкладка администратора «Нагрузка» — кто сколько несёт, что требует внимания,
// перенос заявок между инспекторами, отсутствие, норма, история за 30 дней.
import { useCallback, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { plural } from '../../lib';
import { useApi } from '../../state';
import { errorText } from './api';
import { BigButton, ConfirmDialog, DaysLeft, Dialog, EmptyState, Hint, LoadingLine, Mark, Notice, PointsBadge, SeverityBadge, countTasks, dayWords } from './kit';
import type { TaskTabProps } from './kit';
import { districtsApi } from './districtsApi';
import { InspectorDistrictsDialog, districtGroups } from './InspectorDistricts';
import { loadApi } from './loadApi';
import type { InspectorLoad, LoadResponse, LoadTask, RebalanceResult, SignalKind, Visits } from './loadApi';
import { LoadChart } from './LoadChart';
import { TaskCardDialog } from './TaskCard';

type Msg = { kind: 'ok' | 'error'; text: string; action?: ReactNode };
/** Что переносим: номера заявок, слова «что это» для окна и у кого они сейчас (если у одного). */
type Move = { ids: number[]; what: string; fromId: number | null };

const SIGNALS: { key: SignalKind; title: string; empty: string }[] = [
  { key: 'unknown', title: 'Неизвестно: в день выезда итог не отмечен', empty: 'Все выезды отмечены вовремя.' },
  { key: 'cant', title: 'Инспектор сообщил «не успеваю»', empty: 'Никто не сообщал, что не успевает.' },
  { key: 'burning', title: 'Срок горит (осталось 7 дней и меньше)', empty: 'Заявок с горящим сроком нет.' },
  { key: 'overdue', title: 'Срок истёк', empty: 'Заявок с истёкшим сроком нет.' },
];

/** Число по-русски: 2.5 → «2,5». */
function num(x: number): string {
  return String(x).replace('.', ',');
}

/** «3 дня», «5 дней», «2,5 дня». */
function daysOfWork(x: number): string {
  return `${num(x)} ${Number.isInteger(x) ? plural(x, 'день', 'дня', 'дней') : 'дня'}`;
}

function units(x: number): string {
  return `${num(x)} ${Number.isInteger(x) ? plural(x, 'условная единица', 'условные единицы', 'условных единиц') : 'условной единицы'}`;
}

/** Состав работы словами — теми же, что в знаке «Объём работы». */
function composition(i: InspectorLoad): string {
  const parts = [
    i.by_class.paper ? `бумаги — ${i.by_class.paper}` : '',
    i.by_class.simple ? `небольшие — ${i.by_class.simple}` : '',
    i.by_class.survey ? `средние — ${i.by_class.survey}` : '',
    i.by_class.heavy ? `большие — ${i.by_class.heavy}` : '',
  ].filter(Boolean);
  return parts.length ? parts.join(', ') : 'открытых заявок нет';
}

function visitsWords(v: Visits): string {
  const judged = v.on_time + v.late;
  const head = `За ${v.period_days} дней: `;
  const waiting = v.waiting > 0 ? ` Ещё по ${countTasks(v.waiting)} срок выезда не наступил.` : '';
  if (judged === 0 || v.share === null) {
    return `${head}пока нет заявок, по которым срок выезда уже прошёл, — судить рано.${waiting}`;
  }
  const wait = v.avg_wait_days === null ? ' Выездов пока не было, поэтому среднее ожидание не посчитать.' : ` Среднее ожидание выезда — ${daysOfWork(v.avg_wait_days)}.`;
  return `${head}выезд в срок — ${v.on_time}, с опозданием или без выезда — ${v.late}. В срок — ${num(Math.round(v.share * 100))}%.${wait}${waiting}`;
}

// --- строка заявки ---------------------------------------------------------------

function LoadTaskRow({
  t,
  showOwner,
  checked,
  onToggle,
  onMove,
  onOpen,
}: {
  t: LoadTask;
  showOwner?: boolean;
  checked?: boolean;
  onToggle?: () => void;
  onMove?: () => void;
  onOpen: () => void;
}) {
  return (
    <li className={`tk-task${checked ? ' selected' : ''}`}>
      {onToggle && (
        <label className="tk-check">
          <input type="checkbox" checked={!!checked} onChange={onToggle} />
          <span>Выбрать</span>
        </label>
      )}
      <div className="tk-task-main">
        <div className="tk-task-address">{t.address}</div>
        <div className="tk-task-sub">
          Тема: {t.group_name} · {t.municipality ? `Округ: ${t.municipality}` : 'Округ не указан'}
          {t.district ? ` · Район: ${t.district}` : ''}
          {showOwner ? ` · Инспектор: ${t.assignee || 'не назначен'}` : ''}
        </div>
        <div className="tk-badges">
          <SeverityBadge level={t.severity} name={t.severity_name} />
          <PointsBadge points={t.points} kind={t.class} />
          <DaysLeft days={t.days_left} />
          <Mark>{t.status_name}</Mark>
          {t.pinned && <Mark tone="warn">Закреплена</Mark>}
          {t.movable && <Mark>Новая, не начата</Mark>}
        </div>
        {t.cant_comment && (
          <p className="tk-why">
            <b>Инспектор написал:</b> {t.cant_comment}
          </p>
        )}
      </div>
      <div className="tk-task-actions">
        {onMove && <BigButton onClick={onMove}>Перенести другому инспектору</BigButton>}
        <BigButton variant="quiet" onClick={onOpen}>
          Подробнее
        </BigButton>
      </div>
    </li>
  );
}

// --- окно переноса ---------------------------------------------------------------

function ReassignDialog({ move, inspectors, onDone, onCancel }: { move: Move; inspectors: InspectorLoad[]; onDone: (text: string) => void; onCancel: () => void }) {
  const [to, setTo] = useState('auto');
  const targets = inspectors.filter((i) => !i.absent && i.user_id !== move.fromId);
  const target = targets.find((i) => String(i.user_id) === to);
  const n = move.ids.length;
  return (
    <ConfirmDialog
      title="Перенести другому инспектору"
      confirmLabel={`Перенести ${countTasks(n)}`}
      textLabel="Причина переноса"
      textRequired
      textMinLength={3}
      textPlaceholder="например: инспектор в отпуске с понедельника"
      canConfirm={targets.length > 0}
      onCancel={onCancel}
      onConfirm={async (reason) => {
        const res = await loadApi.reassign(move.ids, to === 'auto' ? null : Number(to), reason);
        onDone(
          `Перенесено: ${countTasks(res.moved)}.` +
            (res.skipped > 0 ? ` Не перенесено: ${res.skipped} — они уже закрыты или и так у выбранного инспектора.` : '') +
            (res.full?.length
              ? ` Не переданы из-за лимита (${res.limit} выезда в день): ${res.full.map((f) => `${f.address ?? `№ ${f.task_id}`} — ${dayWords(f.date)} у инспектора «${f.name}» день занят`).join('; ')}. Сначала перенесите дату выезда.`
              : ''),
        );
      }}
    >
      <p className="tk-line">
        Переносим: <b>{move.what}</b>.
      </p>
      {targets.length === 0 ? (
        <p className="tk-why"><b>Перенести некому:</b> на месте нет других инспекторов.</p>
      ) : (
        <>
          <label className="tk-select tk-select-block">
            <span>Кому передать</span>
            <select value={to} onChange={(e) => setTo(e.target.value)}>
              <option value="auto">Пусть система выберет сама</option>
              {targets.map((i) => (
                <option key={i.user_id} value={i.user_id}>
                  {i.name} — сейчас работы на {daysOfWork(i.days)}
                </option>
              ))}
            </select>
          </label>
          <p className="tk-line">
            <b>Что произойдёт:</b>{' '}
            {target
              ? `${n === 1 ? 'заявка перейдёт' : 'заявки перейдут'} к инспектору ${target.name} и ${n === 1 ? 'появится' : 'появятся'} в его списке.`
              : `система сама передаст ${n === 1 ? 'заявку' : 'каждую заявку'} тому из инспекторов на месте, у кого меньше работы.`}{' '}
            У прежнего инспектора {n === 1 ? 'она пропадёт' : 'они пропадут'}. Срок ответа заявителю не меняется. Перенос и причина запишутся в историю{' '}
            {n === 1 ? 'заявки' : 'каждой заявки'}.
          </p>
        </>
      )}
    </ConfirmDialog>
  );
}

// --- окно «Заявки инспектора» ------------------------------------------------------

function InspectorTasksDialog({ insp, onMove, onClose }: { insp: InspectorLoad; onMove: (ids: number[]) => void; onClose: () => void }) {
  const q = useApi(() => loadApi.inspectorTasks(insp.user_id), [insp.user_id], insp.user_id);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [cardId, setCardId] = useState<number | null>(null);
  const items = q.data?.items;
  const n = selected.size;
  const all = !!items && items.length > 0 && n === items.length;

  const toggle = (id: number) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <Dialog
      title={`Заявки инспектора: ${insp.name}`}
      onClose={onClose}
      wide
      footer={
        <>
          <BigButton variant="primary" disabled={n === 0} onClick={() => onMove([...selected])}>
            {n === 0 ? 'Перенести выбранные' : `Перенести выбранные: ${n}`}
          </BigButton>
          <BigButton onClick={onClose}>Закрыть</BigButton>
          {n === 0 && items && items.length > 0 && <span className="tk-foot-note">Отметьте галочкой заявки, которые нужно перенести.</span>}
        </>
      }
    >
      {!items ? (
        q.error ? (
          <Notice kind="error" action={<BigButton onClick={q.reload}>Повторить</BigButton>}>
            {q.error}
          </Notice>
        ) : (
          <LoadingLine>Загружаем заявки инспектора…</LoadingLine>
        )
      ) : items.length === 0 ? (
        <EmptyState title="Открытых заявок у инспектора нет">Переносить нечего.</EmptyState>
      ) : (
        <>
          <p className="tk-line">
            Открытых заявок — <b>{items.length}</b>, сначала те, у которых срок ближе. Перенести можно любую, но начатую заявку лучше оставить тому, кто её
            ведёт.
          </p>
          <div className="tk-select-bar">
            <BigButton onClick={() => setSelected(all ? new Set() : new Set(items.map((t) => t.task_id)))}>{all ? 'Снять все отметки' : `Выбрать все ${items.length}`}</BigButton>
            {items.some((t) => t.movable) && (
              <BigButton onClick={() => setSelected(new Set(items.filter((t) => t.movable).map((t) => t.task_id)))}>Выбрать только новые, не начатые</BigButton>
            )}
          </div>
          <ul className="tk-list tk-list-in-dialog">
            {items.map((t) => (
              <LoadTaskRow key={t.task_id} t={t} checked={selected.has(t.task_id)} onToggle={() => toggle(t.task_id)} onOpen={() => setCardId(t.task_id)} />
            ))}
          </ul>
        </>
      )}
      {cardId !== null && <TaskCardDialog taskId={cardId} onClose={() => setCardId(null)} />}
    </Dialog>
  );
}

// --- окно «Изменить норму» ---------------------------------------------------------

function NormDialog({ insp, onDone, onCancel }: { insp: InspectorLoad; onDone: (text: string) => void; onCancel: () => void }) {
  const [value, setValue] = useState(String(insp.capacity));
  const n = Number(value);
  const valid = /^\d+$/.test(value.trim()) && n >= 1 && n <= 20;
  return (
    <ConfirmDialog
      title={`Изменить норму: ${insp.name}`}
      confirmLabel="Сохранить норму"
      canConfirm={valid && n !== insp.capacity}
      onCancel={onCancel}
      onConfirm={async () => {
        const res = await loadApi.inspector(insp.user_id, { capacity: n });
        onDone(`Норма инспектора ${insp.name} теперь ${units(res.capacity)} в день.`);
      }}
    >
      <p className="tk-line">
        Норма — это сколько условных единиц работы инспектор успевает за день. По ней система делит заявки поровну и считает, на сколько дней у человека
        работы. Сейчас норма — <b>{insp.capacity}</b>.
      </p>
      <label className="tk-select tk-select-block">
        <span>Новая норма в день (от 1 до 20)</span>
        <input type="number" min={1} max={20} step={1} inputMode="numeric" value={value} onChange={(e) => setValue(e.target.value)} />
      </label>
      {!valid && <p className="tk-field-note">Введите целое число от 1 до 20.</p>}
      <p className="tk-line">
        <b>Что произойдёт:</b> заявки, которые уже у инспектора, останутся у него. Изменится его план по дням и доля в новых заявках.
      </p>
    </ConfirmDialog>
  );
}

// --- карточка инспектора -----------------------------------------------------------

function InspectorCard({
  i,
  onTasks,
  onAbsent,
  onNorm,
  onDistricts,
}: {
  i: InspectorLoad;
  onTasks: () => void;
  onAbsent: () => void;
  onNorm: () => void;
  /** нет — в муниципалитетах инспектора районов нет, предлагать нечего */
  onDistricts?: () => void;
}) {
  return (
    <li className="tk-task tk-insp">
      <div className="tk-task-main">
        <div className="tk-task-address">{i.name}</div>
        {((i.territories ?? []).length > 0 || (i.districts ?? []).length > 0) && (
          <div className="tk-task-sub">
            {[(i.territories ?? []).length ? `Округ: ${i.territories.join(', ')}` : '', (i.districts ?? []).length ? `Район: ${i.districts.join(', ')}` : '']
              .filter(Boolean)
              .join(' · ')}
          </div>
        )}
        <div className="tk-badges">
          {i.absent ? <Mark tone="warn">Отсутствует</Mark> : <Mark>На месте</Mark>}
          {i.overloaded && <Mark tone="alert">Перегруз на сегодня</Mark>}
          {i.cant > 0 && <Mark tone="warn">Сообщил «не успеваю»: {i.cant}</Mark>}
          {i.unknown > 0 && <Mark tone="alert">Неизвестно: {i.unknown}</Mark>}
          {i.overdue > 0 && <Mark tone="alert">Срок истёк: {i.overdue}</Mark>}
        </div>
        <p className="tk-insp-days">
          Работы на <b>{daysOfWork(i.days)}</b> <span className="tk-soft">({units(i.points)}, норма — {num(i.capacity)} в день)</span>
        </p>
        <dl className="tk-insp-facts">
          <div>
            <dt>Открытых заявок</dt>
            <dd>{i.tasks}</dd>
          </div>
          <div>
            <dt>В работе</dt>
            <dd>{i.in_work}</dd>
          </div>
          <div>
            <dt>Закреплено</dt>
            <dd>{i.pinned}</dd>
          </div>
          <div>
            <dt>Срок горит</dt>
            <dd>{i.burning}</dd>
          </div>
          <div>
            <dt>Решено за 7 дней</dt>
            <dd>{i.done_week}</dd>
          </div>
          <div>
            <dt>Решено за 30 дней</dt>
            <dd>{i.done_month}</dd>
          </div>
        </dl>
        <p className="tk-line">Состав работы: {composition(i)}.</p>
        <p className="tk-line">
          На сегодня занято {num(i.today_points)} из {num(i.capacity)}
          {i.overloaded ? (
            <>
              {' '}
              — <b>перегруз</b>: работы на сегодня больше нормы.
            </>
          ) : (
            '.'
          )}
        </p>
      </div>
      <div className="tk-task-actions">
        <BigButton onClick={onTasks} disabled={i.tasks === 0}>
          Заявки инспектора
        </BigButton>
        <BigButton onClick={onAbsent}>{i.absent ? 'Вернулся' : 'Отметить отсутствие'}</BigButton>
        <BigButton onClick={onNorm}>Изменить норму</BigButton>
        {onDistricts && <BigButton onClick={onDistricts}>Районы инспектора</BigButton>}
      </div>
    </li>
  );
}

// --- вкладка -------------------------------------------------------------------------

export default function Load({ user, onChanged }: TaskTabProps) {
  const [data, setData] = useState<LoadResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<Msg | null>(null);
  const [open, setOpen] = useState<Record<SignalKind, boolean>>({ unknown: true, cant: true, burning: false, overdue: false });
  const [cardId, setCardId] = useState<number | null>(null);
  const [move, setMove] = useState<Move | null>(null);
  const [tasksOf, setTasksOf] = useState<InspectorLoad | null>(null);
  const [absence, setAbsence] = useState<InspectorLoad | null>(null);
  const [norm, setNorm] = useState<InspectorLoad | null>(null);
  const [districtsOf, setDistrictsOf] = useState<InspectorLoad | null>(null);
  // какие районы есть в каких муниципалитетах; не загрузилось — кнопки «Районы инспектора» просто не будет
  const names = useApi(() => districtsApi.names(), []);
  const [balance, setBalance] = useState<RebalanceResult | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [floodN, setFloodN] = useState('5000');
  const [askFlood, setAskFlood] = useState(false);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const my = ++seq.current;
    setLoading(true);
    try {
      const res = await loadApi.load();
      if (seq.current !== my) return;
      setData(res);
      setError(null);
    } catch (e) {
      if (seq.current === my) setError(errorText(e));
    } finally {
      if (seq.current === my) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const after = (text: string, action?: ReactNode) => {
    setMove(null);
    setAbsence(null);
    setNorm(null);
    setDistrictsOf(null);
    setBalance(null);
    setAskFlood(false);
    setMsg({ kind: 'ok', text, action });
    void load();
    onChanged();
  };

  const askBalance = async () => {
    setPreparing(true);
    try {
      setBalance(await loadApi.rebalance(true));
    } catch (e) {
      setMsg({ kind: 'error', text: errorText(e) });
    } finally {
      setPreparing(false);
    }
  };

  if (!data) {
    if (error) {
      return (
        <Notice kind="error" action={<BigButton onClick={() => void load()}>Повторить</BigButton>}>
          {error}
        </Notice>
      );
    }
    return <LoadingLine>Считаем загрузку инспекторов…</LoadingLine>;
  }

  const counts = data.signal_counts;
  const calm = counts.unknown + counts.cant + counts.burning + counts.overdue === 0;
  const present = data.inspectors.filter((i) => !i.absent);
  const flood = Number(floodN);
  const floodOk = /^\d+$/.test(floodN.trim()) && flood >= 1 && flood <= 5000;
  const showDemo = data.demo && user.role === 'admin';
  const groupsOf = (i: InspectorLoad) => districtGroups(names.data?.districts ?? {}, i.territories ?? [], i.districts ?? []);

  // перенос по одной заявке из сигналов
  const moveOne = (t: LoadTask) => setMove({ ids: [t.task_id], what: `заявка «${t.address}» (${t.group_name}), сейчас у инспектора ${t.assignee || 'без имени'}`, fromId: t.assignee_id });

  // сводка переноса при выравнивании: от кого к кому, сколько заявок и какого объёма
  const pairs = new Map<string, { from: string; to: string; tasks: number; points: number }>();
  for (const m of balance?.moves ?? []) {
    const key = `${m.from_name}→${m.to_name}`;
    const p = pairs.get(key) ?? { from: m.from_name, to: m.to_name, tasks: 0, points: 0 };
    p.tasks += 1;
    p.points += m.points;
    pairs.set(key, p);
  }

  return (
    <div className="tk-tab">
      <Hint
        id="load"
        lines={[
          'Сначала посмотрите сигналы: кто написал «не успеваю», где срок горит или уже истёк. Такую заявку можно перенести другому инспектору.',
          'Ниже — каждый инспектор: на сколько дней у него работы и из чего она состоит. Если человека нет на месте, нажмите «Отметить отсутствие». Район большого города задаётся кнопкой «Районы инспектора».',
          'Если у одних работы намного больше, чем у других, нажмите «Выровнять загрузку» — система покажет, что перенесёт, и спросит подтверждение.',
          'Сама система переносит только новые заявки: не начатые и не закреплённые. Остальные переносите руками, с причиной.',
        ]}
      />

      {error && (
        <Notice kind="error" action={<BigButton onClick={() => void load()}>Повторить</BigButton>}>
          Данные не обновились: {error} Показаны прежние.
        </Notice>
      )}

      <section className="tk-section" aria-labelledby="tk-load-signals">
        <h2 id="tk-load-signals" className="tk-section-title">
          Что требует внимания
        </h2>
        <p className="tk-summary">
          {calm ? (
            'Сейчас всё спокойно: никто не сообщал «не успеваю», горящих и истёкших сроков нет.'
          ) : (
            <>
              Итог выезда не отмечен — <b>{counts.unknown}</b>, сообщили «не успеваю» — <b>{counts.cant}</b>, срок горит — <b>{counts.burning}</b>, срок истёк — <b>{counts.overdue}</b>.
            </>
          )}
          {loading ? ' Обновляем…' : ''}
        </p>
        {SIGNALS.map((s) => {
          const items = data.signals[s.key];
          const total = counts[s.key];
          const isOpen = open[s.key] && total > 0;
          return (
            <div key={s.key} className="tk-signal">
              <div className="tk-signal-head">
                <h3>
                  {s.title} — {total === 0 ? 'нет' : countTasks(total)}
                </h3>
                {total > 0 ? (
                  <BigButton aria-expanded={isOpen} onClick={() => setOpen({ ...open, [s.key]: !open[s.key] })}>
                    {isOpen ? 'Свернуть список' : 'Показать список'}
                  </BigButton>
                ) : (
                  <span className="tk-soft">{s.empty}</span>
                )}
              </div>
              {isOpen && (
                <>
                  {total > items.length && (
                    <p className="tk-line">
                      Показаны первые {items.length} из {total}. Остальные видны в списках инспекторов — кнопка «Заявки инспектора» ниже.
                    </p>
                  )}
                  <ul className="tk-list">
                    {items.map((t) => (
                      <LoadTaskRow key={t.task_id} t={t} showOwner onMove={() => moveOne(t)} onOpen={() => setCardId(t.task_id)} />
                    ))}
                  </ul>
                </>
              )}
            </div>
          );
        })}
      </section>

      <section className="tk-section" aria-labelledby="tk-load-insp">
        <div className="tk-section-head">
          <h2 id="tk-load-insp" className="tk-section-title">
            Инспекторы
          </h2>
          <BigButton variant="primary" disabled={preparing || present.length < 2} onClick={() => void askBalance()}>
            {preparing ? 'Считаем, что перенести…' : 'Выровнять загрузку'}
          </BigButton>
        </div>
        <p className="tk-line">
          Всего инспекторов — {data.inspectors.length}, на месте — {present.length}. Работа считается в условных единицах: чем больше заявка, тем больше единиц.
          {present.length < 2 ? ' Выровнять загрузку можно, когда на месте хотя бы двое.' : ''}
        </p>
        {data.inspectors.length === 0 ? (
          <EmptyState title="Инспекторов пока нет">Когда в системе появятся сотрудники с ролью инспектора, их загрузка будет показана здесь.</EmptyState>
        ) : (
          <ul className="tk-list">
            {data.inspectors.map((i) => (
              <InspectorCard
                key={i.user_id}
                i={i}
                onTasks={() => setTasksOf(i)}
                onAbsent={() => setAbsence(i)}
                onNorm={() => setNorm(i)}
                onDistricts={groupsOf(i).length > 0 ? () => setDistrictsOf(i) : undefined}
              />
            ))}
          </ul>
        )}
      </section>

      <section className="tk-section" aria-labelledby="tk-load-visits">
        <h2 id="tk-load-visits" className="tk-section-title">
          Выезд к {data.visits.target_days}-му дню
        </h2>
        <p className="tk-line">{visitsWords(data.visits)}</p>
      </section>

      <section className="tk-section" aria-labelledby="tk-load-history">
        <h2 id="tk-load-history" className="tk-section-title">
          Как менялась очередь за {data.history.length} дней
        </h2>
        <LoadChart history={data.history} />
      </section>

      {showDemo && (
        <section className="tk-section" aria-labelledby="tk-load-demo">
          <h2 id="tk-load-demo" className="tk-section-title">
            Показ: утром пришло много заявок
          </h2>
          <p className="tk-line">Это блок только для показа. Он заводит сегодняшним днём новые заявки из прошлых обращений — чтобы показать, как система справляется с наплывом.</p>
          <div className="tk-filters">
            <label className="tk-select">
              <span>Сколько заявок (от 1 до 5000)</span>
              <input type="number" min={1} max={5000} step={1} inputMode="numeric" value={floodN} onChange={(e) => setFloodN(e.target.value)} />
            </label>
            <BigButton disabled={!floodOk} onClick={() => setAskFlood(true)}>
              Показ: завести заявки
            </BigButton>
            {!floodOk && <span className="tk-filters-count">Введите целое число от 1 до 5000.</span>}
          </div>
        </section>
      )}

      {msg && (
        <Notice kind={msg.kind} floating onClose={() => setMsg(null)} action={msg.action}>
          {msg.text}
        </Notice>
      )}

      {cardId !== null && <TaskCardDialog taskId={cardId} onClose={() => setCardId(null)} />}

      {tasksOf && (
        <InspectorTasksDialog
          insp={tasksOf}
          onClose={() => setTasksOf(null)}
          onMove={(ids) => {
            setMove({ ids, what: `${countTasks(ids.length)} инспектора ${tasksOf.name}`, fromId: tasksOf.user_id });
            setTasksOf(null);
          }}
        />
      )}

      {move && <ReassignDialog move={move} inspectors={data.inspectors} onCancel={() => setMove(null)} onDone={(text) => after(text)} />}

      {districtsOf && (
        <InspectorDistrictsDialog
          userId={districtsOf.user_id}
          name={districtsOf.name}
          saved={districtsOf.districts ?? []}
          groups={groupsOf(districtsOf)}
          onCancel={() => setDistrictsOf(null)}
          onDone={(text) => after(text)}
        />
      )}

      {norm && <NormDialog insp={norm} onCancel={() => setNorm(null)} onDone={(text) => after(text)} />}

      {absence && !absence.absent && (
        <ConfirmDialog
          title={`Отметить отсутствие: ${absence.name}`}
          confirmLabel="Отметить отсутствие"
          onCancel={() => setAbsence(null)}
          onConfirm={async () => {
            const who = absence;
            const res = await loadApi.inspector(who.user_id, { absent: true });
            const left = res.left.length;
            after(
              `${who.name} отмечен отсутствующим. Другим инспекторам передано: ${countTasks(res.moved)}. У него осталось: ${countTasks(left)}` +
                (left > 0 ? ' — начатые, закреплённые и старые. Посмотрите их и решите, что перенести руками.' : '.'),
              left > 0 ? <BigButton onClick={() => { setMsg(null); setTasksOf({ ...who, absent: true }); }}>Показать оставшиеся заявки</BigButton> : undefined,
            );
          }}
        >
          <p className="tk-line">
            Сейчас у инспектора <b>{countTasks(absence.tasks)}</b>.
          </p>
          <p className="tk-line">
            <b>Что произойдёт:</b> новые заявки перестанут к нему приходить. Свежие заявки, которые он ещё не начал (их {absence.movable}), система сразу
            разделит между остальными инспекторами на месте.
          </p>
          <p className="tk-line">
            Начатые, закреплённые и старые заявки <b>останутся у него</b> — система чужую начатую работу не забирает. После подтверждения вы увидите, сколько
            их осталось, и сможете открыть их список, чтобы перенести руками.
          </p>
          {present.filter((i) => i.user_id !== absence.user_id).length === 0 && (
            <p className="tk-why"><b>Обратите внимание:</b> на месте нет других инспекторов. Передать заявки некому — все они останутся у него.</p>
          )}
        </ConfirmDialog>
      )}

      {absence && absence.absent && (
        <ConfirmDialog
          title={`Инспектор вернулся: ${absence.name}`}
          confirmLabel="Отметить, что вернулся"
          onCancel={() => setAbsence(null)}
          onConfirm={async () => {
            const who = absence;
            await loadApi.inspector(who.user_id, { absent: false });
            after(`${who.name} снова на месте. Новые заявки будут приходить и к нему.`);
          }}
        >
          <p className="tk-line">
            <b>Что произойдёт:</b> инспектор снова будет получать новые заявки наравне с остальными. Заявки, которые перенесли на время его отсутствия, сами
            обратно не вернутся — если нужно, перенесите их руками.
          </p>
        </ConfirmDialog>
      )}

      {balance && (
        <ConfirmDialog
          title="Выровнять загрузку"
          confirmLabel={balance.moved > 0 ? `Перенести ${countTasks(balance.moved)}` : 'Перенести'}
          canConfirm={balance.moved > 0}
          cancelLabel={balance.moved > 0 ? 'Отмена' : 'Закрыть'}
          wide
          onCancel={() => setBalance(null)}
          onConfirm={async () => {
            const res = await loadApi.rebalance(false);
            after(
              res.moved > 0
                ? `Перенесено: ${countTasks(res.moved)}. Разница в загрузке была ${daysOfWork(res.gap_before)}, стала ${daysOfWork(res.gap_after)}.`
                : 'Переносить оказалось нечего: пока вы смотрели, загрузка изменилась.',
            );
          }}
        >
          {balance.moved === 0 ? (
            <>
              <p className="tk-line">
                <b>Переносить нечего.</b>{' '}
                {balance.gap_before <= data.gap_limit
                  ? `Загрузка уже ровная: разница между самым загруженным и самым свободным инспектором — ${daysOfWork(balance.gap_before)} работы. Выравнивать нужно, когда она больше ${daysOfWork(data.gap_limit)}.`
                  : `Разница между самым загруженным и самым свободным инспектором — ${daysOfWork(balance.gap_before)} работы, но подходящих заявок для переноса нет.`}
              </p>
              <p className="tk-line">
                Сама система переносит только свежие заявки: назначенные не раньше двух дней назад, не начатые и не закреплённые. Остальные можно перенести
                руками — кнопка «Заявки инспектора».
              </p>
            </>
          ) : (
            <>
              <p className="tk-line">
                Будет перенесено <b>{countTasks(balance.moved)}</b> — от более загруженных инспекторов к более свободным. Переносятся только свежие заявки: не
                начатые и не закреплённые.
              </p>
              <p className="tk-line">
                Разница в загрузке между самым загруженным и самым свободным: было <b>{daysOfWork(balance.gap_before)}</b> работы, станет{' '}
                <b>{daysOfWork(balance.gap_after)}</b>.
              </p>
              <table className="tk-table">
                <caption>Кто кому передаёт. Объём — в условных единицах работы.</caption>
                <thead>
                  <tr>
                    <th scope="col">От кого</th>
                    <th scope="col">Кому</th>
                    <th scope="col">Заявок</th>
                    <th scope="col">Объём</th>
                  </tr>
                </thead>
                <tbody>
                  {[...pairs.values()].map((p) => (
                    <tr key={`${p.from}→${p.to}`}>
                      <th scope="row">{p.from}</th>
                      <td>{p.to}</td>
                      <td>{p.tasks}</td>
                      <td>{p.points}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="tk-line">Каждый перенос запишется в историю заявки.</p>
            </>
          )}
        </ConfirmDialog>
      )}

      {askFlood && (
        <ConfirmDialog
          title="Показ: утром пришло много заявок"
          confirmLabel={`Завести ${countTasks(flood)}`}
          onCancel={() => setAskFlood(false)}
          onConfirm={async () => {
            const res = await loadApi.flood(flood);
            after(`Создано ${countTasks(res.created)}, из них по нашей теме — ${res.in_scope}. Они на вкладке «На рассмотрении».`);
          }}
        >
          <p className="tk-line">
            Это кнопка только для показа. В системе появится до <b>{countTasks(flood)}</b> с сегодняшней датой — их увидят все, кто сейчас работает с
            заявками. Письма по ним не отправляются.
          </p>
          <p className="tk-line">Убрать эти заявки потом будет нельзя.</p>
        </ConfirmDialog>
      )}
    </div>
  );
}
