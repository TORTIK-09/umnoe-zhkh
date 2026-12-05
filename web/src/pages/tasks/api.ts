// Спека 4, часть 1: клиент API заявок инспектора (список инспектора и «На рассмотрении»).
// Запросы идут через общий request из web/src/api.ts (вход, город, время ожидания — оттуда).
// Части 2–4 заводят свои файлы (lettersApi.ts, redirectApi.ts, loadApi.ts) и берут отсюда `call`.
import { ApiError, request } from '../../api';

type Params = Record<string, string | number | boolean | null | undefined>;

/**
 * Запрос к серверу. Текст ошибки — ровно тот, что прислал сервер в `detail`
 * («Напишите причину отклонения»), без служебных приставок: его можно показывать человеку как есть.
 */
export async function call<T>(method: 'GET' | 'POST', path: string, params?: Params, body?: unknown): Promise<T> {
  try {
    return await request<T>(method, path, params, body);
  } catch (e) {
    if (e instanceof ApiError && e.detail) throw new ApiError(e.detail, e.status, e.detail);
    throw e;
  }
}

/** Текст ошибки для показа человеку. */
export function errorText(e: unknown): string {
  return e instanceof Error && e.message ? e.message : 'Не получилось выполнить действие. Попробуйте ещё раз.';
}

// --- типы -------------------------------------------------------------------

/** Вид работы по заявке — от него зависит объём. */
export type TaskClass = 'paper' | 'simple' | 'survey' | 'heavy';
export type Reply = 'none' | 'accepted' | 'solved' | 'not_solved';
/** Для новой заявки — совет системы, когда её взять; для взятой — выезд сегодня ('today') или в другой день ('scheduled'). */
export type Bucket = 'today' | 'tomorrow' | 'later' | 'scheduled';
/** Что инспектору делать дальше: взять в работу → отметить итог выезда. */
export type NextStep = 'take' | 'resolve';

export interface Norm {
  key: string;
  /** срок словами: «немедленно», «за 1 сутки» */
  label: string;
  /** что именно устранить: «короткое замыкание» */
  what: string;
  /** документ-источник */
  source: string;
}

/** Заявка в списке. Для показа берите поля `*_name`: в них готовые слова. */
export interface Task {
  task_id: number;
  appeal_id: number;
  house_id: number | null;
  address: string;
  municipality: string | null;
  group: string | null;
  group_name: string;
  channel: string | null;
  status: string;
  status_name: string;
  /** нейросеть не согласна с правилами: что именно не сошлось (только «На рассмотрении») */
  check_note?: string | null;
  severity: number;
  severity_name: string;
  /** была авария, но прошло больше трёх дней — стоит проверить, актуально ли */
  stale: boolean;
  evidence: string | null;
  norm: Norm | null;
  points: number;
  class: TaskClass | null;
  class_name: string;
  returned: boolean;
  self_answer: boolean;
  out_of_scope: boolean;
  created_at: string;
  answer_until: string | null;
  /** только «На рассмотрении»: рабочих дней до конца срока ответа; −1 — срок истёк */
  workdays_left: number | null;
  promoted_at: string | null;
  due_at: string | null;
  days_left: number | null;
  visit_due: string | null;
  visited_at: string | null;
  visit_late: boolean;
  uk_name: string | null;
  excerpt: string;
  cant_comment: string | null;
  cant_at: string | null;
  result: string | null;
  result_text: string | null;
  close_reason: string | null;
  /** район большого города; null — не указан */
  district: string | null;
  /** дата назначенного выезда, ГГГГ-ММ-ДД */
  visit_planned: string | null;
  /** номер выезда: 0 — ещё не брали в работу, 1 — первый, 2 и больше — повторный */
  visit_no: number;
  repeat: boolean;
  /** повторный выезд: инспектор уже был, проблема не решена — едет проверять снова */
  repeat_visit: boolean;
  /** повторное обращение: заявку по этому дому и теме уже закрывали, а жалоба пришла снова */
  repeat_appeal: boolean;
  /** «Неизвестно»: в день выезда инспектор не отметил итог */
  unknown: boolean;
  unknown_text: string | null;
  /** дату выезда можно менять не позже чем за два дня до него */
  can_reschedule: boolean;
  /** на сколько дней прошла дата выезда; 0 — не прошла */
  visit_overdue_days: number;
  next_step: NextStep | null;
  /** что записано по итогам прошлого выезда */
  last_note: string | null;
  // есть в списке инспектора
  bucket?: Bucket;
  pinned?: boolean;
  why?: string | null;
  position?: number;
  // есть в «На рассмотрении» и в карточке
  reply_mun?: Reply;
  reply_uk?: Reply;
  reply_mun_name?: string;
  reply_uk_name?: string;
}

export interface TaskEvent {
  day: string;
  kind: string;
  name: string;
  who: string;
  to: string | null;
  reason: string | null;
}
export interface TaskLetter {
  to_kind: string;
  to_name: string;
  sent_at: string | null;
  answer_until: string | null;
  reply: string | null;
  reply_name: string | null;
  reply_at: string | null;
}
/** Карточка заявки: полный текст в `excerpt`, история и письма. */
export interface TaskVisit {
  no: number;
  planned_for: string | null;
  arrived_at: string | null;
  outcome: 'solved' | 'not_solved' | 'unknown' | 'missed' | null;
  outcome_name: string | null;
  note: string | null;
}
export interface TaskCard extends Task {
  assignee: string | null;
  visits: TaskVisit[];
  history: TaskEvent[];
  letters: TaskLetter[];
}

export interface Summary {
  /** расхождения правил и нейросети, ждущие решения (только администратору) */
  checks?: number;
  today: string;
  weekday: string;
  role: string;
  demo: boolean;
  out_of_scope: number;
  /** только инспектору */
  mine?: number;
  visits_today?: number;
  /** только администратору */
  review?: number;
  open?: number;
}

