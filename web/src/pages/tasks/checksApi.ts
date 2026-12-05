// Спека 5, пункт 3: нейросеть-фильтр — проверки и решения.
import { call, errorText } from './api';

export type CheckPoint = 'intake' | 'noise' | 'address' | 'reply_mun' | 'reply_uk' | 'resolve' | 'import';

export interface CheckItem {
  check_id: number;
  task_id: number;
  point: CheckPoint;
  point_name: string;
  algo_value: string;
  ai_value: string | null;
  confidence: number | null;
  note: string | null;
  created_at: string;
  decided: boolean;
  decided_by: number | null;
  decided_at: string | null;
  decision: 'algo' | 'ai' | null;
}

export interface ChecksSummaryItem extends CheckItem {
  address: string;
  municipality: string | null;
}

export interface CheckStats {
  by_point: Record<CheckPoint, { total: number; decided: number; algo: number; ai: number; ai_share: number }>;
  total: number;
  decided: number;
  ai_wins: number;
}

export interface DecideResult {
  ok: boolean;
  check: CheckItem;
}

const BASE = '/real/checks';

export const checksApi = {
  byTask: (taskId: number): Promise<{ items: CheckItem[] }> =>
    call('GET', `${BASE}/${taskId}`),

  summary: (limit = 200): Promise<{ items: ChecksSummaryItem[]; stats: CheckStats }> =>
    call('GET', `${BASE}/summary`, { limit }),

  decide: (checkId: number, decision: 'algo' | 'ai'): Promise<DecideResult> =>
    call('POST', `${BASE}/${checkId}/decide`, undefined, { decision }),

  stats: (): Promise<{ stats: CheckStats }> =>
    call('GET', `${BASE}/stats`),
};