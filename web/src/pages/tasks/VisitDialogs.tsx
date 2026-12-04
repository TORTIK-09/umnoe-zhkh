// Окна инспектора вокруг выезда — «Взять в работу» с датой, «Перенести дату», «Проблема решена»,
// «Не решена» (с датой повторного выезда), «Выезда не было», «Не успеваю».
// На один день — не больше трёх выездов: занятые дни в окнах выбрать нельзя.
// Ими пользуются вкладки «Заявки» и «Календарь».
import { useEffect, useId, useState } from 'react';
import { tasksApi } from './api';
import type { EffortMark, Task } from './api';
import { ConfirmDialog, addDays, dayFull, dayNear, dayWords } from './kit';

// --- занятые дни ----------------------------------------------------------------

/** Сколько выездов уже стоит на каждый день и сколько можно. */
export interface Busy {
  limit: number;
  days: Record<string, number>;
  /** авария или угроза людям: лимит не действует */
  urgent?: boolean;
}
const NO_BUSY: Busy = { limit: 3, days: {} };

/** Занятость дней инспектора; заявка, которую переносим, в счёт не идёт. Нет ответа — сервер всё равно проверит. */
function useBusy(task: Task, moving = false): Busy {
  const [busy, setBusy] = useState<Busy>(NO_BUSY);
  const taskId = moving ? task.task_id : undefined;
  // аварию и угрозу людям можно назначить и на занятый день
  const urgent = task.severity >= 4;
  useEffect(() => {
    let alive = true;
    tasksApi
      .busyDays(taskId)
      .then((r) => {
        if (alive) setBusy({ limit: urgent ? Infinity : r.limit, days: r.days, urgent });
      })
      .catch(() => {
        /* без занятости окно работает: полный день не даст выбрать сервер */
      });
    return () => {
      alive = false;
    };
  }, [taskId, urgent]);
  return busy;
}

function isFull(busy: Busy, iso: string): boolean {
  return (busy.days[iso] ?? 0) >= busy.limit;
}

// --- рабочие дни ----------------------------------------------------------------

/** Какие дни рабочие: дата → да/нет. Чего в списке нет — считаем по дню недели. */
export type Workdays = Record<string, boolean>;

const SHORT_WEEKDAYS = ['вс', 'пн', 'вт', 'ср', 'чт', 'пт', 'сб'];

function weekdayIndex(iso: string): number {
  return new Date(`${iso}T00:00:00Z`).getUTCDay();
}

export function isWorkday(map: Workdays, iso: string): boolean {
  if (iso in map) return map[iso];
  const d = weekdayIndex(iso);
  return d !== 0 && d !== 6;
}

/**
 * Рабочие дни на пять недель вперёд — из календаря инспектора (сервер знает праздники).
 * Пока ответа нет или он не пришёл, выходными считаются суббота и воскресенье.
 */
export function useWorkdays(): Workdays {
  const [map, setMap] = useState<Workdays>({});
  useEffect(() => {
    let alive = true;
    tasksApi
      .calendar(35)
      .then((res) => {
        if (alive) setMap(Object.fromEntries(res.days.map((d) => [d.date, d.workday])));
      })
      .catch(() => {
        /* без календаря окна работают: выходные — по дню недели */
      });
    return () => {
      alive = false;
    };
  }, []);
  return map;
}

// --- поле даты ------------------------------------------------------------------

interface Chip {
  label: string;
  value: string;
}

/** «Сегодня», «Завтра» и пять ближайших рабочих дней после них. */
function nearChips(today: string, workdays: Workdays): Chip[] {
  const rest = (iso: string) => (isWorkday(workdays, iso) ? '' : ' (выходной)');
  const tomorrow = addDays(today, 1);
  const chips: Chip[] = [
    { label: `Сегодня${rest(today)}`, value: today },
    { label: `Завтра${rest(tomorrow)}`, value: tomorrow },
  ];
  for (let n = 2; n < 40 && chips.length < 7; n++) {
    const d = addDays(today, n);
    if (isWorkday(workdays, d)) chips.push({ label: `${SHORT_WEEKDAYS[weekdayIndex(d)]}, ${dayWords(d)}`, value: d });
  }
  return chips;
}

