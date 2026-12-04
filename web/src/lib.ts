// Даты, форматирование, единая шкала риска и словари подписей.
import type { Scope, Status } from './api';

const DAY = 86400000;
export function parseDate(d: string): number {
  return Date.parse(`${d.slice(0, 10)}T00:00:00Z`);
}
export function isoDate(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}
export function addDays(d: string, n: number): string {
  const t = parseDate(d);
  return Number.isNaN(t) ? d : isoDate(t + n * DAY);
}
export function daysBetween(a: string, b: string): number {
  const x = parseDate(a);
  const y = parseDate(b);
  return Number.isNaN(x) || Number.isNaN(y) ? 0 : Math.round((y - x) / DAY);
}
export function clampDate(d: string, min: string, max: string): string {
  return d < min ? min : d > max ? max : d;
}

const MONTHS_GEN = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
const MONTHS_SHORT = ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
const WEEKDAYS = ['воскресенье', 'понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота'];

/** «12 марта 2026» */
export function fmtDateLong(d: string | null | undefined): string {
  if (!d) return '—';
  const t = parseDate(d);
  if (Number.isNaN(t)) return String(d);
  const x = new Date(t);
  return `${x.getUTCDate()} ${MONTHS_GEN[x.getUTCMonth()]} ${x.getUTCFullYear()}`;
}
/** «12.03.26» */
export function fmtDate(d: string | null | undefined): string {
  if (!d) return '—';
  const t = parseDate(d);
  if (Number.isNaN(t)) return String(d);
  const x = new Date(t);
  const p = (n: number) => String(n).padStart(2, '0');
  return `${p(x.getUTCDate())}.${p(x.getUTCMonth() + 1)}.${String(x.getUTCFullYear()).slice(2)}`;
}
/** «12 мар» */
export function fmtDayMonth(d: string | null | undefined): string {
  if (!d) return '—';
  const t = parseDate(d);
  if (Number.isNaN(t)) return String(d);
  const x = new Date(t);
  const mon = MONTHS_SHORT[x.getUTCMonth()];
  return `${x.getUTCDate()} ${mon === 'май' ? 'мая' : mon}`;
}
/** «мар 26» — для осей; принимает и «2026-03». */
export function fmtMonth(d: string | null | undefined): string {
  if (!d) return '—';
  const m = /^(\d{4})-(\d{2})/.exec(d);
  if (!m) return String(d);
  return `${MONTHS_SHORT[Number(m[2]) - 1] ?? m[2]} ${m[1].slice(2)}`;
}
export function weekday(d: string): string {
  const t = parseDate(d);
  return Number.isNaN(t) ? '' : WEEKDAYS[new Date(t).getUTCDay()];
}
export function fmtDateTime(s: string | null | undefined): string {
  if (!s) return '—';
  const time = /T(\d{2}:\d{2})/.exec(s) ?? / (\d{2}:\d{2})/.exec(s);
  return time && time[1] !== '00:00' ? `${fmtDate(s)} ${time[1]}` : fmtDate(s);
}

export function isNum(v: unknown): v is number {
  return typeof v === 'number' && Number.isFinite(v);
}
/** Число с запятой; «—» для пустого. */
export function fmtNum(v: unknown, digits = 0): string {
  if (!isNum(v)) return '—';
  return v.toFixed(digits).replace('.', ',').replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
}
/** Сколько знаков после запятой нужно числу (не больше max): 18.5 → 1, 51.25 → 2, 20 → 0. */
export function decimals(v: number, max = 2): number {
  for (let d = 0; d < max; d++) if (Math.abs(v - Number(v.toFixed(d))) < 1e-9) return d;
  return max;
}
/** Среднее по нескольким прогонам: дробную часть показываем как есть, без округления до целого. */
export function fmtAvg(v: unknown, max = 2): string {
  return isNum(v) ? fmtNum(v, decimals(v, max)) : '—';
}
export function fmtPct(v: unknown, digits = 0): string {
  if (!isNum(v)) return '—';
  return `${(v * 100).toFixed(digits).replace('.', ',')} %`;
}
export function fmtSigned(v: unknown, digits = 0): string {
  if (!isNum(v)) return '—';
  const r = Number(v.toFixed(digits));
  if (r === 0) return '0';
  return `${r > 0 ? '+' : '−'}${Math.abs(r).toFixed(digits).replace('.', ',')}`;
}
export function plural(n: number, one: string, few: string, many: string): string {
  const a = Math.abs(Math.round(n)) % 100;
  const b = a % 10;
  if (a > 10 && a < 20) return many;
  if (b > 1 && b < 5) return few;
  if (b === 1) return one;
  return many;
}
/** Тексты с сервера: десятичная точка в числах → запятая («при норме 0.5» → «при норме 0,5»). */
export function ruText(s: string | null | undefined): string {
  return typeof s === 'string' ? s.replace(/(\d)\.(\d)/g, '$1,$2') : '';
}
/** Причина без повтора темы в начале («Кровля: 3 инцидента…» рядом с меткой «Кровля»). */
export function reasonText(reason: string | null | undefined, topicName: string | null | undefined): string {
  let r = ruText(reason);
  if (topicName && r.toLowerCase().startsWith(`${topicName.toLowerCase()}: `)) {
    r = r.slice(topicName.length + 2);
    r = r.charAt(0).toUpperCase() + r.slice(1);
  }
  return r;
}
export function arr<T>(v: T[] | null | undefined): T[] {
  return Array.isArray(v) ? v : [];
}

