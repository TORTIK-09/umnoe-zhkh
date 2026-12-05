// Спека 4: общие детали экранов «Заявки». Ими пользуются все четыре части, чтобы вкладки
// выглядели одинаково. Правила — раздел «Требования к интерфейсу» спеки: крупно, словами,
// цвет всегда с подписью, опасное — с подтверждением.
import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import type { ButtonHTMLAttributes, KeyboardEvent, ReactNode } from 'react';
import type { PortalUser } from '../../api';
import { plural } from '../../lib';
import { errorText } from './api';
import './tasks.css';

/** Что страница «Заявки» передаёт каждой вкладке. `onChanged` зовите после любого действия — обновятся счётчики. */
export interface TaskTabProps {
  user: PortalUser;
  /** «сегодня» системы, ГГГГ-ММ-ДД */
  today: string;
  onChanged: () => void;
}

// --- даты и числа словами ----------------------------------------------------

const MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
const WEEKDAYS = ['воскресенье', 'понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота'];

function parts(iso: string | null | undefined): Date | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? '');
  if (!m) return null;
  return new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
}

/** Дата словами: «17 ноября». С `year` — «17 ноября 2026». */
export function dayWords(iso: string | null | undefined, year = false): string {
  const d = parts(iso);
  if (!d) return '—';
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}${year ? ` ${d.getUTCFullYear()}` : ''}`;
}

/** День недели: «вторник». */
export function weekdayWords(iso: string | null | undefined): string {
  const d = parts(iso);
  return d ? WEEKDAYS[d.getUTCDay()] : '';
}

/** Дата через `n` дней от `iso`, в виде ГГГГ-ММ-ДД. */
export function addDays(iso: string, n: number): string {
  const d = parts(iso);
  if (!d) return iso;
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

/** На сколько дней `iso` позже `from` (отрицательное — раньше). */
export function daysBetween(from: string, iso: string): number {
  const a = parts(from);
  const b = parts(iso);
  return a && b ? Math.round((b.getTime() - a.getTime()) / 86400000) : 0;
}

/** Близкая дата словом: «сегодня», «завтра», «вчера»; остальные — «17 ноября». `today` — «сегодня» системы. */
export function dayNear(iso: string | null | undefined, today: string): string {
  if (!iso) return '—';
  const n = daysBetween(today, iso);
  return n === 0 ? 'сегодня' : n === 1 ? 'завтра' : n === -1 ? 'вчера' : dayWords(iso);
}

/** Полная подпись дня: «сегодня, 17 ноября, вторник». */
export function dayFull(iso: string, today: string): string {
  const near = dayNear(iso, today);
  const date = dayWords(iso);
  return `${near === date ? '' : `${near}, `}${date}, ${weekdayWords(iso)}`;
}

/** «5 заявок», «1 заявка», «2 заявки». */
export function countTasks(n: number): string {
  return `${n} ${plural(n, 'заявка', 'заявки', 'заявок')}`;
}

/** «6 дней», «1 день», «2 дня». */
export function countDays(n: number): string {
  return `${n} ${plural(n, 'день', 'дня', 'дней')}`;
}

// --- кнопка -------------------------------------------------------------------

type BigButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  /** primary — главное действие (одно в строке); secondary — обычное; danger — опасное; quiet — второстепенное, текстом */
  variant?: 'primary' | 'secondary' | 'danger' | 'quiet';
  children: ReactNode;
};

/** Большая кнопка: высота не меньше 44 px, всегда с подписью. */
export function BigButton({ variant = 'secondary', className, type, children, ...rest }: BigButtonProps) {
  return (
    <button type={type ?? 'button'} className={`tk-btn tk-btn-${variant}${className ? ` ${className}` : ''}`} {...rest}>
      {children}
    </button>
  );
}

// --- знаки ----------------------------------------------------------------------

const SEVERITY_WORDS: Record<number, string> = { 5: 'авария', 4: 'угроза людям', 3: 'серьёзно', 2: 'обычная', 1: 'мелочь' };

/** Серьёзность: цифра, слово и цвет вместе — «5 · авария». `name` — поле severity_name с сервера. */
export function SeverityBadge({ level, name }: { level: number; name?: string | null }) {
  const lv = Math.max(1, Math.min(5, Math.round(level) || 1));
  return (
    <span className={`tk-badge tk-sev tk-sev-${lv}`}>
      <span className="tk-visually-hidden">Серьёзность: </span>
      {lv} · {name || SEVERITY_WORDS[lv]}
    </span>
  );
}

const VOLUME_WORDS: Record<string, string> = { paper: 'бумаги', simple: 'небольшой', survey: 'средний', heavy: 'большой' };

/** Объём работы словами: «Объём работы: большой (5)». `kind` — поле class с сервера, `points` — число в скобках. */
export function PointsBadge({ points, kind }: { points: number; kind?: string | null }) {
  const word = (kind && VOLUME_WORDS[kind]) || (points <= 1 ? 'бумаги' : points <= 2 ? 'небольшой' : points <= 4 ? 'средний' : 'большой');
  return (
    <span className="tk-badge tk-badge-plain">
      Объём работы: {word} ({points})
    </span>
  );
}

/** Простая пометка словами: «Закреплена», «Возврат». tone: warn — жёлтая, alert — красная, ok — зелёная, info — спокойная. */
export function Mark({ tone = 'info', children }: { tone?: 'info' | 'warn' | 'alert' | 'ok'; children: ReactNode }) {
  return <span className={`tk-badge tk-mark tk-mark-${tone}`}>{children}</span>;
}

/** Бейдж статуса: просто текст с классом для оформления через CSS. */
export function StatusBadge({ text, className = '' }: { text: string; className?: string }) {
  return <span className={`status-badge ${className}`}>{text}</span>;
}

/** Срок словами: «осталось 6 дней», «сегодня последний день», «срок истёк 2 дня назад». */
export function daysLeftWords(days: number): string {
  if (days < 0) return `срок истёк ${countDays(-days)} назад`;
  if (days === 0) return 'сегодня последний день';
  return `${plural(days, 'остался', 'осталось', 'осталось')} ${countDays(days)}`;
}

/** Срок заявки словами и с подсветкой, когда он близко. `days` — поле days_left с сервера. */
export function DaysLeft({ days, prefix = 'До срока' }: { days: number | null | undefined; prefix?: string }) {
  if (days === null || days === undefined) return null;
  const tone = days < 0 ? 'alert' : days <= 3 ? 'warn' : 'info';
  return (
    <span className={`tk-badge tk-mark tk-mark-${tone}`}>
      {days > 0 ? `${prefix}: ${daysLeftWords(days)}` : capital(daysLeftWords(days))}
    </span>
  );
}

function capital(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

// --- сообщения ------------------------------------------------------------------

/** Пустой список: объясняет, почему пусто и что делать дальше. */
export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="tk-empty">
      <div className="tk-empty-title">{title}</div>
      {children && <div className="tk-empty-text">{children}</div>}
      {action && <div className="tk-empty-action">{action}</div>}
    </div>
  );
}

/** Строка «идёт загрузка» словами: <LoadingLine>Загружаем заявки…</LoadingLine>. */
export function LoadingLine({ children }: { children: ReactNode }) {
  return (
    <div className="tk-loading" role="status" aria-live="polite">
      {children}
    </div>
  );
}

/**
 * Сообщение: ok — «получилось», error — ошибка словами. `onClose` добавляет кнопку «Закрыть».
 * С `floating` сообщение висит внизу экрана поверх страницы — его видно, где бы ни стоял список.
 */
export function Notice({
  kind,
  children,
  onClose,
  action,
  floating,
  lead,
}: {
  /** свои первые слова вместо «Готово.» / «Не получилось.»; пустая строка — без них */
  lead?: string;
  kind: 'ok' | 'error';
  children: ReactNode;
  onClose?: () => void;
  action?: ReactNode;
  floating?: boolean;
}) {
  const box = (
    <div className={`tk-notice tk-notice-${kind}`} role={kind === 'error' ? 'alert' : 'status'}>
      <span className="tk-notice-text">
        <b>{lead ?? (kind === 'ok' ? 'Готово. ' : 'Не получилось. ')}</b>
        {children}
      </span>
      {action}
      {onClose && (
        <BigButton variant="quiet" onClick={onClose}>
          Закрыть
        </BigButton>
      )}
    </div>
  );
  return floating ? createPortal(<div className="tk tk-floating">{box}</div>, document.body) : box;
}

/**
 * Памятка «Что здесь делать»: три-четыре короткие строки, сворачивается.
 * `id` — своё имя для каждой вкладки: по нему запоминается, свёрнута ли памятка.
 */
/** `startClosed` — памятка свёрнута, пока человек сам её не откроет (экран, где важнее список). */
export function Hint({ id, title = 'Что здесь делать', lines, startClosed = false }: { id: string; title?: string; lines: ReactNode[]; startClosed?: boolean }) {
  const key = `domovoy-tasks-hint:${id}`;
  const [open, setOpen] = useState<boolean>(() => {
    try {
      const saved = window.localStorage.getItem(key);
      // на телефоне памятка по умолчанию свёрнута: иначе она занимает весь первый экран
      const phone = window.matchMedia('(max-width: 720px)').matches;
      return saved ? saved !== 'closed' : !(startClosed || phone);
    } catch {
      return !startClosed;
    }
  });
  const bodyId = useId();
  const toggle = () => {
    const next = !open;
    setOpen(next);
    try {
      window.localStorage.setItem(key, next ? 'open' : 'closed');
    } catch {
      /* память браузера недоступна — памятка просто не запомнит состояние */
    }
  };
  return (
    <section className={`tk-hint${open ? '' : ' closed'}`}>
      <div className="tk-hint-head">
        <span className="tk-hint-title">{title}</span>
        <BigButton variant="quiet" onClick={toggle} aria-expanded={open} aria-controls={bodyId}>
          {open ? 'Свернуть памятку' : 'Показать памятку'}
        </BigButton>
      </div>
      {open && (
        <ol id={bodyId} className="tk-hint-list">
          {lines.map((l, i) => (
            <li key={i}>{l}</li>
          ))}
        </ol>
      )}
    </section>
  );
}

// --- окна -----------------------------------------------------------------------

const FOCUSABLE = 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Окно поверх страницы. Закрывается кнопкой и клавишей Escape (щелчок мимо окна его не закрывает —
 * чтобы случайно не потерять набранный текст), Tab ходит только по окну,
 * после закрытия фокус возвращается туда, где был. `footer` — ряд кнопок внизу.
 */
export function Dialog({
  title,
  onClose,
  children,
  footer,
  wide,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const el = box.current;
    const first = el?.querySelector<HTMLElement>('[data-autofocus]') ?? el?.querySelector<HTMLElement>('input, textarea, select') ?? el;
    first?.focus();
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = prevOverflow;
      before?.focus?.();
    };
  }, []);

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Escape') {
      e.stopPropagation();
      closeRef.current();
      return;
    }
    if (e.key !== 'Tab' || !box.current) return;
    const items = Array.from(box.current.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((n) => n.offsetParent !== null);
    if (!items.length) {
      e.preventDefault();
      return;
    }
    const first = items[0];
    const last = items[items.length - 1];
    const cur = document.activeElement;
    if (e.shiftKey && (cur === first || cur === box.current)) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && cur === last) {
      e.preventDefault();
      first.focus();
    }
  };

  return createPortal(
    <div className="tk-overlay">
      <div
        ref={box}
        className={`tk tk-dialog${wide ? ' wide' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        onKeyDown={onKeyDown}
      >
        <div className="tk-dialog-head">
          <h2 id={titleId}>{title}</h2>
          <BigButton variant="quiet" onClick={onClose}>
            Закрыть окно
          </BigButton>
        </div>
        <div className="tk-dialog-body">{children}</div>
        {footer && <div className="tk-dialog-foot">{footer}</div>}
      </div>
    </div>,
    document.body,
  );
}