/** Поле даты: быстрые кнопки, обычное поле с календарём телефона и выбранный день словами. */
function DateField({
  label,
  value,
  onChange,
  today,
  min,
  chips,
  workdays,
  busy,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  today: string;
  /** раньше этого дня выбрать нельзя */
  min: string;
  chips: Chip[];
  workdays: Workdays;
  busy: Busy;
}) {
  const id = useId();
  const early = value !== '' && value < min;
  const full = value !== '' && isFull(busy, value);
  return (
    <div className="tk-field tk-datefield">
      <label htmlFor={id}>{label}</label>
      <div className="tk-chips" role="group" aria-label="Быстрый выбор даты">
        {chips.map((c) => (
          <button key={c.value} type="button" className={`tk-chip${value === c.value ? ' on' : ''}`} aria-pressed={value === c.value} disabled={isFull(busy, c.value)} onClick={() => onChange(c.value)}>
            {c.label}
            {isFull(busy, c.value) ? ' — занято' : ''}
          </button>
        ))}
      </div>
      <span className="tk-field-note">или выберите день в календаре:</span>
      <input id={id} type="date" value={value} min={min} max={addDays(today, 120)} onChange={(e) => onChange(e.target.value)} />
      {value === '' ? (
        <div className="tk-field-note">Дата не выбрана. Нажмите кнопку с днём или выберите день в поле.</div>
      ) : early ? (
        <div className="tk-date-chosen tk-date-bad">{min === today ? 'Этот день уже прошёл — выберите сегодня или позже.' : 'Повторный выезд можно назначить на завтра или позже.'}</div>
      ) : full ? (
        <div className="tk-date-chosen tk-date-bad">
          На {dayWords(value)} у вас уже {busy.limit} выезда — больше на один день назначить нельзя. Выберите другой день.
        </div>
      ) : (
        <div className="tk-date-chosen">
          Выбрано: <b>{dayFull(value, today)}</b>
          {isWorkday(workdays, value) ? '' : ' — это выходной день'}
          {busy.days[value] ? (busy.urgent ? ` · выездов в этот день уже ${busy.days[value]}; срочную заявку можно назначить сверх лимита` : ` · выездов в этот день уже ${busy.days[value]} из ${busy.limit}`) : ''}
        </div>
      )}
    </div>
  );
}

// --- окна -----------------------------------------------------------------------

interface DialogProps {
  task: Task;
  today: string;
  workdays: Workdays;
  /** текст сообщения «получилось» */
  onDone: (text: string) => void;
  onCancel: () => void;
}

/** «Взять в работу»: без даты выезда взять нельзя. */
export function TakeDialog({ task, today, workdays, onDone, onCancel }: DialogProps) {
  const [date, setDate] = useState(task.bucket === 'today' ? today : addDays(today, 1));
  const busy = useBusy(task);
  return (
    <ConfirmDialog
      title="Взять в работу"
      confirmLabel="Взять в работу"
      canConfirm={date !== '' && date >= today && !isFull(busy, date)}
      onCancel={onCancel}
      onConfirm={async () => {
        await tasksApi.start(task.task_id, date);
        onDone(`Заявка по адресу ${task.address} взята в работу. Выезд — ${dayNear(date, today)}.`);
      }}
    >
      <p className="tk-dialog-address">{task.address}</p>
      <DateField label="Когда планируете выезд?" value={date} onChange={setDate} today={today} min={today} chips={nearChips(today, workdays)} workdays={workdays} busy={busy} />
      <p className="tk-line">Перенести дату можно не позже чем за 2 дня до выезда. Итог выезда нужно отметить в тот же день.</p>
    </ConfirmDialog>
  );
}

/** «Перенести дату» — первого или повторного выезда, не позже чем за два дня до него. */
export function RescheduleDialog({ task, today, workdays, onDone, onCancel }: DialogProps) {
  const current = task.visit_planned ?? '';
  const [date, setDate] = useState(current >= today ? current : '');
  const busy = useBusy(task, true);
  return (
    <ConfirmDialog
      title="Перенести дату выезда"
      confirmLabel="Перенести"
      canConfirm={date !== '' && date >= today && date !== current && !isFull(busy, date)}
      onCancel={onCancel}
      onConfirm={async () => {
        await tasksApi.reschedule(task.task_id, date);
        onDone(`Выезд по адресу ${task.address} перенесён: ${dayNear(date, today)}.`);
      }}
    >
      <p className="tk-dialog-address">{task.address}</p>
      <p className="tk-line">
        Сейчас {task.repeat ? 'повторный выезд' : 'выезд'} назначен на <b>{current ? dayFull(current, today) : 'дату, которая не указана'}</b>.
      </p>
      <DateField label="Новая дата выезда" value={date} onChange={setDate} today={today} min={today} chips={nearChips(today, workdays)} workdays={workdays} busy={busy} />
      {date !== '' && date === current && <p className="tk-field-note">Это та же дата. Чтобы перенести, выберите другой день.</p>}
      <p className="tk-line">Заявка остаётся у вас. Перенос запишется в её историю.</p>
    </ConfirmDialog>
  );
}

/** Из «Неизвестно»: выезда не было — причина и новая дата. */
export function NoVisitDialog({ task, today, workdays, onDone, onCancel }: DialogProps) {
  const [date, setDate] = useState('');
  const busy = useBusy(task, true);
  return (
    <ConfirmDialog
      title="Выезда не было"
      confirmLabel="Сохранить и назначить новую дату"
      textLabel="Почему выезда не было"
      textRequired
      textMinLength={5}
      canConfirm={date !== '' && date >= today && !isFull(busy, date)}
      onCancel={onCancel}
      onConfirm={async (reason) => {
        await tasksApi.noVisit(task.task_id, reason, date);
        onDone(`Записано: выезда не было. Новая дата по адресу ${task.address} — ${dayNear(date, today)}.`);
      }}
      after={<DateField label="Новая дата выезда (обязательно)" value={date} onChange={setDate} today={today} min={today} chips={nearChips(today, workdays)} workdays={workdays} busy={busy} />}
    >
      <p className="tk-dialog-address">{task.address}</p>
      <p className="tk-line">Причина и новая дата запишутся в историю заявки. Администратор увидит, что выезд не состоялся.</p>
    </ConfirmDialog>
  );
}

