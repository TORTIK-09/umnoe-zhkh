// Спека 5, пункт 9б: загрузка заявок — кнопка, папка, API.
import { call, errorText } from './api';

export interface ImportPreview {
  ok: boolean;
  columns: { file_column: string; mapped_field: string | null; sample: string }[];
  rows: Record<string, string>[];
  stats: { total: number; valid: number; invalid: number; duplicates: number };
  errors: { row: number; field: string; message: string }[];
}

export interface ImportExecuteResult {
  ok: boolean;
  created: number;
  skipped_duplicate: number;
  errors: number;
  import_id: number;
}

export interface ImportLogItem {
  import_id: number;
  at: string;
  source: string;
  filename: string;
  user_name: string;
  total: number;
  created: number;
  skipped: number;
  errors: number;
}

export interface InboxStatus {
  path: string;
  enabled: boolean;
  watch_since: string | null;
  pending_files: number;
  last_error: string | null;
}

const BASE = '/real/import';

export const importApi = {
  preview: (file: File): Promise<ImportPreview> => {
    const form = new FormData();
    form.append('file', file);
    return call<ImportPreview>('POST', `${BASE}/preview`, undefined, form);
  },

  execute: (file: File): Promise<ImportExecuteResult> => {
    const form = new FormData();
    form.append('file', file);
    return call<ImportExecuteResult>('POST', `${BASE}/execute`, undefined, form);
  },

  log: (limit = 50): Promise<{ items: ImportLogItem[] }> =>
    call('GET', `${BASE}/log`, { limit }),

  folderStatus: (): Promise<{ ok: boolean } & InboxStatus> =>
    call('GET', `${BASE}/folder/status`),

  folderSetPath: (path: string): Promise<{ ok: boolean; path: string } & InboxStatus> =>
    call('POST', `${BASE}/folder/path`, undefined, { path }),

  folderToggle: (enabled: boolean): Promise<{ ok: boolean; enabled: boolean } & InboxStatus> =>
    call('POST', `${BASE}/folder/toggle`, undefined, { enabled }),
};