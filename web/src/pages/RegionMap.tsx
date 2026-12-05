// Карта Калининградской области (спека 5, пункт 13): границы 22 округов и дома по настоящим координатам.
// Издалека — округа цветом по числу открытых заявок, вблизи — дома точками. Отрисовка своя, без внешних
// плиток: сервер отдаёт готовые x, y (проекция Меркатора), поэтому карта работает в закрытой сети.
import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties, PointerEvent as RPointerEvent } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import type { MapRegion, MapRegionHouse, MapRegions } from '../api';
import { arr, fmtNum, isNum, plural, riskColor, type Theme } from '../lib';
import { useApi, useApp, useSize } from '../state';
import { Async, Card } from '../ui';

interface View {
  s: number; // пикселей экрана на единицу карты
  x: number;
  y: number;
}
type Box = [number, number, number, number];

const HOUSES_FROM = 2; // во сколько раз надо приблизить всю область, чтобы вместо заливки округов появились дома
const MAX_SCALE = 420;
const NEAR_RISK = new Set(['риск', 'системная']);

const shortName = (name: string) => name.replace(' округ', '');
const pct = (v: number) => `${(v * 100).toFixed(1).replace('.', ',')} %`;

/** Заливка округа: чем больше открытых заявок, тем плотнее цвет. Корень — чтобы Калининград не гасил остальных. */
function fillShare(open: number, max: number): number {
  if (!max || open <= 0) return 0;
  return 0.12 + 0.68 * Math.sqrt(open / max);
}
const fillOf = (share: number) => (share <= 0 ? 'var(--surface)' : `color-mix(in srgb, var(--accent) ${Math.round(share * 100)}%, var(--surface))`);

/** Дома одного округа. При сдвиге карты не перерисовывается: меняется только общий сдвиг слоя. */
const HousesLayer = memo(function HousesLayer({ houses, theme, r, selected }: { houses: MapRegionHouse[]; theme: Theme; r: number; selected: number | null }) {
  return (
    <g className="rm-houses">
      {houses.map((h) => {
        const approx = h.kind !== 'house';
        const hot = !!h.status && NEAR_RISK.has(h.status);
        return (
          <circle
            key={h.house_id}
            data-house={h.house_id}
            cx={h.x}
            cy={h.y}
            r={h.open_tasks ? r * 1.35 : r}
            fill={approx ? 'var(--surface)' : isNum(h.risk) ? riskColor(h.risk, theme) : 'var(--ink-3)'}
            stroke={approx ? (isNum(h.risk) ? riskColor(h.risk, theme) : 'var(--ink-3)') : undefined}
            className={`rmh${approx ? ' approx' : ''}${hot ? ' hot' : ''}${h.open_tasks ? ' open' : ''}${selected === h.house_id ? ' sel' : ''}`}
          />
        );
      })}
    </g>
  );
});