const EFFORTS: { value: EffortMark | ''; label: string }[] = [
  { value: '', label: 'не отвечать' },
  { value: 'easier', label: 'меньше' },
  { value: 'as_rated', label: 'как оценено' },
  { value: 'harder', label: 'больше' },
];

/** «Проблема решена»: заявка закрывается. */
export function SolvedDialog({ task, onDone, onCancel }: Omit<DialogProps, 'workdays' | 'today'>) {
  const [effort, setEffort] = useState<EffortMark | ''>('');
  return (
    <ConfirmDialog
      title="Проблема решена"
      confirmLabel="Да, проблема решена"
      textLabel={task.unknown ? 'Что было на месте (обязательно: итог отмечается позже дня выезда)' : 'Комментарий: что сделано'}
      textRequired={task.unknown}
      textMinLength={5}
      onCancel={onCancel}
      onConfirm={async (note) => {
        await tasksApi.resolve(task.task_id, { solved: true, note, effort_mark: effort || undefined });
        onDone(`Заявка по адресу ${task.address} закрыта: проблема решена.`);
      }}
      after={
        <fieldset className="tk-fieldset">
          <legend>Работы оказалось меньше или больше, чем оценила система? (необязательно)</legend>
          <div className="tk-radio-row">
            {EFFORTS.map((e) => (
              <label key={e.value || 'none'} className={`tk-radio-chip${effort === e.value ? ' on' : ''}`}>
                <input type="radio" name="tk-effort" checked={effort === e.value} onChange={() => setEffort(e.value)} />
                {e.label}
              </label>
            ))}
          </div>
        </fieldset>
      }
    >
      <p className="tk-dialog-address">{task.address}</p>
      {/* фокус — на этой строке, а не на поле: иначе телефон сразу открывает клавиатуру */}
      <p className="tk-line tk-nofocus" tabIndex={-1} data-autofocus>
        Заявка будет закрыта и уйдёт из вашего списка. Вернуть её обратно будет нельзя.
      </p>
    </ConfirmDialog>
  );
}

/** «Не решена»: что сделано и дата повторного выезда — обязательно. */
export function NotSolvedDialog({ task, today, workdays, onDone, onCancel }: DialogProps) {
  const [date, setDate] = useState('');
  const busy = useBusy(task, true);
  const min = addDays(today, 1);
  const chips: Chip[] = [
    { label: 'Через 3 дня', value: addDays(today, 3) },
    { label: 'Через неделю', value: addDays(today, 7) },
    { label: 'Через 10 дней', value: addDays(today, 10) },
  ];
  return (
    <ConfirmDialog
      title="Проблема не решена"
      confirmLabel="Сохранить и назначить повторный выезд"
      textLabel="Что сделано и что должна исправить управляющая компания"
      textRequired
      textMinLength={5}
      textPlaceholder="например: выдано предписание, управляющая компания должна заменить стояк"
      canConfirm={date !== '' && date >= min && !isFull(busy, date)}
      onCancel={onCancel}
      onConfirm={async (note) => {
        await tasksApi.resolve(task.task_id, { solved: false, note, next_date: date });
        onDone(`Записано. Повторный выезд по адресу ${task.address} — ${dayNear(date, today)}. Заявка остаётся у вас.`);
      }}
      after={
        <DateField label="Дата повторного выезда (обязательно)" value={date} onChange={setDate} today={today} min={min} chips={chips} workdays={workdays} busy={busy} />
      }
    >
      <p className="tk-dialog-address">{task.address}</p>
      <p className="tk-line">Заявка остаётся у вас, пока проблема не будет решена: в назначенный день нужно приехать снова и проверить.</p>
    </ConfirmDialog>
  );
}

/** «Не успеваю»: заявка остаётся у инспектора, решает администратор. */
export function CantDialog({ task, onDone, onCancel }: Omit<DialogProps, 'workdays' | 'today'>) {
  return (
    <ConfirmDialog
      title="Не успеваю"
      confirmLabel="Сообщить администратору"
      textLabel="Напишите, почему не успеваете"
      textRequired
      textMinLength={5}
      onCancel={onCancel}
      onConfirm={async (text) => {
        await tasksApi.cant(task.task_id, text);
        onDone('Администратор увидит ваше сообщение. Заявка пока остаётся у вас.');
      }}
    >
      <p className="tk-dialog-address">{task.address}</p>
      <p className="tk-line">
        Заявка <b>остаётся у вас</b>. Администратор прочитает ваше сообщение и решит: передать её другому инспектору или оставить.
      </p>
    </ConfirmDialog>
  );
}
