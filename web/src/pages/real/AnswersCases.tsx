// Экран «Список случаев» (спека 2): где пообещали и не сделали, куда вернулись после «устранено»,
// где переадресуют по кругу и где нет ответа по существу. Это список того, что нужно сделать, а не отчёт.
import { useState } from 'react';
import type { ReactNode } from 'react';
import { Link, NavLink, useSearchParams } from 'react-router-dom';
import { ANSWER_OUTCOME_LABEL, CASE_KINDS, CASE_KIND_LABEL, api } from '../../api';
import type { AnswerOutcome, AnswersCasesPage, AnswersFilters, CaseItem, CaseKind } from '../../api';
import { arr, fmtDateLong, fmtNum, isNum, plural } from '../../lib';
import { useApi } from '../../state';
import { Async, Empty, Pager } from '../../ui';
import './answers.css';

const LIMIT = 20;
const EXCERPT = 420;

const URGENCY_LABEL: Record<string, string> = { emergency: 'Авария', threat: 'Угроза' };

export function AnswersHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="an-header">
      <h1>{title}</h1>
      {children && <p className="an-lead">{children}</p>}
      <nav className="an-tabs" aria-label="Разделы контроля ответов">
        <NavLink to="/answers" end>Случаи для проверки</NavLink>
        <NavLink to="/answers/summary">Сводка по ответам</NavLink>
        <NavLink to="/answers/proof">Качество разбора</NavLink>
      </nav>
    </header>
  );
}

/** Сообщение «разбор ответов ещё не выполнен» — когда на сервере нет таблиц. */
export function AnswersNotReady({ note }: { note?: string }) {
  return (
    <Empty
      title="Разбор ответов для этого города ещё не выполнен"
      text={note || 'Когда разбор будет запущен, здесь появятся данные.'}
    />
  );
}

export function outcomeLabel(code: AnswerOutcome | string | null | undefined): string {
  return (code && ANSWER_OUTCOME_LABEL[code as AnswerOutcome]) || 'Исход не определён';
}

function days(n: number): string {
  return `${fmtNum(n)} ${plural(n, 'день', 'дня', 'дней')}`;
}

/** Одна фраза: что случилось. */
function verdict(it: CaseItem): string {
  const n = isNum(it.days_after) ? it.days_after : 0;
  switch (it.kind) {
    case 'broken_promise':
      return `Обещали сделать до ${fmtDateLong(it.due_date)}. Новая жалоба пришла через ${days(n)} после этого срока.`;
    case 'open_promise':
      return `Пообещали сделать, но срок не назвали. Через ${days(n)} после ответа пришла новая жалоба.`;
    case 'returned':
      return `Сообщили, что всё устранено. Через ${days(n)} после ответа жители пожаловались снова.`;
    case 'ping_pong':
      return `Обращение переадресовали. Через ${days(n)} следующее обращение по тому же дому и теме переадресовали снова.`;
    default:
      return `Ответа по существу не было. Через ${days(n)} после обращения пришла новая жалоба.`;
  }
}

function answerDateNote(it: CaseItem): string {
  if (!it.answer_date) return '';
  return it.answer_date_source === 'text'
    ? `Дата ответа указана в самом ответе: ${fmtDateLong(it.answer_date)}.`
    : `Даты ответа в данных нет. Принята оценка: ${fmtDateLong(it.answer_date)} — 30 дней после обращения, срок ответа по закону.`;
}

/** Текст с подсвеченным фрагментом; длинный текст свёрнут вокруг фрагмента. */
function LongText({ text, quote, empty }: { text: string; quote?: string | null; empty: string }) {
  const [open, setOpen] = useState(false);
  const full = (text || '').trim();
  if (!full) return <p className="an-muted">{empty}</p>;
  const q = quote ? quote.trim() : '';
  const at = q ? full.indexOf(q) : -1;
  let from = 0;
  let to = full.length;
  if (!open && full.length > EXCERPT) {
    if (at >= 0) {
      const pad = Math.max(0, Math.floor((EXCERPT - q.length) / 2));
      from = Math.max(0, at - pad);
      to = Math.min(full.length, Math.max(at + q.length + pad, from + EXCERPT));
    } else {
      to = EXCERPT;
    }
  }
  const parts: ReactNode[] = [];
  if (from > 0) parts.push('… ');
  if (at >= 0 && at >= from && at + q.length <= to) {
    parts.push(full.slice(from, at));
    parts.push(<mark key="q">{q}</mark>);
    parts.push(full.slice(at + q.length, to));
  } else {
    parts.push(full.slice(from, to));
  }
  if (to < full.length) parts.push(' …');
  return (
    <>
      <p className="an-text">{parts}</p>
      {full.length > EXCERPT && (
        <button type="button" className="btn an-more" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
          {open ? 'Свернуть текст' : 'Показать текст целиком'}
        </button>
      )}
    </>
  );
}

