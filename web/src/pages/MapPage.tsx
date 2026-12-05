// Экран «Карта»: схема города, дома цветом по риску, сетевые аварии контуром.
import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties, PointerEvent as RPointerEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api';
import type { MapDay, MapStatic, NetIncident, Status } from '../api';
import { arr, fmtDayMonth, fmtNum, isNum, NET_KIND_LABEL, normStatus, plural, riskColor, scopeLabel, STATUS_COLOR, STATUSES, type Theme } from '../lib';
import { useApi, useApp, useSize } from '../state';
import { Async, Card, RiskNum, ScopeChip, StatusChip } from '../ui';
import { RegionMap } from './RegionMap';

type HouseGeo = MapStatic['houses'][number];
type HouseDay = MapDay['houses'][number];
interface View {
  k: number;
  x: number;
  y: number;
}

function hull(points: [number, number][]): [number, number][] {
  const p = [...points].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (p.length < 3) return p;
  const cross = (o: [number, number], a: [number, number], b: [number, number]) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower: [number, number][] = [];
  for (const q of p) {
    while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], q) <= 0) lower.pop();
    lower.push(q);
  }
  const upper: [number, number][] = [];
  for (let i = p.length - 1; i >= 0; i--) {
    const q = p[i];
    while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], q) <= 0) upper.pop();
    upper.push(q);
  }
  return lower.slice(0, -1).concat(upper.slice(0, -1));
}
/** Контур вокруг группы домов с отступом и скруглением. */
function paddedHull(rects: HouseGeo[], pad: number): [number, number][] {
  const pts: [number, number][] = [];
  for (const r of rects) {
    const corners: [number, number][] = [
      [r.x, r.y],
      [r.x + r.w, r.y],
      [r.x, r.y + r.h],
      [r.x + r.w, r.y + r.h],
    ];
    for (const [cx, cy] of corners) {
      for (let a = 0; a < 8; a++) pts.push([cx + Math.cos((a * Math.PI) / 4) * pad, cy + Math.sin((a * Math.PI) / 4) * pad]);
    }
  }
  return hull(pts);
}

const HousesLayer = memo(function HousesLayer({
  houses,
  day,
  theme,
  only,
}: {
  houses: HouseGeo[];
  day: Map<number, HouseDay>;
  theme: Theme;
  only: Status | null;
}) {
  return (
    <g className="map-houses">
      {houses.map((h) => {
        const d = day.get(h.house_id);
        const st = d ? normStatus(d.status) : null;
        const dim = only !== null && st !== only;
        const hot = st === 'риск' || st === 'системная';
        return (
          <rect
            key={h.house_id}
            data-id={h.house_id}
            x={h.x}
            y={h.y}
            width={h.w}
            height={h.h}
            rx={1.2}
            fill={d ? riskColor(d.risk, theme) : 'var(--line)'}
            opacity={dim ? 0.18 : 1}
            className={`mh${hot ? ' hot' : ''}${d?.scope === 'network' ? ' net' : ''}`}
          />
        );
      })}
    </g>
  );
});

