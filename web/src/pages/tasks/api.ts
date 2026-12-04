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
export type Bucket = 'today' | 'tomorrow' | 'later';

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
export interface TaskCard extends Task {
  assignee: string | null;
  history: TaskEvent[];
  letters: TaskLetter[];
}

export interface Summary {
  today: string;
  weekday: string;
  role: string;
  demo: boolean;
  out_of_scope: number;
  /** только инспектору */
  mine?: number;
  /** только администратору */
  review?: number;
  open?: number;
}

export interface MyTasksResponse {
  today: string;
  groups: Record<Bucket, Task[]>;
  shown: number;
  total: number;
  me: {
    points: number;
    capacity: number;
    days: number;
    today_points: number;
    done_week: number;
    done_week_points: number;
    /** пока сервер не присылает; если появится — возьмём отсюда число заявок на сегодня */
    today_count?: number;
  };
  municipalities: string[];
  my_territories: string[];
  demo: boolean;
}
export interface MyTasksQuery {
  /** один округ или несколько через «;» */
  municipality?: string;
  severity?: number;
  due?: 'week' | '';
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

export type DoneResult = 'solved' | 'not_solved';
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
  start: (id: number) => call<TaskAnswer>('POST', `${BASE}/${id}/start`, undefined, {}),
  visited: (id: number) => call<TaskAnswer>('POST', `${BASE}/${id}/visited`, undefined, {}),
  done: (id: number, body: { result: DoneResult; result_text: string; effort_mark?: EffortMark }) =>
    call<TaskAnswer>('POST', `${BASE}/${id}/done`, undefined, body),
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
