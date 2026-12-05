// Мелкие общие элементы: состояния загрузки/ошибки, метки, число риска, подсветка текста.
import { Component, useMemo } from 'react';
import type { CSSProperties, ErrorInfo, ReactNode } from 'react';
import { ArrowDown, ArrowUp, Building, DoorClosed } from 'lucide-react';
import type { AppealFacts, Scope } from './api';
import { fmtNum, fmtSigned, isNum, normStatus, riskColor, scopeLabel, SCOPE_HINT, STATUS_COLOR, statusOfRisk } from './lib';
import { useApp } from './state';
import type { Query } from './state';

export function ErrorBox({ message, onRetry, compact }: { message: string; onRetry?: () => void; compact?: boolean }) {
  return (
    <div className={`state state-error${compact ? ' compact' : ''}`} role="alert">
      <div className="state-title">Не удалось получить данные</div>
      <div className="state-text">{message}</div>
      {onRetry && (
        <button className="btn" onClick={onRetry}>
          Повторить
        </button>
      )}
    </div>
  );
}
export function Empty({ title, text, compact }: { title: string; text?: string; compact?: boolean }) {
  return (
    <div className={`state state-empty${compact ? ' compact' : ''}`}>
      <div className="state-title">{title}</div>
      {text && <div className="state-text">{text}</div>}
    </div>
  );
}
export function Loading({ rows = 6, compact }: { rows?: number; compact?: boolean }) {
  return (
    <div className={`state-loading${compact ? ' compact' : ''}`} aria-busy="true" aria-label="Загрузка">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton" style={{ width: `${92 - ((i * 13) % 40)}%` }} />
      ))}
    </div>
  );
}

/** Единая обвязка запроса: загрузка, ошибка, пусто; прошлые данные остаются на экране. */
export function Async<T>({
  q,
  children,
  isEmpty,
  emptyTitle = 'Данных нет',
  emptyText,
  rows,
  compact,
}: {
  q: Query<T>;
  children: (data: T) => ReactNode;
  isEmpty?: (data: T) => boolean;
  emptyTitle?: string;
  emptyText?: string;
  rows?: number;
  compact?: boolean;
}) {
  if (q.data === undefined || q.data === null) {
    if (q.error) return <ErrorBox message={q.error} onRetry={q.reload} compact={compact} />;
    return <Loading rows={rows} compact={compact} />;
  }
  return (
    <div className={`async${q.loading ? ' is-loading' : ''}`}>
      {q.error && (
        <div className="stale-banner" role="alert">
          <span>Не удалось обновить: {q.error} Показаны прежние данные.</span>
          <button className="btn btn-small" onClick={q.reload}>
            Повторить
          </button>
        </div>
      )}
      {isEmpty && isEmpty(q.data) ? <Empty title={emptyTitle} text={emptyText} compact={compact} /> : children(q.data)}
    </div>
  );
}

