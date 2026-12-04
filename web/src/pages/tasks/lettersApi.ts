// Спека 4, часть 2 «Письма»: запросы вкладки инспектора и действий администратора с письмами.
// Сервер — api/real_letters.py.
import { call } from './api';
import type { Reply } from './api';

/** Письмо по заявке инспектора. Для показа берите поля `*_name`: в них готовые слова. */
export interface Letter {
  letter_id: number;
  task_id: number;
  to_name: string;
  /** когда отправлено; null — подготовлено, но ещё не ушло */
  sent_at: string | null;
  created_at: string | null;
  answer_until: string | null;
  reply: Reply | null;
  reply_name: string | null;
  reply_at: string | null;
  /** кто отметил ответ словами: «отметил администратор», «почтовый агент» или пусто */
  reply_by: string;
  address: string;
  municipality: string | null;
  group_name: string;
  status_name: string;
}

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
  // инспектор
  my: (reply: Reply | '') => call<{ today: string; items: Letter[] }>('GET', `${BASE}/my/letters`, { reply }),

  // администратор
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