function Canvas({
  data,
  houses,
  need,
  selected,
  setSelected,
  focus,
}: {
  data: MapRegions;
  houses: Map<string, MapRegionHouse[]>;
  need: (names: string[]) => void;
  selected: { region: string | null; house: MapRegionHouse | null };
  setSelected: (v: { region: string | null; house: MapRegionHouse | null }) => void;
  focus: { name: string | null; n: number };
}) {
  const { theme } = useApp();
  const [ref, W, H] = useSize<HTMLDivElement>();
  const svgRef = useRef<SVGSVGElement>(null);
  const [view, setView] = useState<View | null>(null);
  const [hover, setHover] = useState<{ region?: string; house?: number; px: number; py: number } | null>(null);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const gesture = useRef<{ sx: number; sy: number; vx: number; vy: number; moved: boolean; pinch?: { d: number; s: number } } | null>(null);
  const regions = arr(data.regions);
  const byName = useMemo(() => new Map(regions.map((r) => [r.name, r])), [regions]);
  const maxOpen = useMemo(() => Math.max(0, ...regions.map((r) => r.open_tasks)), [regions]);

  const fitScale = W > 0 && H > 0 ? Math.min(W / data.width, H / data.height) : 1;
  const clamp = useCallback(
    (v: View): View => {
      const s = Math.max(fitScale * 0.9, Math.min(MAX_SCALE, v.s));
      const mw = data.width * s;
      const mh = data.height * s;
      // карту нельзя утащить за край: хотя бы половина окна остаётся на ней
      const x = mw <= W ? (W - mw) / 2 : Math.max(W / 2 - mw, Math.min(W / 2, v.x));
      const y = mh <= H ? (H - mh) / 2 : Math.max(H / 2 - mh, Math.min(H / 2, v.y));
      return { s, x, y };
    },
    [W, H, fitScale, data.width, data.height],
  );
  const fitBox = useCallback(
    (b: Box, pad = 0.12, atLeast = 0): View => {
      const bw = Math.max(b[2] - b[0], 1);
      const bh = Math.max(b[3] - b[1], 1);
      const s = Math.max(atLeast, Math.min(W / (bw * (1 + pad * 2)), H / (bh * (1 + pad * 2))));
      return clamp({ s, x: W / 2 - ((b[0] + b[2]) / 2) * s, y: H / 2 - ((b[1] + b[3]) / 2) * s });
    },
    [W, H, clamp],
  );
  const union = (names: string[]): Box | null => {
    const bs = names.map((n) => byName.get(n)?.box).filter((b): b is Box => !!b);
    if (!bs.length) return null;
    return [Math.min(...bs.map((b) => b[0])), Math.min(...bs.map((b) => b[1])), Math.max(...bs.map((b) => b[2])), Math.max(...bs.map((b) => b[3]))];
  };
  const whole: Box = [0, 0, data.width, data.height];
  const nearFrom = fitScale * HOUSES_FROM; // выбранный округ всегда показываем уже с домами

  // первое открытие: инспектор видит свои округа, администратор — всю область
  useEffect(() => {
    if (view || W === 0 || H === 0) return;
    setView(fitBox(union(arr(data.home)) ?? whole, union(arr(data.home)) ? 0.12 : 0));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [W, H]);
  useEffect(() => {
    if (!view || W === 0) return;
    setView((v) => (v ? clamp(v) : v));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [W, H]);
  useEffect(() => {
    if (focus.n === 0 || W === 0) return;
    const b = focus.name ? byName.get(focus.name)?.box : null;
    setView(b ? fitBox(b as Box, 0.12, nearFrom * 1.05) : fitBox(whole, 0));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus.n]);

  const zoomAt = useCallback(
    (factor: number, px: number, py: number) => {
      setView((v) => {
        if (!v) return v;
        const s = Math.max(fitScale * 0.9, Math.min(MAX_SCALE, v.s * factor));
        const f = s / v.s;
        return clamp({ s, x: px - (px - v.x) * f, y: py - (py - v.y) * f });
      });
    },
    [clamp, fitScale],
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
  }, [zoomAt, view === null]);

  const s = view?.s ?? fitScale;
  const near = s >= nearFrom;
  // что попадает в окно (с запасом): по этим округам нужны дома
  const win: Box = view ? [-view.x / s, -view.y / s, (W - view.x) / s, (H - view.y) / s] : whole;
  const inView = useMemo(
    () => regions.filter((r) => r.box[0] < win[2] && r.box[2] > win[0] && r.box[1] < win[3] && r.box[3] > win[1]).map((r) => r.name),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [regions, Math.round(win[0]), Math.round(win[1]), Math.round(win[2]), Math.round(win[3])],
  );
  useEffect(() => {
    if (near) need(inView);
  }, [near, inView, need]);
  const houseById = useMemo(() => {
    const m = new Map<number, MapRegionHouse>();
    if (near) for (const name of inView) for (const h of houses.get(name) ?? []) m.set(h.house_id, h);
    return m;
  }, [near, inView, houses]);
  // радиус точки — в пикселях экрана; ступенями, чтобы плавное приближение не перерисовывало тысячи домов на каждый шаг
  const dot = Math.max(2.4, Math.min(7, s * 0.07));
  const r = dot / Math.pow(1.25, Math.round(Math.log(s) / Math.log(1.25)));
  const loading = near && inView.some((n) => !houses.has(n));

  const targetOf = (el: Element | null) => ({
    house: el?.getAttribute?.('data-house') ? Number(el.getAttribute('data-house')) : undefined,
    region: el?.getAttribute?.('data-region') ?? undefined,
  });
  const local = (e: { clientX: number; clientY: number }, el: Element) => {
    const r = el.getBoundingClientRect();
    return { px: e.clientX - r.left, py: e.clientY - r.top };
  };

  const onPointerDown = (e: RPointerEvent<SVGSVGElement>) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (!view) return;
    if (pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      gesture.current = { sx: 0, sy: 0, vx: view.x, vy: view.y, moved: true, pinch: { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, s: view.s } };
      setHover(null);
    } else {
      gesture.current = { sx: e.clientX, sy: e.clientY, vx: view.x, vy: view.y, moved: false };
    }
  };
  const onPointerMove = (e: RPointerEvent<SVGSVGElement>) => {
    const g = gesture.current;
    if (pointers.current.has(e.pointerId)) pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (g?.pinch && pointers.current.size >= 2) {
      const [a, b] = [...pointers.current.values()];
      const { px, py } = local({ clientX: (a.x + b.x) / 2, clientY: (a.y + b.y) / 2 }, e.currentTarget);
      const want = g.pinch.s * (Math.hypot(a.x - b.x, a.y - b.y) / g.pinch.d);
      setView((v) => (v ? clamp({ s: Math.max(fitScale * 0.9, Math.min(MAX_SCALE, want)), x: px - ((px - v.x) * Math.max(fitScale * 0.9, Math.min(MAX_SCALE, want))) / v.s, y: py - ((py - v.y) * Math.max(fitScale * 0.9, Math.min(MAX_SCALE, want))) / v.s }) : v));
      return;
    }
    if (g && !g.pinch) {
      const dx = e.clientX - g.sx;
      const dy = e.clientY - g.sy;
      if (!g.moved && Math.hypot(dx, dy) > 5) {
        g.moved = true;
        try {
          e.currentTarget.setPointerCapture(e.pointerId);
        } catch {
          /* не критично */
        }
      }
      if (g.moved) {
        setHover(null);
        setView((v) => (v ? clamp({ s: v.s, x: g.vx + dx, y: g.vy + dy }) : v));
        return;
      }
    }
    if (e.pointerType !== 'mouse') return; // на телефоне наведения нет — подсказку даёт нажатие
    const t = targetOf(e.target as Element);
    if (t.house !== undefined || t.region) setHover({ ...t, ...local(e, e.currentTarget) });
    else if (hover) setHover(null);
  };
  const onPointerUp = (e: RPointerEvent<SVGSVGElement>) => {
    const g = gesture.current;
    pointers.current.delete(e.pointerId);
    if (pointers.current.size === 0) gesture.current = null;
    else if (g?.pinch) return;
    if (!g || g.moved) return;
    const t = targetOf(e.target as Element);
    const at = local(e, e.currentTarget);
    if (t.house !== undefined) {
      const h = houseById.get(t.house) ?? null;
      setSelected({ region: selected.region, house: h });
      if (e.pointerType !== 'mouse') setHover({ house: t.house, ...at });
      return;
    }
    if (t.region) {
      // мышь: нажатие приближает округ. Палец: первое нажатие — подпись округа, второе по нему же — приближение.
      const touch = e.pointerType !== 'mouse';
      if (!touch || selected.region === t.region) {
        const b = byName.get(t.region)?.box;
        if (b && !near) setView(fitBox(b as Box, 0.12, nearFrom * 1.05));
      }
      setSelected({ region: t.region, house: null });
      if (touch) setHover({ region: t.region, ...at });
      return;
    }
    setHover(null);
  };
  const onPointerCancel = (e: RPointerEvent<SVGSVGElement>) => {
    pointers.current.delete(e.pointerId);
    if (pointers.current.size === 0) gesture.current = null;
  };

  const hr = hover?.region ? byName.get(hover.region) : undefined;
  const hh = hover?.house !== undefined ? houseById.get(hover.house) : undefined;
  const outlined = hr?.name ?? selected.region;
  // узкий экран (телефон): подсказка во всю ширину карты, над точкой или под ней — чтобы не уезжала за край
  const narrow = W < 420;
  const tipStyle = !hover
    ? undefined
    : narrow
      ? ({ left: 8, right: 8, top: hover.py > H / 2 ? undefined : hover.py + 16, bottom: hover.py > H / 2 ? H - hover.py + 16 : undefined } as CSSProperties)
      : ({
          left: hover.px > W - 270 ? undefined : hover.px + 14,
          right: hover.px > W - 270 ? W - hover.px + 14 : undefined,
          top: Math.min(Math.max(8, hover.py + 14), Math.max(8, H - 130)),
        } as CSSProperties);

  return (
    <div className="map-canvas rm-canvas" ref={ref}>
      {W > 0 && view && (
        <svg
          ref={svgRef}
          width={W}
          height={H}
          className={`map-svg${gesture.current?.moved ? ' dragging' : ''}`}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerCancel}
          onPointerLeave={(e) => {
            if (e.pointerType === 'mouse') {
              pointers.current.clear();
              gesture.current = null;
              setHover(null);
            }
          }}
          onDoubleClick={(e) => {
            const p = local(e, e.currentTarget);
            zoomAt(2, p.px, p.py);
          }}
          role="img"
          aria-label="Карта Калининградской области: округа и дома"
        >
          <g transform={`translate(${view.x},${view.y}) scale(${s})`}>
            {regions.map((r) => (
              <path
                key={r.name}
                d={r.d}
                data-region={r.name}
                fillRule="evenodd"
                className={`rm-region${near ? ' near' : ''}`}
                style={{ fill: near ? undefined : fillOf(fillShare(r.open_tasks, maxOpen)) }}
              />
            ))}
            {outlined && byName.get(outlined) && <path d={byName.get(outlined)!.d} fillRule="evenodd" className="rm-outline" />}
            {near && inView.map((name) => houses.has(name) && <HousesLayer key={name} houses={houses.get(name)!} theme={theme} r={r} selected={selected.house?.house_id ?? null} />)}
          </g>
          {regions.map((r) => {
            // подпись — только если округ на экране достаточно велик
            const w = (r.box[2] - r.box[0]) * s;
            if (w < 64 || (near && w > W * 1.6)) return null;
            const x = r.cx * s + view.x;
            const y = r.cy * s + view.y;
            if (x < -40 || x > W + 40 || y < -20 || y > H + 20) return null;
            return (
              <g key={r.name} className={`rm-label${near ? ' near' : ''}`} transform={`translate(${x},${y})`}>
                <text textAnchor="middle" y={near ? 0 : -3}>{shortName(r.name)}</text>
                {!near && w >= 88 && (
                  <text textAnchor="middle" y={13} className="rm-label-num">
                    {fmtNum(r.open_tasks)}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      )}
      {loading && <div className="rm-loading">Загружаю дома…</div>}
      <div className="rm-attr">{data.attribution}</div>
      <div className="map-zoom">
        <button onClick={() => zoomAt(1.6, W / 2, H / 2)} aria-label="Приблизить" title="Приблизить">
          +
        </button>
        <button onClick={() => zoomAt(1 / 1.6, W / 2, H / 2)} aria-label="Отдалить" title="Отдалить">
          −
        </button>
        <button
          onClick={() => {
            setView(fitBox(whole, 0));
            setSelected({ region: null, house: null });
            setHover(null);
          }}
          className="fit"
          title="Показать всю область"
        >
          вся область
        </button>
      </div>
      {hover && hh && (
        <div className="tip map-tip" style={tipStyle}>
          <div className="tip-title">{hh.address || `Дом ${hh.house_id}`}</div>
          <HouseFacts h={hh} />
        </div>
      )}
      {hover && !hh && hr && (
        <div className="tip map-tip" style={tipStyle}>
          <div className="tip-title">{hr.name}</div>
          <RegionFacts r={hr} />
          {!near && <div className="muted rm-tip-hint">{narrow ? 'нажмите ещё раз, чтобы приблизить' : 'нажмите, чтобы приблизить'}</div>}
        </div>
      )}
    </div>
  );
}

function RegionFacts({ r }: { r: MapRegion }) {
  return (
    <ul className="rm-facts">
      <li>
        <b className="num">{fmtNum(r.open_tasks)}</b> {plural(r.open_tasks, 'открытая заявка', 'открытые заявки', 'открытых заявок')}
      </li>
      <li>
        <b className="num">{fmtNum(r.risk_houses)}</b> {plural(r.risk_houses, 'дом', 'дома', 'домов')} в зоне риска
      </li>
      <li className="muted">
        <span className="num">{fmtNum(r.houses)}</span> {plural(r.houses, 'дом', 'дома', 'домов')} на карте
      </li>
    </ul>
  );
}

function HouseFacts({ h }: { h: MapRegionHouse }) {
  return (
    <ul className="rm-facts">
      {h.place && <li className="muted">{h.place}</li>}
      {!!h.open_tasks && (
        <li>
          <b className="num">{h.open_tasks}</b> {plural(h.open_tasks, 'открытая заявка', 'открытые заявки', 'открытых заявок')}
        </li>
      )}
      {isNum(h.risk) && (
        <li>
          риск <b className="num">{Math.round(h.risk)}</b>
          {h.status ? ` · ${h.status}` : ''}
        </li>
      )}
      {h.note && <li className="rm-approx">{h.note}</li>}
    </ul>
  );
}

export function RegionMap({ canOpenHouse }: { canOpenHouse: boolean }) {
  const q = useApi<MapRegions>(() => api.mapRegions(), []);
  const [houses, setHouses] = useState<Map<string, MapRegionHouse[]>>(new Map());
  const asked = useRef(new Set<string>());
  const [selected, setSelected] = useState<{ region: string | null; house: MapRegionHouse | null }>({ region: null, house: null });
  const [focus, setFocus] = useState<{ name: string | null; n: number }>({ name: null, n: 0 });

  const need = useCallback((names: string[]) => {
    for (const name of names) {
      if (asked.current.has(name)) continue;
      asked.current.add(name);
      api
        .mapRegionHouses(name)
        .then((d) => setHouses((m) => new Map(m).set(name, arr(d.houses))))
        .catch(() => {
          asked.current.delete(name); // не получилось — спросим снова при следующем движении карты
        });
    }
  }, []);

  const sorted = useMemo(() => [...arr(q.data?.regions)].sort((a, b) => b.open_tasks - a.open_tasks || a.name.localeCompare(b.name, 'ru')), [q.data]);
  const maxOpen = Math.max(0, ...sorted.map((r) => r.open_tasks));
  const cov = q.data?.coverage;
  const sel = selected.house;

  return (
    <div className="page page-map">
      <header className="work-page-heading">
        <h1>Карта области</h1>
      </header>
      <Card className="map-card" pad={false}>
        <Async q={q} rows={10} isEmpty={(d) => arr(d.regions).length === 0} emptyTitle="Карта пуста" emptyText="Сервер не вернул границы округов.">
          {(d) => <Canvas data={d} houses={houses} need={need} selected={selected} setSelected={setSelected} focus={focus} />}
        </Async>
      </Card>
      <aside className="map-side">
        {sel && (
          <Card title="Дом">
            <div className="rm-house-title">{sel.address || `Дом ${sel.house_id}`}</div>
            <HouseFacts h={sel} />
            <div className="rm-house-actions">
              {canOpenHouse && <Link to={`/house/${sel.house_id}`}>Открыть карточку дома</Link>}
              <button type="button" className="btn btn-small" onClick={() => setSelected({ region: selected.region, house: null })}>
                Закрыть
              </button>
            </div>
          </Card>
        )}
        <Card title="Открытые заявки по округам" pad={false}>
          <Async q={q} compact rows={8}>
            {() => (
              <>
                <div className="rm-legend">
                  <span>меньше</span>
                  <i style={{ background: `linear-gradient(90deg, ${[0, 0.15, 0.4, 0.7, 1].map((v) => fillOf(fillShare(v * maxOpen, maxOpen))).join(', ')})` }} />
                  <span>больше</span>
                </div>
                <ul className="rm-list">
                  {sorted.map((r) => (
                    <li key={r.name} className={selected.region === r.name ? 'on' : ''}>
                      <button
                        type="button"
                        onClick={() => {
                          setSelected({ region: r.name, house: null });
                          setFocus((f) => ({ name: r.name, n: f.n + 1 }));
                        }}
                        title="Показать округ на карте"
                      >
                        <i style={{ background: fillOf(fillShare(r.open_tasks, maxOpen)) }} />
                        <span className="rm-list-name">
                          {r.name}
                          {arr(q.data?.home).includes(r.name) && <em> · ваш</em>}
                        </span>
                        {r.risk_houses > 0 && (
                          <span className="rm-list-risk" title="Домов в зоне риска">
                            {r.risk_houses} в риске
                          </span>
                        )}
                        <b className="num">{fmtNum(r.open_tasks)}</b>
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </Async>
        </Card>
        {cov && cov.houses > 0 && (
          <Card title="Откуда положение домов">
            <ul className="rm-cov">
              <li>
                <i className="rm-dot" />
                <span>найден сам дом</span>
                <b className="num">{pct(cov.exact / cov.houses)}</b>
              </li>
              <li>
                <i className="rm-dot approx" />
                <span>найден соседний дом на той же улице</span>
                <b className="num">{pct(cov.near / cov.houses)}</b>
              </li>
              <li>
                <i className="rm-dot approx" />
                <span>только улица — дом в её середине</span>
                <b className="num">{pct(cov.street / cov.houses)}</b>
              </li>
              <li>
                <i className="rm-dot approx" />
                <span>улица не найдена — центр округа</span>
                <b className="num">{pct(cov.region / cov.houses)}</b>
              </li>
              {cov.houses - cov.placed > 0 && (
                <li>
                  <i className="rm-dot none" />
                  <span>не на карте: округ не указан</span>
                  <b className="num">{pct((cov.houses - cov.placed) / cov.houses)}</b>
                </li>
              )}
            </ul>
            <p className="muted rm-cov-note">
              Пустой кружок — положение приблизительное. Адреса сверяются со справочником внутри системы и наружу не отправляются. Границы и адресные точки: {q.data?.attribution}, лицензия ODbL.
            </p>
          </Card>
        )}
      </aside>
    </div>
  );
}