function CaseAnswer({ title, outcome, text, quote, children }: {
  title: string;
  outcome: AnswerOutcome | string | null | undefined;
  text: string;
  quote?: string | null;
  children?: ReactNode;
}) {
  const missing = !text?.trim();
  return (
    <>
      <div className="an-side-title">
        {!(missing && outcome === 'empty') && <span className="an-cap">{title}</span>}
        <span className="an-outcome">{outcomeLabel(outcome)}</span>
      </div>
      {children}
      {!(missing && outcome === 'empty') && <LongText text={text} quote={quote} empty="Текст ответа отсутствует" />}
    </>
  );
}

function CaseCard({ it }: { it: CaseItem }) {
  const urgent = it.urgency ? URGENCY_LABEL[it.urgency] : null;
  const meta = [it.district, it.group_name, it.subject && it.subject !== it.group_name ? it.subject : null]
    .filter(Boolean)
    .join(' · ');
  const dateNote = answerDateNote(it);
  return (
    <article className="an-case">
      <header className="an-case-head">
        <div>
          <h2>
            <Link className="an-address" to={`/house/${it.house_id}`}>
              {it.address || `Дом № ${it.house_id}`}
            </Link>
          </h2>
          {meta && <p className="an-meta">{meta}</p>}
        </div>
        <div className="an-case-status">
          <span className={`an-kind an-kind-${it.kind}`}>{CASE_KIND_LABEL[it.kind] ?? 'Случай'}</span>
          {urgent && <span className="an-urgent">{urgent}</span>}
        </div>
      </header>
      <p className="an-verdict">{verdict(it)}</p>
      {it.serial && <p className="an-muted">Повторную жалобу подал серийный заявитель.</p>}

      <details className="an-case-details">
        <summary>Обращения и ответы</summary>
        <div className="an-pair">
          <section className="an-side" aria-label="Первое обращение и ответ">
            <h3>
              Обращение № {it.first_appeal_id} от {fmtDateLong(it.first_date)}
            </h3>
            <LongText text={it.first_text} empty="Текста обращения в данных нет." />
            <CaseAnswer title={it.agency ? `Ответ: ${it.agency}` : 'Ответ ведомства'} outcome={it.first_outcome} text={it.first_answer} quote={it.first_evidence}>
              {it.due_date && <div className="an-due">Срок обещания: до {fmtDateLong(it.due_date)}</div>}
              {it.kind === 'open_promise' && <div className="an-due">Срок в ответе не назван</div>}
            </CaseAnswer>
            {dateNote && <p className="an-muted">{dateNote}</p>}
          </section>

          <section className="an-side" aria-label="Повторная жалоба">
            <h3>
              {it.kind === 'ping_pong' ? 'Следующее обращение' : 'Повторная жалоба'} № {it.next_appeal_id} от{' '}
              {fmtDateLong(it.next_date)}
            </h3>
            <LongText text={it.next_text} empty="Текста обращения в данных нет." />
            <CaseAnswer title="Ответ" outcome={it.next_outcome} text={it.next_answer} quote={it.next_evidence} />
          </section>
        </div>
      </details>
    </article>
  );
}

function isKind(v: string | null): v is CaseKind {
  return !!v && (CASE_KINDS as string[]).includes(v);
}