/**
 * Окно подтверждения. В `children` — что именно произойдёт. Если задан `textLabel`, появляется
 * поле для текста (причина, комментарий); с `textRequired` кнопка подтверждения не нажимается,
 * пока текст не введён. `onConfirm` может вернуть обещание: пока оно выполняется, окно ждёт,
 * а ошибку сервера показывает словами прямо в окне. Закрывать окно после успеха — дело вызывающего.
 */
export function ConfirmDialog({
  title,
  children,
  confirmLabel,
  cancelLabel = 'Отмена',
  danger,
  textLabel,
  textRequired,
  textMinLength = 3,
  textPlaceholder,
  canConfirm = true,
  wide,
  after,
  onConfirm,
  onCancel,
}: {
  /** что показать под полем для текста (например, поле даты) */
  after?: ReactNode;
  title: string;
  children?: ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  /** опасное действие — кнопка подтверждения красная */
  danger?: boolean;
  textLabel?: string;
  textRequired?: boolean;
  textMinLength?: number;
  textPlaceholder?: string;
  /** дополнительное условие, без которого подтвердить нельзя (например, не выбран вариант) */
  canConfirm?: boolean;
  wide?: boolean;
  onConfirm: (text: string) => void | Promise<void>;
  onCancel: () => void;
}) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  useEffect(
    () => () => {
      alive.current = false;
    },
    [],
  );
  const fieldId = useId();
  const textOk = !textLabel || !textRequired || text.trim().length >= textMinLength;
  const ready = textOk && canConfirm && !busy;

  const submit = async () => {
    if (!ready) return;
    setBusy(true);
    setError(null);
    try {
      await onConfirm(text.trim());
    } catch (e) {
      if (alive.current) setError(errorText(e));
    } finally {
      if (alive.current) setBusy(false);
    }
  };

  return (
    <Dialog
      title={title}
      onClose={busy ? () => {} : onCancel}
      wide={wide}
      footer={
        <>
          <BigButton variant={danger ? 'danger' : 'primary'} disabled={!ready} onClick={submit}>
            {busy ? 'Выполняем…' : confirmLabel}
          </BigButton>
          <BigButton onClick={onCancel} disabled={busy} data-autofocus={textLabel ? undefined : true}>
            {cancelLabel}
          </BigButton>
        </>
      }
    >
      {children}
      {textLabel && (
        <div className="tk-field">
          <label htmlFor={fieldId}>
            {textLabel}
            {textRequired ? ' (обязательно)' : ' (необязательно)'}
          </label>
          <textarea
            id={fieldId}
            rows={3}
            value={text}
            placeholder={textPlaceholder}
            onChange={(e) => setText(e.target.value)}
            aria-required={textRequired || undefined}
          />
          {textRequired && !textOk && <div className="tk-field-note">Пока текст не введён, кнопка «{confirmLabel}» не нажимается.</div>}
        </div>
      )}
      {after}
      {error && (
        <div className="tk-notice tk-notice-error" role="alert">
          <span className="tk-notice-text">
            <b>Не получилось. </b>
            {error}
          </span>
        </div>
      )}
    </Dialog>
  );
}
