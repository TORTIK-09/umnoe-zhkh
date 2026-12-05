// Помощник «Домового»: кнопка с маскотом в углу и окно разговора. Отвечает сервер (api/real_assistant.py):
// цифрами из системы и ссылками на разделы — чтобы не искать нужное по всему сайту.
// Маскот — временная заглушка: рисунок заменится, когда будет готов настоящий.
import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { Download, Send, X } from 'lucide-react';
import { useLocation, useNavigate } from 'react-router-dom';
import { download, request } from './api';
import type { PortalUser } from './api';
import './assistant.css';

interface Answer {
  text: string[];
  links: { to: string; label: string }[];
  chips: string[];
  /** понять вопрос помогла нейросеть (ответ всё равно собран из данных системы) */
  by?: 'ai';
  /** о чём шла речь — возвращается серверу со следующим вопросом, чтобы понять «а у неё?» */
  ctx?: Record<string, string | number> | null;
  /** что можно скачать в Excel по этому ответу — отдаётся серверу как есть */
  export?: Record<string, unknown>;
  /** имя главного файла сборки на сервере: не совпало с нашим — вкладка устарела */
  build?: string | null;
  /** вкладка открыта на старой версии сайта: часть ответа (кнопки, выгрузка) может не показаться */
  stale?: boolean;
}
type Message = { from: 'me'; text: string } | ({ from: 'bot' } & Answer);

const KEEP = 30;
/** «Печатает…» держится не меньше этого времени, даже если сервер ответил мгновенно. */
const THINK_MS = 1500;
/** Ответ допечатывается не дольше этого времени, каким бы длинным он ни был. */
const TYPE_MAX_MS = 2600;
const TICK_MS = 24;

/** Главный файл сборки, с которой открыта эта вкладка (в режиме разработки его нет). */
const OWN_BUILD = Array.from(document.scripts)
  .map((sc) => /assets\/(index-[\w-]+\.js)/.exec(sc.src)?.[1])
  .find(Boolean);

const calm = () => typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const pause = (ms: number) => new Promise<void>((r) => window.setTimeout(r, ms));

/** Текст ответа, который «печатается» по буквам. Читалке экрана отдаётся сразу целиком. */
function Typed({ lines, onTick, onDone }: { lines: string[]; onTick: () => void; onDone: () => void }) {
  const total = lines.reduce((n, t) => n + t.length, 0);
  const [shown, setShown] = useState(0);
  const done = useRef(onDone);
  const tick = useRef(onTick);
  done.current = onDone;
  tick.current = onTick;
  useEffect(() => {
    const step = Math.max(1, Math.ceil(total / (TYPE_MAX_MS / TICK_MS)));
    const timer = window.setInterval(() => {
      setShown((n) => {
        const next = Math.min(total, n + step);
        if (next >= total) window.clearInterval(timer);
        return next;
      });
    }, TICK_MS);
    return () => window.clearInterval(timer);
  }, [total]);
  useEffect(() => {
    tick.current();
    if (shown >= total) done.current();
  }, [shown, total]);
  let left = shown;
  return (
    <>
      <span className="assistant-sr">{lines.join(' ')}</span>
      {lines.map((t, j) => {
        const part = t.slice(0, Math.max(0, left));
        left -= t.length;
        return part ? (
          <p key={j} aria-hidden="true">
            {part}
            {left < 0 && <span className="assistant-caret" />}
          </p>
        ) : null;
      })}
    </>
  );
}

/** Временный маскот: домовёнок в шапке-крыше. */
export function Mascot({ size = 44 }: { size?: number }) {
  return (
    <svg className="assistant-mascot" width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <path d="M8 22 24 7l16 15v3H8z" fill="var(--staff-accent)" />
      <rect x="29" y="9" width="5" height="8" rx="1" fill="var(--staff-accent)" />
      <path d="M11 24h26v9a13 11 0 0 1-26 0z" fill="var(--staff-accent-soft)" stroke="var(--staff-accent)" strokeWidth="1.6" />
      <circle cx="19" cy="31" r="2.3" fill="var(--staff-text)" />
      <circle cx="29" cy="31" r="2.3" fill="var(--staff-text)" />
      <path d="M19.5 37q4.5 3.5 9 0" fill="none" stroke="var(--staff-text)" strokeWidth="1.8" strokeLinecap="round" />
      <circle cx="14.5" cy="35" r="1.8" fill="var(--staff-accent-border)" />
      <circle cx="33.5" cy="35" r="1.8" fill="var(--staff-accent-border)" />
    </svg>
  );
}