export type MySection = 'unknown' | 'visits_first' | 'visits_repeat' | 'new' | 'scheduled';
export interface MyTasksResponse {
  today: string;
  /** выезды на сегодня (первые и повторные), новые заявки, выезды на другие дни */
  sections: Record<MySection, Task[]>;
  shown: number;
  total: number;
  /** числа по всем заявкам инспектора — от отбора не зависят */
  me: {
    points: number;
    capacity: number;
    days: number;
    visits_today: number;
    new: number;
    /** заявок «Неизвестно»: день выезда прошёл без отметки */
    unknown: number;
    /** не больше стольких выездов в один день */
    visits_per_day: number;
    scheduled: number;
    done_week: number;
    done_week_points: number;
  };
  municipalities: string[];
  districts: string[];
  my_territories: string[];
  my_districts: string[];
  demo: boolean;
}
export interface MyTasksQuery {
  /** один округ или несколько через «;» */
  municipality?: string;
  /** один район или несколько через «;» */
  district?: string;
  severity?: number;
  due?: 'week' | '';
}

export interface CalendarDay {
  date: string;
  /** false — выходной или праздник */
  workday: boolean;
  first: Task[];
  repeat: Task[];
}
export interface CalendarResponse {
  today: string;
  days: CalendarDay[];
  new_without_date: number;
  /** вид календаря, выбранный инспектором: сетка или список */
  view: 'grid' | 'list';
}

export interface ReviewResponse {
  today: string;
  total: number;
  items: Task[];
  all_ids: number[];
  counts: { review: number; urgent: number; returned: number; out_of_scope: number; shown_urgent: number; shown_returned: number };
  municipalities: string[];
  channels: string[];
  demo: boolean;
}
export interface ReviewQuery {
  municipality?: string;
  severity?: number;
  reply_mun?: Reply | '';
  reply_uk?: Reply | '';
  channel?: string;
  q?: string;
  limit?: number;
  offset?: number;
}

export interface PromoteRow {
  user_id: number;
  name: string;
  tasks: number;
  points: number;
  load_before: number;
  load_after: number;
  capacity: number;
  days_before: number;
  days_after: number;
}
export interface PromoteResult {
  ok: boolean;
  dry_run: boolean;
  promoted: number;
  by_inspector: PromoteRow[];
}

export type EffortMark = 'easier' | 'as_rated' | 'harder';
export type WithdrawBy = 'applicant' | 'uk' | 'municipality';

interface TaskAnswer {
  ok: boolean;
  task: Task;
}
interface CountAnswer {
  ok: boolean;
  n: number;
}

// --- запросы ----------------------------------------------------------------

const BASE = '/real/tasks';

export const tasksApi = {
  /** Счётчики для вкладок и «сегодня» системы. */
  summary: () => call<Summary>('GET', `${BASE}/summary`),

  // инспектор
  my: (q: MyTasksQuery = {}) => call<MyTasksResponse>('GET', `${BASE}/my`, { ...q, severity: q.severity || undefined }),
  /** «Взять в работу»: дата выезда обязательна. */
  start: (id: number, visitDate: string) => call<TaskAnswer>('POST', `${BASE}/${id}/start`, undefined, { visit_date: visitDate }),
  /** Перенести дату выезда — не позже чем за два дня до него. */
  reschedule: (id: number, visitDate: string) => call<TaskAnswer>('POST', `${BASE}/${id}/reschedule`, undefined, { visit_date: visitDate }),
  /** Из «Неизвестно»: выезда не было — причина и новая дата. */
  noVisit: (id: number, reason: string, visitDate: string) => call<TaskAnswer>('POST', `${BASE}/${id}/no-visit`, undefined, { reason, visit_date: visitDate }),
  /** Сколько выездов уже назначено на каждый день; taskId — заявка, которую переносим (её саму не считаем). */
  busyDays: (taskId?: number) => call<{ today: string; limit: number; days: Record<string, number> }>('GET', `${BASE}/my/busy-days`, { task_id: taskId }),
  /** Итог выезда. Не решено — нужны текст и дата повторного выезда. */
  resolve: (id: number, body: { solved: boolean; note: string; next_date?: string; effort_mark?: EffortMark }) =>
    call<TaskAnswer>('POST', `${BASE}/${id}/resolve`, undefined, body),
  calendar: (days = 14) => call<CalendarResponse>('GET', `${BASE}/my/calendar`, { days }),
  setCalendarView: (view: 'grid' | 'list') => call<{ ok: boolean; view: 'grid' | 'list' }>('POST', `${BASE}/my/calendar/view`, undefined, { view }),
  cant: (id: number, comment: string) => call<TaskAnswer>('POST', `${BASE}/${id}/cant`, undefined, { comment }),

  // администратор
  review: (q: ReviewQuery = {}) => call<ReviewResponse>('GET', `${BASE}/review`, { ...q, severity: q.severity || undefined }),
  promote: (ids: number[], dryRun: boolean) =>
    call<PromoteResult>('POST', `${BASE}/promote`, undefined, { ids, dry_run: dryRun }),
  withdraw: (ids: number[], by: WithdrawBy) => call<CountAnswer>('POST', `${BASE}/withdraw`, undefined, { ids, by }),
  reject: (ids: number[], reason: string) => call<CountAnswer>('POST', `${BASE}/reject`, undefined, { ids, reason }),

  // общее
  card: (id: number) => call<TaskCard>('GET', `${BASE}/${id}`),
  /** Только главный администратор и только в режиме показа. */
  nextDay: () => call<{ ok: boolean; today: string }>('POST', `${BASE}/demo/next-day`, undefined, {}),
};