export function AnswersCases() {
  const [search, setSearch] = useSearchParams();
  const fromUrl = search.get('kind');
  const kind: CaseKind | '' = isKind(fromUrl) ? fromUrl : '';
  const [agency, setAgency] = useState('');
  const [municipality, setMunicipality] = useState('');
  const [group, setGroup] = useState('');
  const [noSerial, setNoSerial] = useState(false);
  const [offset, setOffset] = useState(0);

  const filters = useApi<AnswersFilters>(() => api.answersFilters(), []);
  const query = useApi<AnswersCasesPage>(
    () =>
      api.answersCases({
        kind: kind || undefined,
        agency: agency || undefined,
        municipality: municipality || undefined,
        group: group || undefined,
        no_serial: noSerial || undefined,
        limit: LIMIT,
        offset,
      }),
    [kind, agency, municipality, group, noSerial, offset],
  );

  const set = (fn: (v: string) => void) => (v: string) => {
    fn(v);
    setOffset(0);
  };
  const setKind = (v: string) => {
    setSearch(v ? { kind: v } : {}, { replace: true });
    setOffset(0);
  };
  const reset = () => {
    setSearch({}, { replace: true });
    setAgency('');
    setMunicipality('');
    setGroup('');
    setNoSerial(false);
    setOffset(0);
  };
  const filtered = !!(kind || agency || municipality || group || noSerial);
  const f = filters.data;

  return (
    <div className="page an">
      <AnswersHeader title="Случаи для проверки" />

      <section className="an-filters" aria-label="Фильтры случаев">
        <div className="an-filter-fields">
          <label className="an-field">
            <span>Вид случая</span>
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">Все виды</option>
              {CASE_KINDS.map((k) => (
                <option key={k} value={k}>
                  {CASE_KIND_LABEL[k]}
                </option>
              ))}
            </select>
          </label>
          <label className="an-field">
            <span>Ведомство</span>
            <select value={agency} onChange={(e) => set(setAgency)(e.target.value)}>
              <option value="">Все ведомства</option>
              {arr(f?.agencies).map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
            </select>
          </label>
          <label className="an-field">
            <span>Округ</span>
            <select value={municipality} onChange={(e) => set(setMunicipality)(e.target.value)}>
              <option value="">Все округа</option>
              {arr(f?.municipalities).map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </label>
          <label className="an-field">
            <span>Тема</span>
            <select value={group} onChange={(e) => set(setGroup)(e.target.value)}>
              <option value="">Все темы</option>
              {arr(f?.groups).map((g) => (
                <option key={g.code} value={g.code}>
                  {g.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="an-filters-footer">
          <label className="an-check">
            <input
              type="checkbox"
              checked={noSerial}
              onChange={(e) => {
                setNoSerial(e.target.checked);
                setOffset(0);
              }}
            />
            <span>Без серийных заявителей</span>
          </label>
          <div className="an-filters-actions">
            <button type="button" className="btn" onClick={() => query.reload()}>
              Обновить список
            </button>
            {filtered && (
              <button type="button" className="btn" onClick={reset}>
                Сбросить фильтры
              </button>
            )}
          </div>
        </div>
      </section>
      {filters.error && <p className="an-muted">Не удалось загрузить списки для фильтров: {filters.error}</p>}

      <Async q={query} rows={8}>
        {(s: AnswersCasesPage) => {
          if (s.ready === false) return <AnswersNotReady note={s.note} />;
          const items = arr(s.items);
          if (items.length === 0) {
            return (
              <Empty
                title="Случаев не найдено"
                text={
                  filtered
                    ? 'По выбранным фильтрам случаев нет.'
                    : 'На ваших территориях таких случаев нет.'
                }
              />
            );
          }
          return (
            <>
              <div className="an-count" role="status">
                {query.loading
                  ? 'Загружаем список…'
                  : `Найдено: ${fmtNum(s.total)} ${plural(s.total, 'случай', 'случая', 'случаев')}. Сначала самые свежие повторные жалобы.`}
              </div>
              <div className="an-cases">
                {items.map((it) => (
                  <CaseCard key={it.case_id} it={it} />
                ))}
              </div>
              <Pager offset={offset} limit={LIMIT} total={s.total} onChange={setOffset} />
            </>
          );
        }}
      </Async>
    </div>
  );
}

export default AnswersCases;
