import { call } from './api';

export interface RedirectTask {
  task_id: number;
  appeal_id: number;
  address: string;
  municipality: string | null;
  group_name: string;
  created_at: string;
  days_left: number;
}

export interface RedirectDraft {
  description: string;
  draft_text: string;
  notice_text: string;
  applicant_email: string | null;
  days_left: number;
}

interface RedirectList {
  today: string;
  total: number;
  items: RedirectTask[];
  municipalities: string[];
}

interface RecordRedirect {
  notice_text: string;
  without_notice: boolean;
  to_note: string;
  expected_email: string;
}

const root = '/real/tasks';

export const redirectApi = {
  list: (params: { q: string; municipality: string; limit: number; offset: number }) =>
    call<RedirectList>('GET', `${root}/out-of-scope`, params),
  draft: (id: number) => call<RedirectDraft>('GET', `${root}/${id}/redirect-draft`),
  saveEmail: (id: number, email: string) =>
    call<{ ok: boolean }>('POST', `${root}/${id}/applicant-email`, undefined, { applicant_email: email }),
  record: (id: number, body: RecordRedirect) =>
    call<{ ok: boolean; notice_queued: boolean }>('POST', `${root}/${id}/redirected`, undefined, body),
  scope: (ids: number[], out_of_scope: boolean) =>
    call<{ ok: boolean; changed: number }>('POST', `${root}/scope`, undefined, { ids, out_of_scope }),
};
