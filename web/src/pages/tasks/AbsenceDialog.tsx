// Отсутствие инспектора со сроком: уважительная причина или больничный. Сервер — POST /real/inspectors/{id}/absence.
import { useEffect, useState } from 'react';
import { ConfirmDialog, addDays, countTasks, dayWords } from './kit';
import { loadApi } from './loadApi';
import type { AbsenceKind, AbsenceResult, InspectorLoad } from './loadApi';

const KINDS: { value: AbsenceKind; label: string; hint: string }[] = [
  { value: 'valid', label: 'Уважительная причина', hint: 'Отгул, вызов в суд, семейные обстоятельства, учёба' },
  { value: 'sick', label: 'Больничный', hint: 'Лист нетрудоспособности' },
];

/** «Какие заявки»: число выездов словами. */
function visitsWord(n: number): string {
  const d = n % 10;
  const h = n % 100;
  if (d === 1 && h !== 11) return `${n} выезд`;
  if (d >= 2 && d <= 4 && (h < 12 || h > 14)) return `${n} выезда`;
  return `${n} выездов`;
}

export function AbsenceDialog({
  insp,
  today,
  onDone,
  onCancel,
}: {
  insp: InspectorLoad;
  today: string;
  onDone: (res: AbsenceResult) => void;
  onCancel: () => void;
}) {
  const [kind, setKind] = useState<AbsenceKind | null>(null);
  const [from, setFrom] = useState(today);
  const [until, setUntil] = useState('');
  const [look, setLook] = useState<AbsenceResult | null>(null);
  const datesOk = from !== '' && until !== '' && from >= today && until >= from;

  // что произойдёт с выездами на эти дни — сервер считает без записи
  useEffect(() => {
    setLook(null);
    if (!datesOk) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      loadApi
        .absence(insp.user_id, { kind: kind ?? 'valid', date_from: from, date_until: until, reason: '', dry_run: true })
        .then((r) => {
          if (alive) setLook(r);
        })
        .catch(() => undefined);
    }, 250);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [insp.user_id, kind, from, until, datesOk]);

  return (
    <ConfirmDialog
      title={`Отметить отсутствие: ${insp.name}`}
      confirmLabel="Отметить отсутствие"
      textLabel="Причина"
      textRequired
      textMinLength={3}
      canConfirm={kind !== null && datesOk}
      onCancel={onCancel}
      onConfirm={async (reason) => {
        if (!kind) return;
        onDone(await loadApi.absence(insp.user_id, { kind, date_from: from, date_until: until, reason }));
      }}
    >
      <fieldset className="tk-fieldset">
        <legend>Вид отсутствия (выберите одно)</legend>
        <div className="tk-radio-cards">
          {KINDS.map((k) => (
            <label key={k.value} className={`tk-radio-card${kind === k.value ? ' on' : ''}`}>
              <input type="radio" name="tk-absence-kind" checked={kind === k.value} onChange={() => setKind(k.value)} />
              <span>
                <b>{k.label}</b>
                <span className="tk-radio-text">{k.hint}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <div className="tk-absence-dates">
        <label className="tk-select tk-select-block">
          <span>Первый день отсутствия</span>
          <input type="date" value={from} min={today} max={addDays(today, 365)} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label className="tk-select tk-select-block">
          <span>Последний день отсутствия</span>
          <input type="date" value={until} min={from || today} max={addDays(today, 365)} onChange={(e) => setUntil(e.target.value)} />
        </label>
      </div>
      {until === '' ? (
        <p className="tk-field-note">Укажите, по какой день инспектор отсутствует</p>
      ) : !datesOk ? (
        <p className="tk-field-note tk-date-bad">Последний день не может быть раньше первого, а первый — в прошлом</p>
      ) : null}

      <div className="tk-memo" role="note">
        <b>Памятка</b>
        <ul>
          <li>
            Новые заявки на эти дни к инспектору приходить не будут — система разделит их между остальными.
            {look && look.others === 0 ? ' Сейчас на месте нет других инспекторов: новые заявки будут ждать на рассмотрении.' : ''}
          </li>
          <li>
            Заявки, которые у него уже есть{insp.tasks > 0 ? <> (<b>{countTasks(insp.tasks)}</b>)</> : ''}, <b>останутся за ним</b>. Проверьте их после
            отметки: срочные и те, у которых срок выйдет до его возвращения, передайте другому инспектору.
          </li>
          <li>
            {look === null ? (
              'Выезды, назначенные на дни отсутствия, будут отменены: заявка вернётся в «У инспектора» с причиной в истории.'
            ) : look.cancelled.length === 0 ? (
              'Выездов на эти дни у инспектора нет — отменять нечего.'
            ) : (
              <>
                Будет отменено <b>{visitsWord(look.cancelled.length)}</b> — заявки вернутся в «У инспектора» с причиной в истории, дату выезда назначат
                заново:
                <span className="tk-memo-list">
                  {look.cancelled.slice(0, 6).map((c) => (
                    <span key={c.task_id}>
                      {dayWords(c.date)} — {c.address ?? `заявка № ${c.task_id}`}
                      {c.repeat ? ' (повторный)' : ''}
                    </span>
                  ))}
                  {look.cancelled.length > 6 && <span>и ещё {look.cancelled.length - 6}</span>}
                </span>
              </>
            )}
          </li>
        </ul>
      </div>
    </ConfirmDialog>
  );
}

/** Строка для сообщения после отметки. */
export function absenceSummary(name: string, res: AbsenceResult): string {
  const period = res.from === res.until ? dayWords(res.from) : `с ${dayWords(res.from)} по ${dayWords(res.until)}`;
  return (
    `${name}: ${res.kind_name.toLowerCase()} ${period}. ` +
    (res.cancelled.length > 0 ? `Отменено: ${visitsWord(res.cancelled.length)}. ` : '') +
    (res.left > 0 ? `За инспектором остаётся ${countTasks(res.left)} — проверьте их.` : 'Открытых заявок у него нет.')
  );
}
