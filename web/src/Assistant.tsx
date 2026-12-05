// Помощник «Домового»: кнопка с маскотом в углу и окно разговора. Отвечает сервер (api/real_assistant.py):
// цифрами из системы и ссылками на разделы — чтобы не искать нужное по всему сайту.
// Маскот — временная заглушка: рисунок заменится, когда будет готов настоящий.
import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { Send, X } from 'lucide-react';
import { useLocation, useNavigate } from 'react-router-dom';
import { request } from './api';
import type { PortalUser } from './api';
import './assistant.css';

interface Answer {
  text: string[];
  links: { to: string; label: string }[];
  chips: string[];
  /** понять вопрос помогла нейросеть (ответ всё равно собран из данных системы) */
  by?: 'ai';
}
type Message = { from: 'me'; text: string } | ({ from: 'bot' } & Answer);

const KEEP = 30;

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
  const list = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const opener = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    try {
      sessionStorage.setItem(key, JSON.stringify(items.slice(-KEEP)));
    } catch {
      /* хранилище недоступно — разговор просто не переживёт обновление страницы */
    }
    const el = list.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [items, key, open, busy]);

  const ask = async (question: string, silent = false) => {
    const q = question.trim();
    if (busy || (!q && !silent)) return;
    if (!silent) setItems((m) => [...m, { from: 'me', text: q }]);
    setText('');
    setBusy(true);
    try {
      const a = await request<Answer>('POST', '/real/assistant/ask', undefined, { question: q, path: loc.pathname });
      setItems((m) => [...m, { from: 'bot', text: a.text, links: a.links, chips: a.chips, by: a.by }]);
    } catch (e) {
      const why = e instanceof Error && e.message ? e.message : 'Сервер не ответил.';
      setItems((m) => [...m, { from: 'bot', text: [`Не получилось ответить: ${why} Попробуйте ещё раз.`], links: [], chips: [] }]);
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
              <button type="button" className="assistant-clear" onClick={() => setItems([])}>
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
                <div key={i} className="assistant-bot">
                  {m.text.map((t, j) => (
                    <p key={j}>{t}</p>
                  ))}
                  {m.by === 'ai' && <span className="assistant-by">Вопрос помогла понять нейросеть · цифры из системы</span>}
                  {m.links.length > 0 && (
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
            {busy && <p className="assistant-wait">Смотрю в системе…</p>}
          </div>
          {chips.length > 0 && !busy && (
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
            <button type="submit" disabled={busy || !text.trim()} aria-label="Отправить вопрос">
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