function load(key: string): Message[] {
  try {
    const v: unknown = JSON.parse(sessionStorage.getItem(key) || '[]');
    return Array.isArray(v) ? (v as Message[]) : [];
  } catch {
    return [];
  }
}

export function Assistant({ user }: { user: PortalUser }) {
  const loc = useLocation();
  const navigate = useNavigate();
  const key = `domovoy-assistant:${user.user_id}`;
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Message[]>(() => load(key));
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  /** номер ответа, который сейчас допечатывается; null — ничего не печатается */
  const [typing, setTyping] = useState<number | null>(null);
  const list = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const thread = useRef<Record<string, string | number> | null>(null);
  /** номер ответа, по которому сейчас собирается файл, и что вышло */
  const auto = useRef<number | null>(null);
  const [saving, setSaving] = useState<number | null>(null);
  const [saved, setSaved] = useState<{ at: number; text: string; bad?: boolean } | null>(null);
  const save = async (i: number, spec: Record<string, unknown>) => {
    setSaving(i);
    setSaved(null);
    try {
      // файл собирается быстро; держим строку «Собираю файл…» около секунды, чтобы было видно, что работа идёт
      const [name] = await Promise.all([download('/real/assistant/export', { export: spec }, 'domovoy.xlsx'), pause(calm() ? 0 : 900)]);
      setSaved({ at: i, text: `Файл ${name} готов — он в загрузках браузера.` });
    } catch (e) {
      setSaved({ at: i, text: e instanceof Error && e.message ? e.message : 'Файл не удалось собрать.', bad: true });
    } finally {
      setSaving(null);
    }
  };

  useEffect(() => {
    try {
      sessionStorage.setItem(key, JSON.stringify(items.slice(-KEEP)));
    } catch {
      /* хранилище недоступно — разговор просто не переживёт обновление страницы */
    }
    toEnd();
  }, [items, key, open, busy, typing, saving, saved]); // eslint-disable-line react-hooks/exhaustive-deps

  const toEnd = () => {
    const el = list.current;
    if (el) el.scrollTop = el.scrollHeight;
  };

  useEffect(() => {
    const i = auto.current;
    if (i === null || typing !== null || busy) return;
    const m = items[i];
    auto.current = null;
    if (m && m.from === 'bot' && m.export) void save(i, m.export);
  }, [typing, busy, items]); // eslint-disable-line react-hooks/exhaustive-deps

  const ask = async (question: string, silent = false) => {
    const q = question.trim();
    if (busy || typing !== null || (!q && !silent)) return;
    const started = Date.now();
    const settle = () => pause(calm() ? 0 : Math.max(0, THINK_MS - (Date.now() - started)));
    const say = (a: Answer) =>
      setItems((m) => {
        if (!calm()) setTyping(m.length);
        if (a.export?.auto) auto.current = m.length; // файл просили словами — начнём собирать сразу, без лишнего нажатия
        return [...m, { from: 'bot', ...a }];
      });
    if (!silent) setItems((m) => [...m, { from: 'me', text: q }]);
    setText('');
    setBusy(true);
    try {
      const a = await request<Answer>('POST', '/real/assistant/ask', undefined, { question: q, path: loc.pathname, ctx: thread.current });
      thread.current = a.ctx ?? null;
      await settle();
      const stale = Boolean(a.build && OWN_BUILD && a.build !== OWN_BUILD);
      say({ text: a.text, links: a.links, chips: a.chips, by: a.by, export: a.export, stale });
    } catch (e) {
      const why = e instanceof Error && e.message ? e.message : 'Сервер не ответил.';
      await settle();
      const plain = why.replace(/^Ошибка запроса:\s*/, '').replace(/\.?\s*$/, '.');
      say({ text: [/подождите|слишком много/i.test(plain) ? plain : `Не получилось ответить: ${plain} Попробуйте ещё раз.`], links: [], chips: [] });
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    if (!items.length) void ask('', true); // первое открытие — помощник здоровается и говорит, где вы сейчас
    field.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        opener.current?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void ask(text);
  };
  const go = (to: string) => {
    navigate(to);
    if (window.innerWidth <= 660) setOpen(false);
  };
  const last = items[items.length - 1];
  const chips = last && last.from === 'bot' ? last.chips : [];

  return (
    <div className="assistant" data-open={open}>
      {open && (
        <section className="assistant-panel" role="dialog" aria-label="Помощник">
          <header className="assistant-head">
            <Mascot size={36} />
            <div>
              <strong>Помощник</strong>
              <span>Отвечает по данным системы</span>
            </div>
            {items.length > 1 && (
              <button type="button" className="assistant-clear" onClick={() => {
                  setTyping(null);
                  thread.current = null;
                  setItems([]);
                }}
              >
                Очистить
              </button>
            )}
            <button
              type="button"
              className="assistant-close"
              aria-label="Закрыть помощника"
              onClick={() => {
                setOpen(false);
                opener.current?.focus();
              }}
            >
              <X size={20} aria-hidden="true" />
            </button>
          </header>
          <div className="assistant-list" ref={list} aria-live="polite">
            {items.map((m, i) =>
              m.from === 'me' ? (
                <p key={i} className="assistant-me">
                  {m.text}
                </p>
              ) : (
                <div key={i} className="assistant-bot" aria-busy={typing === i || undefined}>
                  {typing === i ? (
                    <Typed lines={m.text} onTick={toEnd} onDone={() => setTyping(null)} />
                  ) : (
                    m.text.map((t, j) => <p key={j}>{t}</p>)
                  )}
                  {typing !== i && m.by === 'ai' && <span className="assistant-by">Вопрос помогла понять нейросеть · цифры из системы</span>}
                  {typing !== i && m.stale && (
                    <div className="assistant-stale" role="status">
                      Сайт обновился, а эта вкладка открыта на старой версии — часть ответа может не показаться.
                      <button type="button" onClick={() => window.location.reload()}>
                        Обновить страницу
                      </button>
                    </div>
                  )}
                  {typing !== i && m.export && saving === i && (
                    <p className="assistant-making" role="status">
                      Собираю файл Excel
                      <span className="assistant-dots" aria-hidden="true">
                        <i />
                        <i />
                        <i />
                      </span>
                    </p>
                  )}
                  {typing !== i && m.export && saving !== i && (
                    <div className="assistant-links">
                      <button type="button" className="assistant-export" onClick={() => void save(i, m.export!)}>
                        <Download size={16} aria-hidden="true" /> {saved?.at === i && !saved.bad ? 'Скачать ещё раз' : 'Скачать в Excel'}
                      </button>
                    </div>
                  )}
                  {saved?.at === i && (
                    <span className="assistant-by" role="status" data-bad={saved.bad || undefined}>
                      {saved.text}
                    </span>
                  )}
                  {typing !== i && m.links.length > 0 && (
                    <div className="assistant-links">
                      {m.links.map((l) => (
                        <button key={l.to + l.label} type="button" onClick={() => go(l.to)}>
                          {l.label} →
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ),
            )}
            {busy && (
              <p className="assistant-wait" role="status">
                Печатает
                <span className="assistant-dots" aria-hidden="true">
                  <i />
                  <i />
                  <i />
                </span>
              </p>
            )}
          </div>
          {chips.length > 0 && !busy && typing === null && (
            <div className="assistant-chips" role="group" aria-label="Подсказки вопросов">
              {chips.map((c) => (
                <button key={c} type="button" onClick={() => void ask(c)}>
                  {c}
                </button>
              ))}
            </div>
          )}
          <form className="assistant-form" onSubmit={submit}>
            <input
              ref={field}
              type="text"
              value={text}
              maxLength={500}
              placeholder="Спросите своими словами"
              aria-label="Вопрос помощнику"
              onChange={(e) => setText(e.target.value)}
            />
            <button type="submit" disabled={busy || typing !== null || !text.trim()} aria-label="Отправить вопрос">
              <Send size={18} aria-hidden="true" />
            </button>
          </form>
        </section>
      )}
      {!open && (
        <button ref={opener} type="button" className="assistant-button" onClick={() => setOpen(true)} aria-label="Открыть помощника">
          <Mascot />
          <span>Помощник</span>
        </button>
      )}
    </div>
  );
}