function MapCanvas({
  geo,
  day,
  networks,
  only,
  focusNet,
  setFocusNet,
}: {
  geo: MapStatic;
  day: Map<number, HouseDay>;
  networks: NetIncident[];
  only: Status | null;
  focusNet: string | null;
  setFocusNet: (id: string | null) => void;
}) {
  const { theme } = useApp();
  const nav = useNavigate();
  const [ref, W, H] = useSize<HTMLDivElement>();
  const svgRef = useRef<SVGSVGElement>(null);
  const [view, setView] = useState<View>({ k: 1, x: 0, y: 0 });
  const [hover, setHover] = useState<{ id: number; px: number; py: number } | null>(null);
  const drag = useRef<{ sx: number; sy: number; vx: number; vy: number; moved: boolean } | null>(null);
  const mw = isNum(geo.width) && geo.width > 0 ? geo.width : 1000;
  const mh = isNum(geo.height) && geo.height > 0 ? geo.height : 700;
  // снизу поверх карты лежат кнопки масштаба — оставляем под них полосу
  const Hfit = Math.max(1, H - 38);
  const fit = W > 0 && H > 0 ? Math.min(W / mw, Hfit / mh) : 1;
  const ox = (W - mw * fit) / 2;
  const oy = (Hfit - mh * fit) / 2;
  const s = fit * view.k;

  const houses = arr(geo.houses);
  const byId = useMemo(() => new Map(houses.map((h) => [h.house_id, h])), [houses]);

  const clampView = useCallback(
    (v: View): View => {
      const k = Math.max(1, Math.min(12, v.k));
      const maxX = W * 0.5;
      const minX = -(mw * fit * k) + W * 0.5 - ox;
      const maxY = H * 0.5;
      const minY = -(mh * fit * k) + H * 0.5 - oy;
      return { k, x: Math.max(minX, Math.min(maxX, v.x)), y: Math.max(minY, Math.min(maxY, v.y)) };
    },
    [W, H, mw, mh, fit, ox, oy],
  );
  const zoomAt = useCallback(
    (factor: number, px: number, py: number) => {
      setView((v) => {
        const k = Math.max(1, Math.min(12, v.k * factor));
        const f = k / v.k;
        if (k === 1) return { k: 1, x: 0, y: 0 };
        return clampView({ k, x: px - ox - (px - ox - v.x) * f, y: py - oy - (py - oy - v.y) * f });
      });
    },
    [clampView, ox, oy],
  );

  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(Math.exp(-e.deltaY * 0.0016), e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [zoomAt]);

  const focusOn = useCallback(
    (ids: number[]) => {
      const rs = ids.map((id) => byId.get(id)).filter((x): x is HouseGeo => !!x);
      if (!rs.length || W === 0) return;
      const x0 = Math.min(...rs.map((r) => r.x));
      const x1 = Math.max(...rs.map((r) => r.x + r.w));
      const y0 = Math.min(...rs.map((r) => r.y));
      const y1 = Math.max(...rs.map((r) => r.y + r.h));
      const k = Math.max(1, Math.min(6, Math.min(W / ((x1 - x0 + 160) * fit), H / ((y1 - y0 + 160) * fit))));
      const cx = (x0 + x1) / 2;
      const cy = (y0 + y1) / 2;
      setView(clampView({ k, x: W / 2 - ox - cx * fit * k, y: H / 2 - oy - cy * fit * k }));
    },
    [byId, W, H, fit, ox, oy, clampView],
  );
  useEffect(() => {
    if (focusNet === null) return;
    const n = networks.find((x) => String(x.net_id) === focusNet);
    if (n) focusOn(arr(n.houses));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusNet]);

  const hulls = useMemo(
    () =>
      networks
        .map((n) => {
          const rs = arr(n.houses)
            .map((id) => byId.get(id))
            .filter((x): x is HouseGeo => !!x);
          if (!rs.length) return null;
          const pts = paddedHull(rs, 9);
          const top = pts.reduce((a, b) => (b[1] < a[1] ? b : a), pts[0]);
          const cx = pts.reduce((a, b) => a + b[0], 0) / pts.length;
          return { n, d: `M${pts.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join('L')}Z`, lx: cx, ly: top[1] - 4 };
        })
        .filter((x): x is NonNullable<typeof x> => x !== null),
    [networks, byId],
  );

  const onPointerDown = (e: RPointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    drag.current = { sx: e.clientX, sy: e.clientY, vx: view.x, vy: view.y, moved: false };
  };
  const onPointerMove = (e: RPointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (d) {
      const dx = e.clientX - d.sx;
      const dy = e.clientY - d.sy;
      if (!d.moved && Math.hypot(dx, dy) > 4) {
        d.moved = true;
        try {
          e.currentTarget.setPointerCapture(e.pointerId);
        } catch {
          /* не критично */
        }
      }
      if (d.moved) {
        setHover(null);
        setView((v) => clampView({ k: v.k, x: d.vx + dx, y: d.vy + dy }));
        return;
      }
    }
    const t = e.target as Element;
    const idAttr = t.getAttribute?.('data-id');
    if (idAttr) {
      const r = e.currentTarget.getBoundingClientRect();
      setHover({ id: Number(idAttr), px: e.clientX - r.left, py: e.clientY - r.top });
    } else if (hover) setHover(null);
  };
  const onPointerUp = (e: RPointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    drag.current = null;
    if (d && d.moved) return;
    const idAttr = (e.target as Element).getAttribute?.('data-id');
    if (idAttr) nav(`/house/${idAttr}`);
  };

  const hv = hover ? byId.get(hover.id) : undefined;
  const hd = hover ? day.get(hover.id) : undefined;
  const showStreets = s > 1.45;
  const px = (n: number) => n / s; // размер в пикселях экрана → единицы карты

  return (
    <div className="map-canvas" ref={ref}>
      {W > 0 && (
        <svg
          ref={svgRef}
          width={W}
          height={H}
          className={`map-svg${drag.current?.moved ? ' dragging' : ''}`}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerLeave={() => {
            drag.current = null;
            setHover(null);
          }}
          onDoubleClick={(e) => {
            const r = e.currentTarget.getBoundingClientRect();
            zoomAt(1.8, e.clientX - r.left, e.clientY - r.top);
          }}
          role="img"
          aria-label="Схема города: дома окрашены по риску"
        >
          <g transform={`translate(${ox + view.x},${oy + view.y}) scale(${s})`}>
            {arr(geo.districts).map((d) => (
              <g key={d.name}>
                <rect x={d.x} y={d.y} width={d.w} height={d.h} rx={px(6)} className="map-district" />
                <text x={d.x + px(2)} y={d.y - px(5)} fontSize={px(11.5)} className="map-district-label">
                  {String(d.name ?? '').toUpperCase()}
                </text>
              </g>
            ))}
            {arr(geo.streets).map((st, i) => {
              const vertical = Math.abs(st.x2 - st.x1) < Math.abs(st.y2 - st.y1);
              const cx = (st.x1 + st.x2) / 2;
              const cy = (st.y1 + st.y2) / 2;
              return (
                <g key={i}>
                  <line x1={st.x1} y1={st.y1} x2={st.x2} y2={st.y2} className="map-street" />
                  {showStreets && st.name && (
                    <text
                      x={vertical ? cx : st.x1 + px(6)}
                      y={vertical ? st.y1 + px(8) : cy}
                      fontSize={px(9.5)}
                      className="map-street-label"
                      transform={vertical ? `rotate(90 ${cx} ${st.y1 + px(8)})` : undefined}
                      dy={px(3.2)}
                    >
                      {st.name}
                    </text>
                  )}
                </g>
              );
            })}
            {hulls.map((h) => (
              <path key={String(h.n.net_id)} d={h.d} className={`map-hull${focusNet === String(h.n.net_id) ? ' focus' : ''}`} />
            ))}
            <HousesLayer houses={houses} day={day} theme={theme} only={only} />
            {hulls
              .filter((h) => hulls.length <= 4 || s > 1.45 || focusNet === String(h.n.net_id))
              .map((h) => (
              <g key={`l${String(h.n.net_id)}`} className="map-hull-label" transform={`translate(${h.lx},${h.ly}) scale(${1 / s})`}>
                <text textAnchor="middle" y={-4}>
                  {`${h.n.topic_name || 'Сеть'} · узел ${String(h.n.node_id ?? '')}`}
                </text>
              </g>
            ))}
            {hv && <rect x={hv.x - px(2.5)} y={hv.y - px(2.5)} width={hv.w + px(5)} height={hv.h + px(5)} rx={px(3)} className="map-hover" pointerEvents="none" />}
          </g>
        </svg>
      )}
      <div className="map-zoom">
        <button onClick={() => zoomAt(1.5, W / 2, H / 2)} aria-label="Приблизить" title="Приблизить">
          +
        </button>
        <button onClick={() => zoomAt(1 / 1.5, W / 2, H / 2)} aria-label="Отдалить" title="Отдалить">
          −
        </button>
        <button
          onClick={() => {
            setView({ k: 1, x: 0, y: 0 });
            setFocusNet(null);
          }}
          aria-label="Показать весь город"
          title="Показать весь город"
          className="fit"
        >
          весь город
        </button>
      </div>
      {hover && hv && (
        <div className="tip map-tip" style={{ left: hover.px > W - 280 ? undefined : hover.px + 14, right: hover.px > W - 280 ? W - hover.px + 14 : undefined, top: Math.min(Math.max(8, hover.py + 12), Math.max(8, H - 120)) } as CSSProperties}>
          <div className="tip-title">{hv.address || `Дом ${hv.house_id}`}</div>
          {hd ? (
            <div className="map-tip-row">
              <RiskNum risk={hd.risk} />
              <StatusChip status={hd.status} small />
              <ScopeChip scope={hd.scope} small />
            </div>
          ) : (
            <div className="muted">нет данных на эту дату</div>
          )}
        </div>
      )}
    </div>
  );
}

