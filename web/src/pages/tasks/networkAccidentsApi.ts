// Клиент API для сетевых аварий (Network Accidents)
// Спека: отдельная страница для админа/администратора с двумя списками: Текущие аварии и История

import { ApiError, request } from '../../api';

type Params = Record<string, string | number | boolean | null | undefined>;

/**
 * Запрос к серверу. Текст ошибки — ровно тот, что прислал сервер в `detail`.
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

export type AccidentStatus = 'active' | 'history' | 'all';

export interface StreetRange {
  from: string;
  to?: string;
}

export interface NetworkAccident {
  net_accident_id: number;
  title: string;
  streets: StreetRange[];
  date_from: string;
  date_to: string | null;
  unknown_end: boolean;
  reason: string | null;
  created_at: string;
  created_by: number;
  creator_name: string | null;
  closed_at: string | null;
  closed_by: number | null;
  close_reason: string | null;
  tasks_count: number;
}

export interface NetworkAccidentListResponse {
  today: string;
  items: NetworkAccident[];
}

export interface CreateAccidentRequest {
  title: string;
  streets: StreetRange[];
  date_from: string;
  date_to?: string | null;
  unknown_end?: boolean;
  reason?: string;
}

export interface CreateAccidentResponse {
  ok: boolean;
  net_accident_id: number;
}

export interface CloseAccidentRequest {
  close_reason?: string;
}

export interface CloseAccidentResponse {
  ok: boolean;
}

export interface NetworkAccidentTask {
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
  stale: boolean;
  evidence: string | null;
  points: number;
  class: string | null;
  class_name: string;
  returned: boolean;
  self_answer: boolean;
  out_of_scope: boolean;
  created_at: string;
  answer_until: string | null;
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
  district: string | null;
  visit_planned: string | null;
  visit_no: number;
  repeat: boolean;
  arrived: boolean;
  visit_overdue_days: number;
  next_step: string | null;
  last_note: string | null;
  matched_at?: string;
  matched_by?: 'auto' | 'manual';
}

export interface AccidentTasksResponse {
  today: string;
  accident: NetworkAccident;
  items: NetworkAccidentTask[];
}

export interface MatchTasksRequest {
  task_ids: number[];
}

export interface MatchTasksResponse {
  ok: boolean;
  matched: number;
}

export interface TemplateResponse {
  ok: boolean;
  template: string;
  task_id: number;
  has_email: boolean;
}

export interface AutoReplyRequest {
  task_ids: number[];
}

export interface AutoReplyResponse {
  ok: boolean;
  sent: number;
  no_email: number;
  errors: string[];
}

export interface MarkDoneRequest {
  task_ids: number[];
}

export interface MarkDoneResponse {
  ok: boolean;
  closed: number;
}

// --- запросы ----------------------------------------------------------------

const BASE = '/real/network-accidents';

export const networkAccidentsApi = {
  /** Список сетевых аварий: active — текущие, history — история, all — все. */
  list: (status: AccidentStatus = 'active') =>
    call<NetworkAccidentListResponse>('GET', BASE, { status }),

  /** Создать новую сетевую аварию. Только admin/administrator. */
  create: (data: CreateAccidentRequest) =>
    call<CreateAccidentResponse>('POST', BASE, undefined, data),

  /** Закрыть сетевую аварию. */
  close: (accidentId: number, closeReason?: string) =>
    call<CloseAccidentResponse>('POST', `${BASE}/${accidentId}/close`, undefined, { close_reason: closeReason || '' }),

  /** Получить заявки для аварии.
   * scope=matched — только заявки, уже привязанные к аварии
   * scope=all — все заявки на рассмотрении, которые подходят по улице/теме (для подбора)
   */
  tasks: (accidentId: number, scope: 'matched' | 'all' = 'matched') =>
    call<AccidentTasksResponse>('GET', `${BASE}/${accidentId}/tasks`, { scope }),

  /** Привязать выбранные заявки к аварии. */
  matchTasks: (accidentId: number, taskIds: number[]) =>
    call<MatchTasksResponse>('POST', `${BASE}/${accidentId}/match-tasks`, undefined, { task_ids: taskIds }),

  /** Сгенерировать шаблон ответа для конкретной заявки в рамках аварии. */
  getTemplate: (accidentId: number, taskId: number) =>
    call<TemplateResponse>('GET', `${BASE}/${accidentId}/template`, { task_id: taskId }),

  /** Массовая автоматическая отправка ответов на почту заявителей. */
  autoReply: (accidentId: number, taskIds: number[]) =>
    call<AutoReplyResponse>('POST', `${BASE}/${accidentId}/auto-reply`, undefined, { task_ids: taskIds }),

  /** Закрыть заявки как отработанные (после ручной отправки шаблона). */
  markDone: (accidentId: number, taskIds: number[]) =>
    call<MarkDoneResponse>('POST', `${BASE}/${accidentId}/mark-done`, undefined, { task_ids: taskIds }),
};