export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Ошибка отрисовки', error, info);
  }
  componentDidUpdate(prev: { resetKey?: string }) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }
  render() {
    if (this.state.error) {
      // не загрузилась часть страницы: сайт обновили, пока вкладка была открыта, — данные тут ни при чём
      if (/dynamically imported module|Importing a module script failed|preload/i.test(String(this.state.error.message))) {
        return (
          <div className="state state-error" role="alert">
            <div className="state-title">Сайт обновился</div>
            <div className="state-text">Эта вкладка открыта со старой версии, поэтому экран не загрузился. Обновите страницу.</div>
            <button className="btn" onClick={() => window.location.reload()}>
              Обновить страницу
            </button>
          </div>
        );
      }
      return (
        <div className="state state-error" role="alert">
          <div className="state-title">Экран не удалось отрисовать</div>
          <div className="state-text">Данные пришли в неожиданном виде. Остальные экраны работают.</div>
          <button className="btn" onClick={() => this.setState({ error: null })}>
            Попробовать снова
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

export function Card({ title, aside, children, className, pad = true }: { title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={`card${className ? ` ${className}` : ''}`}>
      {(title || aside) && (
        <header className="card-head">
          <h2>{title}</h2>
          {aside && <div className="card-aside">{aside}</div>}
        </header>
      )}
      <div className={pad ? 'card-body' : 'card-body flush'}>{children}</div>
    </section>
  );
}

export function StatusChip({ status, small }: { status: unknown; small?: boolean }) {
  const { theme } = useApp();
  const s = normStatus(status);
  if (!s) return <span className={`chip chip-plain${small ? ' small' : ''}`}>{typeof status === 'string' && status ? status : '—'}</span>;
  return (
    <span className={`chip chip-status${small ? ' small' : ''}`} style={{ '--c': STATUS_COLOR[theme][s] } as CSSProperties}>
      <i />
      {s}
    </span>
  );
}
export function ScopeChip({ scope, small }: { scope: Scope | string | null | undefined; small?: boolean }) {
  const key = scope ?? '';
  return (
    <span className={`chip chip-scope scope-${key}${small ? ' small' : ''}`} title={SCOPE_HINT[key] ?? undefined}>
      <ScopeGlyph scope={key} />
      {scopeLabel(scope)}
    </span>
  );
}
/** Значок уровня причины: вложенность «квартира ⊂ подъезд ⊂ дом ⊂ сеть». */
export function ScopeGlyph({ scope }: { scope: string }) {
  if (scope === 'house') return <Building className="scope-glyph" size={18} strokeWidth={1.8} aria-hidden="true" />;
  if (scope === 'entrance') return <DoorClosed className="scope-glyph" size={18} strokeWidth={1.8} aria-hidden="true" />;
  return (
    <svg className="scope-glyph" viewBox="0 0 16 12" width="16" height="12" aria-hidden="true">
      {scope === 'network' ? (
        <>
          <rect x="1" y="4" width="4" height="5" fill="currentColor" />
          <rect x="6" y="4" width="4" height="5" fill="currentColor" />
          <rect x="11" y="4" width="4" height="5" fill="currentColor" />
          <path d="M0.5 10.5h15" stroke="currentColor" strokeWidth="1" />
        </>
      ) : (
        <>
          <rect x="2.5" y="1.5" width="11" height="9" fill="none" stroke="currentColor" strokeWidth="1" />
          {scope === 'apartment' && <rect x="4.5" y="3.5" width="3" height="3" fill="currentColor" />}
        </>
      )}
    </svg>
  );
}

/** Число риска — главный визуальный акцент строки и карточки. */
export function RiskNum({ risk, size = 'md' }: { risk: unknown; size?: 'md' | 'lg' | 'xl' }) {
  const { theme } = useApp();
  const v = isNum(risk) ? Math.max(0, Math.min(100, risk)) : null;
  const c = riskColor(v ?? 0, theme);
  return (
    <span className={`risknum risknum-${size}`} style={{ '--c': c } as CSSProperties} title={v === null ? undefined : `Риск ${fmtNum(v, 1)} из 100 — ${statusOfRisk(v)}`}>
      <span className="risknum-val">{v === null ? '—' : Math.round(v)}</span>
      <span className="risknum-bar">
        <i style={{ width: `${v ?? 0}%` }} />
      </span>
    </span>
  );
}

export function Delta({ value, digits = 0 }: { value: unknown; digits?: number }) {
  if (!isNum(value)) return <span className="delta muted">—</span>;
  const r = Number(value.toFixed(digits));
  const cls = r > 0 ? 'up' : r < 0 ? 'down' : 'flat';
  const Arrow = r > 0 ? ArrowUp : ArrowDown;
  return (
    <span className={`delta ${cls}`} title="Изменение риска за 7 дней">
      {r !== 0 && <Arrow size={14} strokeWidth={2} aria-hidden="true" />}
      {fmtSigned(r, digits)}
    </span>
  );
}

export function Sparkline({ values, width = 96, height = 26 }: { values: unknown; width?: number; height?: number }) {
  const { theme } = useApp();
  const pts = Array.isArray(values) ? values.filter(isNum) : [];
  if (pts.length < 2) return <span className="muted">—</span>;
  const pad = 3;
  const x = (i: number) => pad + (i * (width - pad * 2 - 2)) / (pts.length - 1);
  const y = (v: number) => height - pad - (Math.max(0, Math.min(100, v)) / 100) * (height - pad * 2);
  const d = pts.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('');
  const last = pts[pts.length - 1];
  const c = riskColor(last, theme);
  return (
    <svg className="spark" width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Риск за ${pts.length} дней: от ${Math.round(pts[0])} до ${Math.round(last)}`}>
      <line x1={pad} x2={width - pad} y1={y(45)} y2={y(45)} className="spark-ref" />
      <path d={`${d}L${x(pts.length - 1).toFixed(1)},${height - pad}L${x(0).toFixed(1)},${height - pad}Z`} fill={c} opacity="0.13" />
      <path d={d} fill="none" stroke={c} strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={x(pts.length - 1)} cy={y(last)} r="2.6" fill={c} className="spark-dot" />
    </svg>
  );
}

// --- подсветка слов ------------------------------------------------------

const norm = (s: string) => s.toLowerCase().replace(/ё/g, 'е');
const isWordChar = (ch: string | undefined) => !!ch && /[\p{L}\p{N}]/u.test(ch);

/** Диапазоны слов, начинающихся с одного из терминов (без учёта регистра и ё/е). */
export function highlightRanges(text: string, terms: string[]): [number, number][] {
  const t = norm(text);
  const ranges: [number, number][] = [];
  for (const raw of terms) {
    const full = norm(String(raw ?? '').trim());
    if (full.length < 2) continue;
    // лемма не всегда является началом словоформы — пробуем чуть более короткую основу
    const variants = [full];
    if (full.length >= 5) variants.push(full.slice(0, -1));
    if (full.length >= 6) variants.push(full.slice(0, -2));
    for (const term of variants) {
      let found = false;
      let from = 0;
      for (;;) {
        const i = t.indexOf(term, from);
        if (i < 0) break;
        from = i + 1;
        if (isWordChar(t[i - 1])) continue;
        let end = i + term.length;
        while (end < t.length && (isWordChar(t[end]) || (t[end] === '-' && isWordChar(t[end + 1])))) end++;
        ranges.push([i, end]);
        found = true;
      }
      if (found) break;
    }
  }
  ranges.sort((a, b) => a[0] - b[0] || b[1] - a[1]);
  const merged: [number, number][] = [];
  for (const r of ranges) {
    const last = merged[merged.length - 1];
    if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]);
    else merged.push([r[0], r[1]]);
  }
  return merged;
}

export function Highlight({ text, terms }: { text: string | null | undefined; terms: (string | null | undefined)[] }) {
  const safe = typeof text === 'string' ? text : '';
  const parts = useMemo(() => {
    const clean = terms.filter((x): x is string => typeof x === 'string' && x.length > 0);
    const ranges = highlightRanges(safe, clean);
    const out: ReactNode[] = [];
    let pos = 0;
    ranges.forEach(([a, b], i) => {
      if (a > pos) out.push(safe.slice(pos, a));
      out.push(<mark key={i}>{safe.slice(a, b)}</mark>);
      pos = b;
    });
    if (pos < safe.length) out.push(safe.slice(pos));
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [safe, terms.join('|')]);
  if (!safe.trim()) return <span className="muted">(пустой текст)</span>;
  return <>{parts}</>;
}

export function FactTags({ facts }: { facts: Partial<AppealFacts> | null | undefined }) {
  if (!facts) return null;
  const tags: { k: string; label: string; warn?: boolean }[] = [];
  if (isNum(facts.duration_days)) tags.push({ k: 'd', label: `длится ${fmtNum(facts.duration_days)} дн.` });
  if (facts.place) tags.push({ k: 'p', label: `место: ${facts.place}` });
  if (facts.repeat) tags.push({ k: 'r', label: 'повторное' });
  if (facts.danger) tags.push({ k: 'g', label: 'опасность', warn: true });
  if (facts.vulnerable) tags.push({ k: 'v', label: 'уязвимые жильцы' });
  if (facts.escalation) tags.push({ k: 'e', label: 'грозит жаловаться выше', warn: true });
  if (facts.blames_uk) tags.push({ k: 'u', label: 'упрёк УК' });
  if (!tags.length) return null;
  return (
    <span className="facts">
      {tags.map((t) => (
        <span key={t.k} className={`fact${t.warn ? ' warn' : ''}`}>
          {t.label}
        </span>
      ))}
    </span>
  );
}

/** Полоска уверенности 0..1. */
export function Conf({ value, low = 0.45 }: { value: unknown; low?: number }) {
  if (!isNum(value)) return <span className="muted">—</span>;
  const v = Math.max(0, Math.min(1, value));
  return (
    <span className={`conf${v < low ? ' low' : ''}`} title={`Уверенность ${Math.round(v * 100)} %`}>
      <span className="conf-bar">
        <i style={{ width: `${v * 100}%` }} />
      </span>
      <span className="conf-num">{Math.round(v * 100)}</span>
    </span>
  );
}

export function Select({
  value,
  onChange,
  options,
  label,
  all,
}: {
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
  label: string;
  all: string;
}) {
  return (
    <label className={`select${value ? ' active' : ''}`}>
      <span className="select-label">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{all}</option>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function Segmented<T extends string>({ value, onChange, options, label }: { value: T; onChange: (v: T) => void; options: { value: T; label: string; title?: string }[]; label?: string }) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} className={o.value === value ? 'on' : ''} onClick={() => onChange(o.value)} title={o.title} aria-pressed={o.value === value}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Pager({ offset, limit, total, onChange }: { offset: number; limit: number; total: number; onChange: (offset: number) => void }) {
  if (total <= limit && offset === 0) return null;
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(total, offset + limit);
  return (
    <div className="pager">
      <button className="btn btn-small" disabled={offset <= 0} onClick={() => onChange(Math.max(0, offset - limit))}>
        Назад
      </button>
      <span className="num">
        {from}–{to} из {fmtNum(total)}
      </span>
      <button className="btn btn-small" disabled={to >= total} onClick={() => onChange(offset + limit)}>
        Дальше
      </button>
    </div>
  );
}
