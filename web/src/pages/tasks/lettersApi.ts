// Спека 4, часть 2 «Письма»: действия администратора с письмами (вкладки «Письма» у инспектора больше нет).
// Сервер — api/real_letters.py.
import { call } from './api';

/** Кто ответил на письмо. */
export type ReplyFrom = 'municipality' | 'uk';
/** Что ответили. */
export type ReplyAnswer = 'accepted' | 'solved' | 'not_solved';

/** Входящее письмо, которое система не смогла разобрать сама. */
export interface UnparsedLetter {
  unparsed_id: number;
  at: string | null;
  subject: string | null;
  body: string | null;
  source: string | null;
}

const BASE = '/real/tasks';

export const lettersApi = {
  reply: (taskId: number, from: ReplyFrom, answer: ReplyAnswer) =>
    call<{ ok: boolean; status: string; status_name: string }>('POST', `${BASE}/letters/reply`, undefined, {
      task_id: taskId,
      to_kind: from,
      reply: answer,
    }),
  send: (limit = 20) => call<{ ok: boolean; sent: number; left: number }>('POST', `${BASE}/letters/send`, undefined, { limit }),
  unparsed: () => call<{ items: UnparsedLetter[] }>('GET', `${BASE}/letters/unparsed`),
  unparsedDone: (id: number) => call<{ ok: boolean }>('POST', `${BASE}/letters/unparsed/${id}/done`, undefined, {}),
};
