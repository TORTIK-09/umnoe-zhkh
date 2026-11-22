// Собственные SVG-графики: линии во времени, столбцы, полосы вкладов.
import { useMemo, useState } from 'react';
import type { CSSProperties, MouseEvent as RMouseEvent, ReactNode } from 'react';
import { fmtNum, isNum } from './lib';
import { useSize } from './state';

export interface Series {
  key: string;
  name: string;
  color: string;
  values: (number | null | undefined)[];
  dashed?: boolean;
  area?: boolean;
  step?: boolean;
}
export interface Marker {
  index: number;
  label: string;
  color: string;
  dashed?: boolean;
}
export interface Band {
  from: number;
  to: number;
  color: string;
  label?: string;
}

function niceMax(v: number): number {
  if (!(v > 0)) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  const f = v / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
}

export function Legend({ items }: { items: { name: string; color: string; dashed?: boolean }[] }) {
  return (
    <div className="legend">
      {items.map((s) => (
        <span key={s.name} className="legend-item">
          <svg width="22" height="8" aria-hidden="true">
            <line x1="1" x2="21" y1="4" y2="4" stroke={s.color} strokeWidth="2.2" strokeDasharray={s.dashed ? '5 3' : undefined} strokeLinecap="round" />
          </svg>
          {s.name}
        </span>
      ))}
    </div>
  );
}

/**
 * Линейный график по общей оси X (индексы точек). Наведение управляется снаружи,
 * чтобы два графика друг под другом показывали одну и ту же дату.
 */