// --- шкала риска: спокойный → янтарный → красный -------------------------

export type Theme = 'light' | 'dark';

export function searchTerms(value: string): string[] {
  return value.toLocaleLowerCase('ru').replace(/ё/g, 'е').match(/[\p{L}\p{N}]+/gu) ?? [];
}
export const STATUSES: Status[] = ['норма', 'наблюдение', 'риск', 'системная'];
const STATUS_ALIASES: Record<string, Status> = {
  норма: 'норма',
  norm: 'норма',
  normal: 'норма',
  ok: 'норма',
  наблюдение: 'наблюдение',
  watch: 'наблюдение',
  observe: 'наблюдение',
  риск: 'риск',
  risk: 'риск',
  системная: 'системная',
  'системная проблема': 'системная',
  systemic: 'системная',
  system: 'системная',
};
export function normStatus(s: unknown): Status | null {
  return typeof s === 'string' ? (STATUS_ALIASES[s.trim().toLowerCase()] ?? null) : null;
}
export const STATUS_COLOR: Record<Theme, Record<Status, string>> = {
  light: { норма: '#7fa3a0', наблюдение: '#cfa62a', риск: '#dc6a22', системная: '#b3202c' },
  dark: { норма: '#5d8a88', наблюдение: '#d3ad3a', риск: '#e8842f', системная: '#cf2f3a' },
};
const RAMP: Record<Theme, [number, string][]> = {
  light: [
    [0, '#b9c9c6'],
    [14, '#7fa3a0'],
    [32, '#cfa62a'],
    [57, '#dc6a22'],
    [84, '#b3202c'],
    [100, '#8e1622'],
  ],
  dark: [
    [0, '#3b5152'],
    [14, '#5d8a88'],
    [32, '#d3ad3a'],
    [57, '#e8842f'],
    [84, '#cf2f3a'],
    [100, '#e2454e'],
  ],
};
function hexRgb(h: string): [number, number, number] {
  const n = parseInt(h.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
export function riskColor(risk: unknown, theme: Theme): string {
  const stops = RAMP[theme];
  const v = isNum(risk) ? Math.max(0, Math.min(100, risk)) : 0;
  for (let i = 1; i < stops.length; i++) {
    if (v <= stops[i][0]) {
      const [a, ca] = stops[i - 1];
      const [b, cb] = stops[i];
      const f = (v - a) / (b - a || 1);
      const x = hexRgb(ca);
      const y = hexRgb(cb);
      const c = x.map((q, k) => Math.round(q + (y[k] - q) * f));
      return `rgb(${c[0]},${c[1]},${c[2]})`;
    }
  }
  return stops[stops.length - 1][1];
}
export function statusOfRisk(risk: unknown): Status {
  const p = (isNum(risk) ? risk : 0) / 100;
  return p < 0.2 ? 'норма' : p < 0.45 ? 'наблюдение' : p < 0.7 ? 'риск' : 'системная';
}

export const SCOPE_LABEL: Record<string, string> = {
  apartment: 'квартира',
  entrance: 'подъезд',
  house: 'дом',
  network: 'сеть',
  uk: 'УК',
};
export function scopeLabel(s: Scope | string | null | undefined): string {
  if (!s) return '—';
  return SCOPE_LABEL[s] ?? String(s);
}
export const SCOPE_HINT: Record<string, string> = {
  apartment: 'Жалобы из одной квартиры или стояка — дом почти не при чём',
  entrance: 'Проблема в пределах одного подъезда',
  house: 'Жалуются из разных квартир, устойчиво — искать в доме',
  network: 'Одновременно несколько домов одного узла — причина в сети, не в доме',
};

const CHANNEL_LABEL: Record<string, string> = {
  portal: 'Портал',
  dispatch: 'Диспетчерская',
  dispatcher: 'Диспетчерская',
  email: 'Электронная почта',
  social: 'Соцсети',
  uk_journal: 'Журнал УК',
  uk: 'Журнал УК',
  journal: 'Журнал УК',
};
export function channelLabel(c: string | null | undefined): string {
  if (!c) return '—';
  return CHANNEL_LABEL[c] ?? c;
}
export const KNOWN_CHANNELS = ['portal', 'dispatch', 'email', 'social', 'uk_journal'];

export const RESULT_LABEL: Record<string, string> = {
  confirmed: 'подтвердилось',
  partial: 'частично',
  rejected: 'не подтвердилось',
};
export const SOURCE_LABEL: Record<string, string> = {
  user: 'отмечено вручную',
  virtual: 'виртуальный инспектор',
};
/** «heat:ТП-004:2025-11-27» → «теплосеть, узел ТП-004, с 27 ноя» */
export function netLabel(netId: string | number | null | undefined): string {
  if (netId === null || netId === undefined || netId === '') return '';
  const [kind, node, since] = String(netId).split(':');
  if (!node) return `авария № ${netId}`;
  const parts = [NET_KIND_LABEL[kind] ?? kind, `узел ${node}`];
  if (since && /^\d{4}-\d{2}-\d{2}/.test(since)) parts.push(`с ${fmtDayMonth(since)}`);
  return parts.join(', ');
}
export const NET_KIND_LABEL: Record<string, string> = { heat: 'теплосеть', water: 'водопровод' };
