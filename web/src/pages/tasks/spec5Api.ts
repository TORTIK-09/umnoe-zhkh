// Спека 5, часть Анисима: шаблон письма (4), загрузка файла (9б), нейросеть-фильтр (3), сетевые аварии.
import { call } from './api';
import type { Task } from './api';

// --- шаблон сообщения в карточке ---------------------------------------------
export type TemplateTo = 'municipality' | 'uk';
export interface LetterTemplate {
  to_kind: TemplateTo;
  to_name: string | null;
  subject: string;
  body: string;
}

// --- загрузка файла -----------------------------------------------------------
export interface ImportColumn {
  name: string;
  field: string | null;
  how: string;
  sample: string;
}
export interface ImportProblem {
  row: number;
  error: string;
}
export interface ImportPreview {
  file_name: string;
  total: number;
  ok: number;
  bad: number;
  problems: ImportProblem[];
  missing: string[];
  can_import: boolean;
  columns: ImportColumn[];
  fields: { key: string; title: string; required: boolean }[];
  rows: string[][];
}
export interface ImportResult {
  import_id: number;
  total: number;
  created: number;
  duplicates: number;
  errors: number;
  problems: ImportProblem[];
}
export interface ImportLogItem {
  import_id: number;
  file_name: string;
  origin_name: string;
  at: string;
  actor: string | null;
  total: number;
  created: number;
  duplicates: number;
  errors: number;
  note: string | null;
}
export interface ImportFolder {
  path: string;
  default_path: string;
  enabled: boolean;
  watch_since: string | null;
  exists: boolean;
  waiting: number;
  last_error: string | null;
}
export type ImportMapping = Record<string, string | null>;

/** Файл → base64 (сервер принимает файл внутри JSON). */
export function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(',')[1] ?? '');
    r.onerror = () => reject(new Error('Файл не удалось прочитать'));
    r.readAsDataURL(file);
  });
}

// --- нейросеть-фильтр ---------------------------------------------------------
export interface CheckItem {
  check_id: number;
  task_id: number;
  point: string;
  point_name: string;
  algo_value: string;
  ai_value: string;
  confidence: number | null;
  note: string | null;
  created_at: string;
  decided: 'algo' | 'ai' | null;
  decided_name: string | null;
  decided_by_name: string | null;
  address: string | null;
  municipality: string | null;
}
export interface CheckPointStat {
  point: string;
  name: string;
  working: boolean;
  checked: number;
  flags: number;
  ai_right: number;
  algo_right: number;
}
export interface ChecksResponse {
  items: CheckItem[];
  stats: { points: CheckPointStat[]; waiting: number };
  ai_on: boolean;
  ai_error: string | null;
}

// --- сетевые аварии -----------------------------------------------------------
export interface Accident {
  accident_id: number;
  title: string;
  streets: string[];
  date_from: string;
  date_to: string | null;
  note: string | null;
  created_at: string;
  author?: string | null;
  closed_at: string | null;
  close_note: string | null;
  active: boolean;
  answered?: number;
  waiting?: number;
}
export interface AccidentTask extends Task {
  has_email: boolean;
  street?: string;
  by_topic?: boolean;
  answered_at?: string;
  by_email?: number;
}
export interface AccidentCard {
  today: string;
  accident: Accident;
  waiting: AccidentTask[];
  answered: AccidentTask[];
  reply_sample: string;
}
export interface AccidentAnswer {
  closed: number;
  sent: number;
  by_hand: number;
  skipped: number;
}

// --- история заявок дома (спека 5, пункт 8б) -------------------------------------
export interface HouseTask {
  task_id: number;
  created_at: string;
  group_name: string;
  severity: number;
  severity_name: string;
  status_name: string;
  open: boolean;
  excerpt: string;
  closed_at: string | null;
  result_text: string | null;
  close_reason: string | null;
  assignee: string | null;
  visits: { no: number; planned_for: string | null; arrived_at: string | null; outcome: string | null; outcome_name: string | null; note: string | null }[];
}
export interface HouseHistory {
  house_id: number;
  address: string;
  total: number;
  open: number;
  items: HouseTask[];
}

export const spec5Api = {
  houseTasks: (houseId: number) => call<HouseHistory>('GET', `/real/houses/${houseId}/tasks`),

  template: (taskId: number, to: TemplateTo) => call<LetterTemplate>('GET', `/real/tasks/${taskId}/letter-template`, { to }),

  importPreview: (name: string, content_b64: string, mapping?: ImportMapping) =>
    call<ImportPreview>('POST', '/real/import/preview', undefined, { name, content_b64, mapping: mapping ?? null }),
  importRun: (name: string, content_b64: string, mapping?: ImportMapping) =>
    call<ImportResult>('POST', '/real/import/run', undefined, { name, content_b64, mapping: mapping ?? null }),
  importLog: () => call<{ items: ImportLogItem[] }>('GET', '/real/import/log'),
  folder: () => call<ImportFolder>('GET', '/real/import/folder'),
  setFolder: (path: string, enabled: boolean) => call<ImportFolder>('POST', '/real/import/folder', undefined, { path, enabled }),

  checks: (scope: 'open' | 'decided') => call<ChecksResponse>('GET', '/real/checks', { scope }),
  checksRun: () => call<{ checked: number; flags: number; skipped?: string; ai_error: string | null }>('POST', '/real/checks/run'),
  decide: (checkId: number, decision: 'algo' | 'ai') => call<{ ok: boolean }>('POST', `/real/checks/${checkId}/decide`, undefined, { decision }),

  accidents: (scope: 'active' | 'history') => call<{ today: string; items: Accident[] }>('GET', '/real/accidents', { scope }),
  accident: (id: number) => call<AccidentCard>('GET', `/real/accidents/${id}`),
  createAccident: (body: { title: string; streets: string[]; date_from: string; date_to: string; note: string }) =>
    call<{ accident: Accident }>('POST', '/real/accidents', undefined, body),
  answerAccident: (id: number, task_ids: number[]) => call<AccidentAnswer>('POST', `/real/accidents/${id}/answer`, undefined, { task_ids }),
  closeAccident: (id: number, note: string) => call<{ accident: Accident }>('POST', `/real/accidents/${id}/close`, undefined, { note }),
};
