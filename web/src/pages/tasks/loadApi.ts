// Спека 4, ЧАСТЬ 4 «Нагрузка» (владелец части — Миша).
// Запросы кладутся сюда, базовый `call` — из ./api, общие детали — из ./kit.
import { ApiError, request } from '../../api';

type Params = Record<string, string | number | boolean | null | undefined>;

export async function call<T>(method: 'GET' | 'POST', path: string, params?: Params, body?: unknown): Promise<T> {
  try {
    return await request<T>(method, path, params, body);
  } catch (e) {
    if (e instanceof ApiError && e.detail) throw new ApiError(e.detail, e.status, e.detail);
    throw e;
  }
}

export function errorText(e: unknown): string {
  return e instanceof Error && e.message ? e.message : 'Не получилось выполнить действие. Попробуйте ещё раз.';
}

export type InspectorLoad = {
  user_id: number;
  name: string;
  capacity: number;
  absent: boolean;
  points_open: number;
  days_open: number;
  by_class: Record<string, number>;
  pinned_points: number;
  done_week_count: number;
  done_week_points: number;
  done_month_count: number;
  done_month_points: number;
};

export type LoadRow = {
  date: string;
  user_id: number;
  points_open: number;
  tasks_open: number;
  n_paper: number;
  n_simple: number;
  n_survey: number;
  n_heavy: number;
  points_done: number;
  tasks_done: number;
};

export type SignalKind = 'cant' | 'overload' | 'overdue' | 'burning' | 'visit_late';

export type Signal = {
  task_id: number;
  appeal_id: number;
  address: string;
  severity: number;
  severity_name: string;
  class: string | null;
  class_name: string;
  points: number;
  days_left: number | null;
  assignee_id: number;
  assignee: string | null;
  signals: Array<{ kind: SignalKind; text: string }>;
};

export type RebalanceResult = { ok: boolean; moved: number; message?: string; to_user_id?: number };
export type AbsentResult = { ok: boolean; absent: boolean; user_id: number };
export type LoadHistoryResult = { today: string; days: number; rows: LoadRow[] };
export type SignalsResult = { today: string; signals: Signal[] };
export type InspectorsResult = { today: string; inspectors: InspectorLoad[] };

const BASE = '/real/load';

export type VisitStats = {
  total: number;
  on_time: number;
  share_pct: number;
  avg_delay_days: number;
};

export type RebalanceCandidate = {
  task_id: number;
  appeal_id: number | null;
  address: string;
  severity: number;
  points: number;
  class: string | null;
  assignee_id: number | null;
  assignee_name: string | null;
};

export type RebalanceCandidatesResult = { today: string; candidates: RebalanceCandidate[] };

export const loadApi = {
  inspectors: () => call<InspectorsResult>('GET', `${BASE}/inspectors`),
  history: (days?: number) =>
    call<LoadHistoryResult>('GET', `${BASE}/history`, days ? { days } : undefined),
  signals: () => call<SignalsResult>('GET', `${BASE}/signals`),
  visitStats: () => call<VisitStats>('GET', `${BASE}/visit-stats`),
  rebalanceCandidates: () => call<RebalanceCandidatesResult>('GET', `${BASE}/rebalance-candidates`),
  rebalance: (ids: number[], to_user_id: number, reason: string) =>
    call<RebalanceResult>('POST', `${BASE}/rebalance`, undefined, { ids, to_user_id, reason }),
  absent: (user_id: number, absent: boolean, reason?: string) =>
    call<AbsentResult>('POST', `${BASE}/absent`, undefined, { user_id, absent, reason }),
  demo5000: () => call<{ ok: boolean; created: number; total: number }>('POST', `${BASE}/demo/5000`),
};