/** Настоящие данные — карта области по границам округов; вымышленный город — условная схема. */
export function MapPage({ canOpenHouse = true }: { canOpenHouse?: boolean }) {
  const { meta } = useApp();
  return meta.map_kind === 'region' ? <RegionMap canOpenHouse={canOpenHouse} /> : <SchemeMap />;
}

function SchemeMap() {
  const { date, theme, mode } = useApp();
  const geoQ = useApi<MapStatic>(() => api.mapStatic(), []);
  const dayQ = useApi<MapDay>(() => api.map(date, mode), [date, mode]);
  const [only, setOnly] = useState<Status | null>(null);
  const [focusNet, setFocusNet] = useState<string | null>(null);

  const dayMap = useMemo(() => new Map(arr(dayQ.data?.houses).map((h) => [h.house_id, h])), [dayQ.data]);
  const networks = arr(dayQ.data?.networks);
  const counts = useMemo(() => {
    const c: Record<Status, number> = { норма: 0, наблюдение: 0, риск: 0, системная: 0 };
    for (const h of arr(dayQ.data?.houses)) {
      const s = normStatus(h.status);
      if (s) c[s] += 1;
    }
    return c;
  }, [dayQ.data]);
  const totalHouses = arr(dayQ.data?.houses).length;
  const addr = useMemo(() => new Map(arr(geoQ.data?.houses).map((h) => [h.house_id, h.address])), [geoQ.data]);
  const top = useMemo(
    () =>
      [...arr(dayQ.data?.houses)]
        .filter((h) => isNum(h.risk))
        .sort((a, b) => b.risk - a.risk)
        .slice(0, 8),
    [dayQ.data],
  );

  return (
    <div className="page page-map">
      <header className="work-page-heading">
        <h1>Карта домов</h1>
      </header>
      <Card className="map-card" pad={false}>
        <Async q={geoQ} rows={10} isEmpty={(g) => arr(g.houses).length === 0} emptyTitle="Схема города пуста" emptyText="Сервер не вернул ни одного дома.">
          {(geo) => <MapCanvas geo={geo} day={dayMap} networks={networks} only={only} focusNet={focusNet} setFocusNet={setFocusNet} />}
        </Async>
      </Card>
      <aside className="map-side">
        <Card title="Риск домов">
          <div className="ramp">
            <div className="ramp-bar" style={{ background: `linear-gradient(90deg, ${[0, 14, 32, 57, 84, 100].map((v) => `${riskColor(v, theme)} ${v}%`).join(', ')})` }} />
            <div className="ramp-ticks num">
              <span style={{ left: '0%' }}>0</span>
              <span style={{ left: '20%' }}>20</span>
              <span style={{ left: '45%' }}>45</span>
              <span style={{ left: '70%' }}>70</span>
              <span style={{ left: '100%' }}>100</span>
            </div>
          </div>
          <Async q={dayQ} compact rows={4}>
            {() => (
              <ul className="status-counts">
                {STATUSES.map((s) => (
                  <li key={s}>
                    <button className={only === s ? 'on' : ''} onClick={() => setOnly(only === s ? null : s)} aria-pressed={only === s}>
                      <i style={{ background: STATUS_COLOR[theme][s] }} />
                      <span>{s}</span>
                      <span className="sc-track">
                        <b style={{ width: `${totalHouses ? (counts[s] / totalHouses) * 100 : 0}%`, background: STATUS_COLOR[theme][s] }} />
                      </span>
                      <span className="num">{fmtNum(counts[s])}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Async>
        </Card>

        <Card title="Сетевые аварии" pad={false}>
          <Async q={dayQ} compact rows={3} isEmpty={(d) => arr(d.networks).length === 0} emptyTitle="Сетевых аварий нет" emptyText="На эту дату дома не объединены в сетевые инциденты.">
            {(d) => (
              <ul className="netlist clickable">
                {arr(d.networks).map((n) => {
                  const hs = arr(n.houses).length;
                  const id = String(n.net_id);
                  return (
                    <li key={id} className={focusNet === id ? 'on' : ''}>
                      <button onClick={() => setFocusNet(focusNet === id ? null : id)} title="Показать на карте">
                        <div className="net-head">
                          <b>{n.topic_name || n.topic || 'Авария'}</b>
                          <span className="net-kind">
                            {NET_KIND_LABEL[n.kind] ?? n.kind ?? 'сеть'} · узел {String(n.node_id ?? '—')}
                          </span>
                        </div>
                        <div className="net-meta">
                          <span className="num">
                            {fmtDayMonth(n.started)} – {fmtDayMonth(n.last)}
                          </span>
                          <span>
                            <b className="num">{hs}</b> {plural(hs, 'дом', 'дома', 'домов')}
                          </span>
                          <span>
                            <b className="num">{fmtNum(n.appeals)}</b> обр.
                          </span>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </Async>
        </Card>

        <Card title="Самый высокий риск" pad={false}>
          <Async q={dayQ} compact rows={5} isEmpty={() => top.length === 0} emptyTitle="Нет домов">
            {() => (
              <ul className="toplist">
                {top.map((h) => (
                  <li key={h.house_id}>
                    <RiskNum risk={h.risk} />
                    <Link to={`/house/${h.house_id}`}>{addr.get(h.house_id) ?? `Дом ${h.house_id}`}</Link>
                    <span className="muted">{scopeLabel(h.scope)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Async>
        </Card>
      </aside>
    </div>
  );
}