export function TimeChart({
  labels,
  series,
  height = 180,
  yMax,
  yFmt = (v) => fmtNum(v),
  xFmt = (s) => s,
  xTip,
  markers = [],
  bands = [],
  hover,
  onHover,
  showX = true,
  legend,
  title,
}: {
  labels: string[];
  series: Series[];
  height?: number;
  yMax?: number;
  yFmt?: (v: number) => string;
  xFmt?: (label: string) => string;
  xTip?: (label: string) => string;
  markers?: Marker[];
  bands?: Band[];
  hover?: number | null;
  onHover?: (i: number | null) => void;
  showX?: boolean;
  legend?: boolean;
  title?: string;
}) {
  const [ref, width] = useSize<HTMLDivElement>();
  const [own, setOwn] = useState<number | null>(null);
  const hi = hover !== undefined ? hover : own;
  const setHi = onHover ?? setOwn;
  const n = labels.length;
  const m = { l: 40, r: 14, t: markers.length ? 30 : 10, b: showX ? 22 : 6 };
  const W = Math.max(120, width);
  const iw = W - m.l - m.r;
  const ih = height - m.t - m.b;
  const max = useMemo(() => {
    if (isNum(yMax)) return yMax;
    let mx = 0;
    for (const s of series) for (const v of s.values) if (isNum(v) && v > mx) mx = v;
    return niceMax(mx * 1.08);
  }, [series, yMax]);
  const x = (i: number) => m.l + (n <= 1 ? iw / 2 : (i * iw) / (n - 1));
  const y = (v: number) => m.t + ih - (Math.max(0, Math.min(max, v)) / max) * ih;

  const paths = useMemo(
    () =>
      series.map((s) => {
        let d = '';
        let pen = false;
        let first = -1;
        let last = -1;
        let prevY = 0;
        for (let i = 0; i < n; i++) {
          const v = s.values[i];
          if (!isNum(v)) {
            pen = false;
            continue;
          }
          const px = x(i).toFixed(1);
          const py = y(v);
          if (!pen) d += `M${px},${py.toFixed(1)}`;
          else if (s.step) d += `L${px},${prevY.toFixed(1)}L${px},${py.toFixed(1)}`;
          else d += `L${px},${py.toFixed(1)}`;
          prevY = py;
          pen = true;
          if (first < 0) first = i;
          last = i;
        }
        const area = s.area && first >= 0 ? `${d}L${x(last).toFixed(1)},${(m.t + ih).toFixed(1)}L${x(first).toFixed(1)},${(m.t + ih).toFixed(1)}Z` : null;
        return { d, area, last };
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [series, n, W, height, max],
  );

  const yTicks = (Number.isInteger(max / 4) || max <= 1 ? [0, 0.25, 0.5, 0.75, 1] : [0, 0.5, 1]).map((f) => f * max);
  const xTicks = useMemo(() => {
    if (n === 0) return [];
    const count = Math.max(2, Math.min(n, Math.floor(iw / 86)));
    // длинный ряд по дням: подписи ставим на первые числа месяцев, а не «где придётся»
    if (n > 45 && /^\d{4}-\d{2}-\d{2}/.test(labels[0] ?? '')) {
      const starts: number[] = [];
      for (let i = 1; i < n; i++) if ((labels[i] ?? '').slice(0, 7) !== (labels[i - 1] ?? '').slice(0, 7)) starts.push(i);
      if (starts.length >= 2) {
        const every = Math.ceil(starts.length / count);
        return starts.filter((_, k) => k % every === 0);
      }
    }
    const out = new Set<number>();
    for (let k = 0; k < count; k++) out.add(Math.round((k * (n - 1)) / Math.max(1, count - 1)));
    // одинаковые соседние подписи («май 25», «май 25») не повторяем
    let prev: string | null = null;
    return [...out].filter((i) => {
      const t = xFmt(labels[i] ?? '');
      const keep = t !== prev;
      prev = t;
      return keep;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [n, iw, labels]);

  const onMove = (e: RMouseEvent<SVGSVGElement>) => {
    if (n === 0) return;
    const r = e.currentTarget.getBoundingClientRect();
    const px = e.clientX - r.left - m.l;
    const i = Math.round((px / Math.max(1, iw)) * (n - 1));
    setHi(Math.max(0, Math.min(n - 1, i)));
  };
  const tipLeft = hi !== null && hi !== undefined ? x(hi) : 0;
  const flip = tipLeft > W * 0.62;
  // подписи маркеров раскладываем по строкам, чтобы не слипались
  const placed = useMemo(() => {
    const sorted = markers.filter((mk) => mk.index >= 0 && mk.index < n).sort((a, b) => a.index - b.index);
    let lastRight = -Infinity;
    return sorted.map((mk) => {
      const cx = x(mk.index);
      const w = mk.label.length * 6.2 + 8;
      const right = cx + w > W - 4;
      const left = right ? cx - w : cx;
      const row = left < lastRight + 6 ? 1 : 0;
      if (row === 0) lastRight = left + w;
      return { ...mk, cx, right, row };
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [markers, n, W]);

  return (
    <div className="chart" ref={ref}>
      {legend && series.length > 1 && <Legend items={series} />}
      {width > 0 && (
        <svg width={W} height={height} onMouseMove={onMove} onMouseLeave={() => setHi(null)} role="img" aria-label={title ?? series.map((s) => s.name).join(', ')}>
          {bands.map((b, i) => (
            <rect key={i} x={m.l} width={iw} y={y(b.to)} height={Math.max(0, y(b.from) - y(b.to))} fill={b.color} opacity="0.07" />
          ))}
          {yTicks.map((v, i) => (
            <g key={i}>
              <line x1={m.l} x2={W - m.r} y1={y(v)} y2={y(v)} className={i === 0 ? 'axis' : 'grid'} />
              <text x={m.l - 6} y={y(v) + 3.5} textAnchor="end" className="tick">
                {yFmt(v)}
              </text>
            </g>
          ))}
          {showX &&
            xTicks.map((i) => (
              <text key={i} x={x(i)} y={height - 6} textAnchor={i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle'} className="tick">
                {xFmt(labels[i] ?? '')}
              </text>
            ))}
          {series.map((s, k) => paths[k].area && <path key={`a${s.key}`} d={paths[k].area ?? ''} fill={s.color} opacity="0.1" />)}
          {series.map((s, k) => (
            <path key={s.key} d={paths[k].d} fill="none" stroke={s.color} strokeWidth="2" strokeDasharray={s.dashed ? '5 4' : undefined} strokeLinejoin="round" strokeLinecap="round" />
          ))}
          {placed.map((mk, i) => (
            <g key={i}>
              <line x1={mk.cx} x2={mk.cx} y1={mk.row ? 16 : 4} y2={m.t + ih} stroke={mk.color} strokeWidth="1.5" strokeDasharray={mk.dashed ? '3 3' : undefined} />
              <text x={mk.right ? mk.cx - 5 : mk.cx + 5} y={mk.row ? 26 : 12} textAnchor={mk.right ? 'end' : 'start'} className="marker-label" fill={mk.color}>
                {mk.label}
              </text>
            </g>
          ))}
          {hi !== null && hi !== undefined && hi < n && (
            <g pointerEvents="none">
              <line x1={x(hi)} x2={x(hi)} y1={m.t} y2={m.t + ih} className="crosshair" />
              {series.map((s) => {
                const v = s.values[hi];
                return isNum(v) ? <circle key={s.key} cx={x(hi)} cy={y(v)} r="4" fill={s.color} className="dot-ring" /> : null;
              })}
            </g>
          )}
        </svg>
      )}
      {hi !== null && hi !== undefined && hi < n && width > 0 && (
        <div className="tip" style={{ left: flip ? undefined : tipLeft + 12, right: flip ? W - tipLeft + 12 : undefined, top: m.t }}>
          <div className="tip-title">{(xTip ?? xFmt)(labels[hi] ?? '')}</div>
          {series.map((s) => (
            <div key={s.key} className="tip-row">
              <svg width="14" height="6" aria-hidden="true">
                <line x1="0" x2="14" y1="3" y2="3" stroke={s.color} strokeWidth="2.2" strokeDasharray={s.dashed ? '4 2' : undefined} />
              </svg>
              <span>{s.name}</span>
              <b>{isNum(s.values[hi]) ? yFmt(s.values[hi] as number) : '—'}</b>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** Вертикальные столбцы (гистограмма опережения). */
export function Bars({ data, color, height = 170, highlight, unit = '' }: { data: { label: string; value: number }[]; color: string; height?: number; highlight?: (label: string) => boolean; unit?: string }) {
  const [ref, width] = useSize<HTMLDivElement>();
  const [hi, setHi] = useState<number | null>(null);
  const W = Math.max(160, width);
  const m = { l: 8, r: 8, t: 20, b: 24 };
  const max = Math.max(1, ...data.map((d) => (isNum(d.value) ? d.value : 0)));
  const slot = (W - m.l - m.r) / Math.max(1, data.length);
  const bw = Math.min(46, slot - 4);
  const ih = height - m.t - m.b;
  return (
    <div className="chart" ref={ref}>
      {width > 0 && (
        <svg width={W} height={height} role="img" aria-label="Распределение">
          <line x1={m.l} x2={W - m.r} y1={m.t + ih} y2={m.t + ih} className="axis" />
          {data.map((d, i) => {
            const v = isNum(d.value) ? d.value : 0;
            const h = (v / max) * ih;
            const cx = m.l + slot * i + slot / 2;
            const dim = highlight ? !highlight(d.label) : false;
            return (
              <g key={i} onMouseEnter={() => setHi(i)} onMouseLeave={() => setHi(null)}>
                <rect x={m.l + slot * i} y={m.t} width={slot} height={ih + m.b} fill="transparent" />
                <path
                  d={`M${cx - bw / 2},${m.t + ih}V${m.t + ih - h + Math.min(4, h)}q0,-${Math.min(4, h)} ${Math.min(4, h)},-${Math.min(4, h)}H${cx + bw / 2 - Math.min(4, h)}q${Math.min(4, h)},0 ${Math.min(4, h)},${Math.min(4, h)}V${m.t + ih}Z`}
                  fill={color}
                  opacity={dim ? 0.38 : hi === null || hi === i ? 1 : 0.7}
                />
                <text x={cx} y={m.t + ih - h - 5} textAnchor="middle" className="bar-val">
                  {fmtNum(v)}
                </text>
                <text x={cx} y={height - 7} textAnchor="middle" className="tick">
                  {d.label}
                </text>
              </g>
            );
          })}
        </svg>
      )}
      {hi !== null && data[hi] && (
        <div className="tip" style={{ left: Math.min(W - 150, m.l + slot * hi + slot / 2 + 10), top: 0 }}>
          <div className="tip-title">
            {data[hi].label} {unit}
          </div>
          <div className="tip-row">
            <span>домов</span>
            <b>{fmtNum(data[hi].value)}</b>
          </div>
        </div>
      )}
    </div>
  );
}

/** Горизонтальные полосы вкладов: положительные вправо, отрицательные влево от нуля. */
export function ContributionBars({
  items,
  posColor,
  negColor,
}: {
  items: { key: string; label: string; text?: string; value?: number | null; contribution: number }[];
  posColor: string;
  negColor: string;
}) {
  const maxPos = Math.max(0, ...items.map((i) => (isNum(i.contribution) ? i.contribution : 0)));
  const maxNeg = Math.max(0, ...items.map((i) => (isNum(i.contribution) ? -i.contribution : 0)));
  const span = maxPos + maxNeg || 1;
  const zero = (maxNeg / span) * 100;
  return (
    <div className="contrib" style={{ '--zero': `${zero}%` } as CSSProperties}>
      {items.map((it) => {
        const c = isNum(it.contribution) ? it.contribution : 0;
        const w = (Math.abs(c) / span) * 100;
        return (
          <div className="contrib-row" key={it.key} title={isNum(it.value) ? `Значение признака: ${fmtNum(it.value, 2)}` : undefined}>
            <div className="contrib-label">
              <span>{it.label}</span>
              {it.text && <small>{it.text}</small>}
            </div>
            <div className="contrib-track">
              <i className="contrib-zero" />
              {c !== 0 && (
                <i
                  className={`contrib-bar ${c > 0 ? 'pos' : 'neg'}`}
                  style={{
                    left: c > 0 ? `${zero}%` : `${zero - w}%`,
                    width: `max(2px, ${w}%)`,
                    background: c > 0 ? posColor : negColor,
                  }}
                />
              )}
            </div>
            <div className={`contrib-val num ${c > 0 ? 'pos' : c < 0 ? 'neg' : ''}`}>{c === 0 ? '0' : `${c > 0 ? '+' : '−'}${fmtNum(Math.abs(c), 2)}`}</div>
          </div>
        );
      })}
    </div>
  );
}

/** Сравнение одной метрики у нескольких подходов — горизонтальные полосы с подписью значения. */
export function CompareBars({ rows, max = 1, fmt }: { rows: { name: string; value: number | null | undefined; color: string; strong?: boolean }[]; max?: number; fmt: (v: number) => string }) {
  return (
    <div className="cmp">
      {rows.map((r) => (
        <div className={`cmp-row${r.strong ? ' strong' : ''}`} key={r.name}>
          <span className="cmp-name">{r.name}</span>
          <span className="cmp-track">
            <i style={{ width: `${isNum(r.value) ? Math.max(0, Math.min(1, r.value / max)) * 100 : 0}%`, background: r.color }} />
          </span>
          <span className="cmp-val num">{isNum(r.value) ? fmt(r.value) : '—'}</span>
        </div>
      ))}
    </div>
  );
}

export function Stat({ label, value, sub, accent }: { label: ReactNode; value: ReactNode; sub?: ReactNode; accent?: boolean }) {
  return (
    <div className={`stat${accent ? ' accent' : ''}`}>
      <div className="stat-label">{label}</div>
      <div className="stat-value num">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  );
}
