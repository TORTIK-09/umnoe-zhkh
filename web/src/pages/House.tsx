// Экран «Дом»: риск и его объяснение, лента инцидентов, история, обращения, отметка проверки.
import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { api } from '../api';
import type { Appeal, HouseCard, Incident, InspectionResult } from '../api';
import { ContributionBars, TimeChart } from '../charts';
import type { Marker } from '../charts';
import {
  addDays,
  arr,
  channelLabel,
  daysBetween,
  fmtDate,
  fmtDateLong,
  fmtDateTime,
  fmtDayMonth,
  fmtMonth,
  fmtNum,
  fmtPct,
  isNum,
  netLabel,
  plural,
  ruText,
  RESULT_LABEL,
  riskColor,
  SCOPE_HINT,
  scopeLabel,
  SOURCE_LABEL,
  STATUS_COLOR,
} from '../lib';
import { useApi, useApp, useSize } from '../state';
import { Async, Card, Conf, Empty, ErrorBox, FactTags, Highlight, Loading, RiskNum, ScopeChip, Select, StatusChip } from '../ui';

function useSeriesColors() {
  const { theme } = useApp();
  return theme === 'dark' ? { dom: 'var(--accent)', base: '#a7a29b', neg: '#8eb6b0' } : { dom: 'var(--accent)', base: '#8b8f8a', neg: '#7f9b88' };
}

// --- лента инцидентов ----------------------------------------------------

function Swimlanes({ incidents, date }: { incidents: Incident[]; date: string }) {
  const { theme } = useApp();
  const [ref, width] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<{ inc: Incident; x: number; y: number } | null>(null);
  const list = incidents.filter((i) => typeof i.started === 'string');
  const topics = useMemo(() => {
    const m = new Map<string, { name: string; n: number }>();
    for (const i of list) {
      const e = m.get(i.topic) ?? { name: i.topic_name || i.topic, n: 0 };
      e.n += 1;
      m.set(i.topic, e);
    }
    return [...m.entries()].sort((a, b) => b[1].n - a[1].n);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [incidents]);
  if (!list.length) return <Empty compact title="Инцидентов нет" text="По этому дому на выбранную дату обращения не объединялись в инциденты." />;

  const first = list.reduce((a, i) => (i.started < a ? i.started : a), list[0].started);
  const start = first < addDays(date, -150) ? first : addDays(date, -150);
  const span = Math.max(1, daysBetween(start, date));
  const labelW = 132;
  const W = Math.max(320, width);
  const rowH = 26;
  const top = 6;
  const H = top + topics.length * rowH + 22;
  const x = (d: string) => labelW + (Math.max(0, Math.min(span, daysBetween(start, d))) / span) * (W - labelW - 12);
  const ink = 'var(--ink-2)';
  const reColor = STATUS_COLOR[theme]['риск'];
  const netColor = 'var(--accent)';
  const ticks: string[] = [];
  for (let i = 0; i <= span; i++) {
    const d = addDays(start, i);
    if (d.endsWith('-01')) ticks.push(d);
  }
  const everyN = Math.ceil(ticks.length / Math.max(1, Math.floor((W - labelW) / 60)));

  return (
    <div className="chart swim" ref={ref}>
      {width > 0 && (
        <svg width={W} height={H} role="img" aria-label="Лента инцидентов по темам">
          <defs>
            <pattern id="hatch-net" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="5" height="5" fill={netColor} opacity="0.22" />
              <line x1="0" y1="0" x2="0" y2="5" stroke={netColor} strokeWidth="2.2" />
            </pattern>
          </defs>
          {ticks.map((d, i) =>
            i % everyN === 0 ? (
              <g key={d}>
                <line x1={x(d)} x2={x(d)} y1={top} y2={H - 20} className="grid" />
                <text x={x(d)} y={H - 6} textAnchor="middle" className="tick">
                  {fmtMonth(d)}
                </text>
              </g>
            ) : null,
          )}
          {topics.map(([code, t], r) => {
            const cy = top + r * rowH + rowH / 2;
            return (
              <g key={code}>
                <line x1={labelW} x2={W - 12} y1={cy} y2={cy} className="lane" />
                <text x={0} y={cy + 4} className="lane-label">
                  {t.name.length > 18 ? `${t.name.slice(0, 17)}…` : t.name}
                </text>
                {list
                  .filter((i) => i.topic === code)
                  .map((i) => {
                    const x0 = x(i.started);
                    const x1 = Math.max(x0 + 5, x(i.last || i.started));
                    const net = i.scope === 'network';
                    const open = !i.closed_at;
                    const h = Math.max(7, Math.min(15, 6 + Math.sqrt(isNum(i.appeals) ? i.appeals : 1) * 2));
                    return (
                      <g
                        key={i.incident_id}
                        onMouseEnter={(e) => {
                          const b = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect();
                          setHover({ inc: i, x: e.clientX - b.left, y: cy });
                        }}
                        onMouseLeave={() => setHover(null)}
                      >
                        <rect x={x0 - 3} y={cy - rowH / 2} width={x1 - x0 + 6} height={rowH} fill="transparent" />
                        <rect
                          x={x0}
                          y={cy - h / 2}
                          width={x1 - x0}
                          height={h}
                          rx={3}
                          fill={net ? 'url(#hatch-net)' : i.reopened ? reColor : ink}
                          stroke={net ? netColor : 'none'}
                          strokeWidth={net ? 1.2 : 0}
                          opacity={net || i.reopened ? 1 : 0.72}
                        />
                        {open && <path d={`M${x1},${cy - h / 2}l5,${h / 2}l-5,${h / 2}z`} fill={net ? netColor : i.reopened ? reColor : ink} opacity={net || i.reopened ? 1 : 0.72} />}
                        {i.reopened && <path d={`M${x0},${cy - h / 2 - 7}l4,4l-4,4l-4,-4z`} fill={reColor} className="dot-ring" />}
                      </g>
                    );
                  })}
              </g>
            );
          })}
          <line x1={x(date)} x2={x(date)} y1={top - 2} y2={H - 20} className="now-line" />
        </svg>
      )}
      <div className="legend swim-legend">
        <span className="legend-item">
          <i className="sw sw-inc" /> инцидент (высота — число обращений)
        </span>
        <span className="legend-item">
          <i className="sw sw-re" style={{ background: reColor }} /> возврат после закрытия
        </span>
        <span className="legend-item">
          <i className="sw sw-net" style={{ borderColor: netColor, backgroundImage: `repeating-linear-gradient(45deg, ${netColor} 0 2px, transparent 2px 5px)` }} /> сетевая авария — причина не в доме
        </span>
        <span className="legend-item">
          <i className="sw sw-open" /> не закрыт
        </span>
      </div>
      {hover && (
        <div className="tip" style={{ left: hover.x > W - 270 ? undefined : hover.x + 12, right: hover.x > W - 270 ? W - hover.x + 12 : undefined, top: hover.y + 14 }}>
          <div className="tip-title">
            {hover.inc.topic_name || hover.inc.topic} · {fmtDayMonth(hover.inc.started)} – {fmtDayMonth(hover.inc.last)}
          </div>
          <div className="tip-row">
            <span>обращений / голосов / квартир</span>
            <b>
              {fmtNum(hover.inc.appeals)} / {fmtNum(hover.inc.voices)} / {fmtNum(hover.inc.apartments)}
            </b>
          </div>
          <div className="tip-row">
            <span>подъезды</span>
            <b>{arr(hover.inc.entrances).length ? arr(hover.inc.entrances).join(', ') : '—'}</b>
          </div>
          <div className="tip-row">
            <span>уровень причины</span>
            <b>{scopeLabel(hover.inc.scope)}</b>
          </div>
          <div className="tip-row">
            <span>{hover.inc.closed_at ? 'закрыт' : 'не закрыт'}</span>
            <b>{hover.inc.closed_at ? fmtDate(hover.inc.closed_at) : ''}</b>
          </div>
          {hover.inc.net_id && <div className="tip-flag net">Сетевая авария: {netLabel(hover.inc.net_id)} — причина не в доме</div>}
          {hover.inc.reopened && <div className="tip-flag">Возврат: та же проблема после закрытия заявки</div>}
        </div>
      )}
    </div>
  );
}

// --- история: риск против подсчёта жалоб ---------------------------------

function History({ card, date }: { card: HouseCard; date: string }) {
  const { theme } = useApp();
  const col = useSeriesColors();
  const [hover, setHover] = useState<number | null>(null);
  const hist = arr(card.history).filter((h) => h && typeof h.date === 'string');
  const ff = card.first_flagged ?? { domovoy: null, baseline_top: null, baseline_threshold: null };
  const labels = useMemo(() => hist.map((h) => h.date), [hist]);
  const risk = useMemo(() => hist.map((h) => (isNum(h.risk) ? h.risk : null)), [hist]);
  const count = useMemo(() => hist.map((h) => (isNum(h.baseline_count) ? h.baseline_count : null)), [hist]);
  if (hist.length < 2) return <Empty compact title="История пока короткая" text="Недостаточно дней, чтобы построить график." />;

  const idx = (d: string | null | undefined) => (d ? labels.indexOf(d.slice(0, 10)) : -1);
  const iDom = idx(ff.domovoy);
  const iTop = idx(ff.baseline_top);
  const iThr = idx(ff.baseline_threshold);
  const base = ff.baseline_top && ff.baseline_threshold ? (ff.baseline_top < ff.baseline_threshold ? ff.baseline_top : ff.baseline_threshold) : (ff.baseline_top ?? ff.baseline_threshold);
  const markersRisk: Marker[] = [];
  const markersCnt: Marker[] = [];
  if (iDom >= 0) markersRisk.push({ index: iDom, label: `заметил Домовой · ${fmtDayMonth(ff.domovoy)}`, color: col.dom });
  if (iTop >= 0) markersCnt.push({ index: iTop, label: `топ по числу жалоб · ${fmtDayMonth(ff.baseline_top)}`, color: col.base, dashed: true });
  if (iThr >= 0 && iThr !== iTop) markersCnt.push({ index: iThr, label: `порог жалоб · ${fmtDayMonth(ff.baseline_threshold)}`, color: col.base, dashed: true });
  if (iDom >= 0) markersCnt.push({ index: iDom, label: '', color: col.dom });

  let headline: ReactNode;
  if (ff.domovoy && base) {
    const lead = daysBetween(ff.domovoy, base);
    headline =
      lead > 0 ? (
        <>
          Домовой заметил дом <b>{fmtDateLong(ff.domovoy)}</b> — на{' '}
          <b className="lead-num num">
            {lead} {plural(lead, 'день', 'дня', 'дней')}
          </b>{' '}
          раньше простого подсчёта жалоб ({fmtDateLong(base)}).
        </>
      ) : lead === 0 ? (
        <>Домовой и простой подсчёт заметили дом в один день — {fmtDateLong(ff.domovoy)}.</>
      ) : (
        <>
          Простой подсчёт поднял дом раньше ({fmtDateLong(base)}), Домовой — {fmtDateLong(ff.domovoy)}: по одному числу жалоб дом выглядел хуже, чем по признакам системной проблемы.
        </>
      );
  } else if (ff.domovoy) {
    const since = daysBetween(ff.domovoy, date);
    headline = (
      <>
        Домовой заметил дом <b>{fmtDateLong(ff.domovoy)}</b>. Простой подсчёт жалоб{' '}
        <b className="lead-num">
          {since > 0 ? `не видит его уже ${since} ${plural(since, 'день', 'дня', 'дней')}` : 'его не видит'}
        </b>
        .
      </>
    );
  } else if (base) {
    headline = (
      <>
        Простой подсчёт поднял бы дом в топ {fmtDateLong(base)}. Домовой его не выделял: признаков системной проблемы нет.
      </>
    );
  } else {
    headline = <>На эту дату дом не попадал в первые строки ни у Домового, ни у простого подсчёта.</>;
  }

  const sc = STATUS_COLOR[theme];
  return (
    <div className="history">
      <p className="history-headline">{headline}</p>
      <div className="chart-cap">
        <i className="swatch" style={{ background: col.dom }} /> Риск по Домовому, 0–100
      </div>
      <TimeChart
        labels={labels}
        series={[{ key: 'risk', name: 'Риск', color: col.dom, values: risk, area: true }]}
        height={170}
        yMax={100}
        showX={false}
        xFmt={fmtMonth}
        xTip={fmtDateLong}
        markers={markersRisk}
        bands={[
          { from: 45, to: 70, color: sc['риск'] },
          { from: 70, to: 100, color: sc['системная'] },
        ]}
        hover={hover}
        onHover={setHover}
        title="Риск дома во времени"
      />
      <div className="chart-cap">
        <i className="swatch dashed" style={{ color: col.base }} /> Жалоб за 30 дней (все темы) — всё, что видит простой подсчёт
      </div>
      <TimeChart
        labels={labels}
        series={[{ key: 'cnt', name: 'Жалоб за 30 дней', color: col.base, values: count, dashed: true, area: true }]}
        height={140}
        xFmt={fmtMonth}
        xTip={fmtDateLong}
        markers={markersCnt}
        hover={hover}
        onHover={setHover}
        title="Жалоб за 30 дней, по дням"
      />
    </div>
  );
}

// --- обращения дома ------------------------------------------------------

export function AppealText({ a }: { a: Appeal }) {
  const source = [a.subject, a.subsubject].filter(Boolean).join(' → ');
  return (
    <>
      {source && (
        <div className="appeal-source">
          Тема в источнике: {source}
          {a.agency ? ` · отвечало: ${a.agency}` : ''}
        </div>
      )}
      <p className="appeal-text">
        <Highlight text={a.text} terms={arr(a.terms).map((t) => t?.term)} />
      </p>
      {a.answer !== undefined &&
        (a.answer ? (
          <details className="appeal-answer">
            <summary>Ответ ведомства</summary>
            <p>{a.answer}</p>
          </details>
        ) : (
          <div className="appeal-answer none">Ответа в данных нет</div>
        ))}
    </>
  );
}

const fmtRub = (v: number | null | undefined) => (typeof v === 'number' ? `${fmtNum(v)} ₽` : '—');

/** Протоколы жилищного надзора по дому — только в настоящих данных */
function Protocols({ card }: { card: HouseCard }) {
  const list = arr(card.protocols);
  if (card.protocols === undefined) return null;
  return (
    <Card title="Протоколы жилищного надзора" aside={<span className="hint">журнал 2026 года, адрес сопоставлен автоматически</span>} pad={false}>
      {list.length === 0 ? (
        <Empty title="Протоколов нет" text="В журнале надзора по этому дому на выбранную дату записей нет." />
      ) : (
        <table className="table protocols">
          <thead>
            <tr>
              <th>Дата</th>
              <th>Статья КоАП</th>
              <th>Основание</th>
              <th>В отношении</th>
              <th>Решение</th>
              <th className="r">Штраф</th>
              <th className="r">Оплачено</th>
            </tr>
          </thead>
          <tbody>
            {list.map((p) => (
              <tr key={p.protocol_id}>
                <td className="num">{fmtDate(p.date)}</td>
                <td>{p.article}</td>
                <td>{p.basis}</td>
                <td>
                  {p.org_raw || '—'}
                  {p.subject_kind === 'ДЛ' ? ' (должностное лицо)' : p.subject_kind === 'ФЛ' ? ' (гражданин)' : ''}
                </td>
                <td>{p.decision}</td>
                <td className="num r">{fmtRub(p.fine)}</td>
                <td className="num r">{fmtRub(p.paid)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}

function HouseAppeals({ id, date, topics }: { id: string; date: string; topics: { value: string; label: string }[] }) {
  const [topic, setTopic] = useState('');
  const [limit, setLimit] = useState(12);
  const q = useApi<Appeal[]>(() => api.houseAppeals(id, date, topic || undefined, 100), [id, date, topic], id);
  return (
    <Card
      title="Обращения жителей"
      aside={
        <>
          <span className="hint">
            <mark>подсвечены</mark> слова, по которым определена тема
          </span>
          <Select label="Тема" all="все темы" value={topic} onChange={setTopic} options={topics} />
        </>
      }
      pad={false}
    >
      <Async q={q} rows={5} isEmpty={(d) => arr(d).length === 0} emptyTitle="Обращений нет" emptyText={topic ? 'По выбранной теме обращений на эту дату нет.' : 'По этому дому на выбранную дату обращений не поступало.'}>
        {(list) => (
          <>
            <ul className="appeals compact">
              {arr(list)
                .slice(0, limit)
                .map((a) => (
                  <li key={a.appeal_id} className={a.relevant === false ? 'irrelevant' : ''}>
                    <div className="appeal-meta">
                      <span className="num">{fmtDateTime(a.registered_at)}</span>
                      <span className="channel">{channelLabel(a.channel)}</span>
                      {arr(a.topics).map((t) => (
                        <span className="topic-tag" key={t.topic}>
                          {t.name || t.topic} <Conf value={t.conf} />
                        </span>
                      ))}
                      {isNum(a.duplicate_of) && <span className="fact">дубль № {a.duplicate_of}</span>}
                      {a.relevant === false && <span className="fact">не для инспекции</span>}
                    </div>
                    <AppealText a={a} />
                    <FactTags facts={a.facts} />
                  </li>
                ))}
            </ul>
            {arr(list).length > limit && (
              <div className="more">
                <button className="btn btn-small" onClick={() => setLimit(limit + 20)}>
                  Показать ещё ({arr(list).length - limit})
                </button>
              </div>
            )}
          </>
        )}
      </Async>
    </Card>
  );
}

// --- отметка проверки ----------------------------------------------------

function InspectionForm({ card, date, onSaved }: { card: HouseCard; date: string; onSaved: () => void }) {
  const [result, setResult] = useState<InspectionResult | null>(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const submit = async () => {
    if (!result || busy) return;
    setBusy(true);
    setMsg(null);
    try {
      await api.inspect(card.house_id, { date, result, note: note.trim() });
      setMsg({ ok: true, text: 'Отметка сохранена и пойдёт в переобучение весов.' });
      setResult(null);
      setNote('');
      onSaved();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : 'Не удалось сохранить отметку.' });
    } finally {
      setBusy(false);
    }
  };
  const list = arr(card.inspections);
  return (
    <Card title="Результат проверки" aside={<span className="hint">дата отметки — {fmtDate(date)}</span>}>
      <div className="insp-options" role="radiogroup" aria-label="Итог проверки">
        {(['confirmed', 'partial', 'rejected'] as InspectionResult[]).map((r) => (
          <button key={r} role="radio" aria-checked={result === r} className={`insp-opt ${r}${result === r ? ' on' : ''}`} onClick={() => setResult(r)}>
            {RESULT_LABEL[r]}
          </button>
        ))}
      </div>
      <textarea className="input" rows={2} placeholder="Что увидели на месте (необязательно)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} />
      <div className="insp-actions">
        <button className="btn btn-primary" disabled={!result || busy} onClick={submit}>
          {busy ? 'Сохраняем…' : 'Записать результат'}
        </button>
        {msg && (
          <span className={msg.ok ? 'msg-ok' : 'msg-err'} role="status">
            {msg.text}
          </span>
        )}
      </div>
      {list.length > 0 && (
        <ul className="insp-list">
          {list.map((i, k) => (
              <li key={k}>
                <span className="num">{fmtDate(i.date)}</span>
                <span className={`insp-res ${i.result}`}>{RESULT_LABEL[i.result] ?? i.result}</span>
                <span className="insp-note">{i.note || '—'}</span>
                {i.source && <span className="muted insp-src">{SOURCE_LABEL[i.source] ?? i.source}</span>}
              </li>
            ))}
        </ul>
      )}
    </Card>
  );
}

// --- карточка ------------------------------------------------------------

function yesNo(v: boolean | null | undefined): string {
  return v === true ? 'есть' : v === false ? 'нет' : '—';
}

function HouseView({ card, id, date, reload }: { card: HouseCard; id: string; date: string; reload: () => void }) {
  const { theme, meta } = useApp();
  const col = useSeriesColors();
  const pairs = arr(card.pairs);
  const [pairTopic, setPairTopic] = useState<string | null>(null);
  const pair = pairs.find((p) => p.topic === pairTopic) ?? pairs[0];
  const [checked, setChecked] = useState<Record<number, boolean>>({});
  useEffect(() => setChecked({}), [id]);
  const p = card.passport ?? ({} as HouseCard['passport']);
  const uk = card.uk;
  const reasons = arr(card.reasons).filter(Boolean);
  const checklist = arr(card.checklist).filter(Boolean);
  const topicOptions = useMemo(() => {
    const m = new Map<string, string>();
    for (const i of arr(card.incidents)) if (i?.topic) m.set(i.topic, i.topic_name || i.topic);
    return [...m.entries()].map(([value, label]) => ({ value, label }));
  }, [card.incidents]);
  const k = isNum(meta.k) ? meta.k : 20;
  const contributions = arr(pair?.contributions)
    .slice()
    .sort((a, b) => Math.abs(isNum(b.contribution) ? b.contribution : 0) - Math.abs(isNum(a.contribution) ? a.contribution : 0));

  return (
    <div className="page page-house">
      <div className="house-hero card">
        <div className="hero-why">
          <div className="hero-top">
            <Link to="/" className="back">
              <ArrowLeft size={16} aria-hidden="true" /> К приоритетам
            </Link>
            <span className="hint">
              {isNum(card.rank) ? (
                <>
                  место в рейтинге: <b className="num">№ {card.rank}</b>
                  {card.rank <= k ? ` — в первых ${k}` : ''}
                </>
              ) : (
                'вне рейтинга'
              )}
              {card.inspected ? ' · есть отметка проверки' : ''}
            </span>
          </div>
          <h1>{card.address || `Дом ${card.house_id}`}</h1>
          <div className="hero-sub">
            {card.district || 'район не указан'} · {uk?.name || 'УК не указана'}
          </div>
          {reasons.length > 0 ? (
            <ol className="reasons">
              {reasons.slice(0, 3).map((r, i) => (
                <li key={i}>
                  <span className="reason-n num">{i + 1}</span>
                  <span>{ruText(r)}</span>
                </li>
              ))}
            </ol>
          ) : (
            <p className="muted reasons-empty">Причины риска не отмечены.</p>
          )}
          {card.scope && SCOPE_HINT[card.scope] && (
            <div className="scope-hint">
              Где искать: <b>{scopeLabel(card.scope)}</b>. {SCOPE_HINT[card.scope]}.
            </div>
          )}
        </div>
        <div className="hero-risk">
          <div className="hero-cap">Риск системной проблемы</div>
          <RiskNum risk={card.risk} size="xl" />
          <div className="hero-chips">
            <StatusChip status={card.status} />
            <ScopeChip scope={card.scope} />
          </div>
        </div>
      </div>

      <div className="house-grid">
        <div className="house-col">
          <Card
            title="Из чего складывается риск"
            aside={
              pairs.length > 1 ? (
                <div className="pair-tabs" role="tablist">
                  {pairs.slice(0, 4).map((x) => (
                    <button key={x.topic} role="tab" aria-selected={x.topic === pair?.topic} className={x.topic === pair?.topic ? 'on' : ''} onClick={() => setPairTopic(x.topic)}>
                      {x.topic_name || x.topic}
                      <span className="num">{fmtPct(x.p)}</span>
                    </button>
                  ))}
                </div>
              ) : undefined
            }
          >
            {pair ? (
              <>
                <div className="pair-head">
                  <span>
                    Тема «<b>{pair.topic_name || pair.topic}</b>»: вероятность системной проблемы <b className="num">{fmtPct(pair.p)}</b>
                  </span>
                  <StatusChip status={pair.status} small />
                  <ScopeChip scope={pair.scope} small />
                </div>
                {contributions.length ? (
                  <ContributionBars
                    items={contributions.map((c) => ({ key: c.feature, label: c.label || c.feature, text: ruText(c.text), value: c.value, contribution: c.contribution }))}
                    posColor={riskColor(isNum(pair.p) ? pair.p * 100 : card.risk, theme)}
                    negColor={col.neg}
                  />
                ) : (
                  <Empty compact title="Вклады признаков не переданы" />
                )}
                <div className="hint contrib-note">Полоса вправо повышает риск, влево — снижает. Длина — вклад признака в оценку.</div>
              </>
            ) : (
              <Empty compact title="Нет тем для расчёта" text="У дома нет тем с заметной вероятностью системной проблемы." />
            )}
          </Card>

          <Card title="Лента инцидентов по темам" aside={<span className="hint">инцидент = одно событие, сколько бы жалоб ни пришло</span>}>
            <Swimlanes incidents={arr(card.incidents)} date={date} />
          </Card>

          <Card title="Когда дом стал заметен" aside={<span className="hint">Домовой против простого подсчёта жалоб</span>}>
            <History card={card} date={date} />
          </Card>

          <Protocols card={card} />
          <HouseAppeals id={id} date={date} topics={topicOptions} />
        </div>

        <div className="house-col side">
          <Card title="Что проверить на месте">
            {checklist.length ? (
              <ul className="checklist">
                {checklist.map((c, i) => (
                  <li key={i}>
                    <label>
                      <input type="checkbox" checked={!!checked[i]} onChange={(e) => setChecked({ ...checked, [i]: e.target.checked })} />
                      <span>{c}</span>
                    </label>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty compact title="Чек-лист не нужен" text="Нет темы, по которой стоило бы ехать на проверку." />
            )}
          </Card>

          <InspectionForm card={card} date={date} onSaved={reload} />

          {arr(card.precursors).length > 0 && (
            <Card title="Предвестники" aside={<span className="hint">найдены по истории города</span>}>
              <ul className="precursors">
                {arr(card.precursors).map((pr, i) => (
                  <li key={i}>
                    <div className="chain">
                      <span>{pr.from_name}</span>
                      <svg viewBox="0 0 28 10" width="28" height="10" aria-hidden="true">
                        <path d="M0 5h24M20 1l5 4-5 4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                      <span>{pr.to_name}</span>
                      {isNum(pr.lift) && <b className="num">×{fmtNum(pr.lift, 1)}</b>}
                    </div>
                    {pr.text && <p>{ruText(pr.text)}</p>}
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <Card title="Управляющая компания">
            <div className="uk-card">
              <div className="uk-title">
                {uk?.flag ? <i className="flag-dot" /> : null}
                <b>{uk?.name || 'не указана'}</b>
              </div>
              {isNum(uk?.ratio) ? (
                <p>
                  Частота инцидентов по домам компании — <b className="num">×{fmtNum(uk.ratio, 2)}</b> к норме для таких домов.
                </p>
              ) : (
                <p className="muted">Сравнение с нормой недоступно.</p>
              )}
              {(isNum(uk?.reopen_share) || isNum(uk?.median_close_days)) && (
                <dl className="uk-stats">
                  <div>
                    <dt>Возвраты после закрытия</dt>
                    <dd className="num">{fmtPct(uk?.reopen_share)}</dd>
                  </div>
                  <div>
                    <dt>Медиана закрытия заявки</dt>
                    <dd className="num">{isNum(uk?.median_close_days) ? `${fmtNum(uk.median_close_days, uk.median_close_days % 1 ? 1 : 0)} дн.` : '—'}</dd>
                  </div>
                </dl>
              )}
              {uk?.flag ? <p className="uk-flag">Частоты выше нормы по многим домам — возможно, проверять нужно компанию, а не только дом.</p> : null}
            </div>
          </Card>

          <Card title="Паспорт дома">
            <dl className="passport">
              <dt>Год постройки</dt>
              <dd className="num">{isNum(p.year) ? p.year : '—'}</dd>
              <dt>Серия</dt>
              <dd>{p.series || '—'}</dd>
              <dt>Этажей</dt>
              <dd className="num">{fmtNum(p.floors)}</dd>
              <dt>Подъездов</dt>
              <dd className="num">{fmtNum(p.entrances)}</dd>
              <dt>Квартир</dt>
              <dd className="num">{fmtNum(p.apartments)}</dd>
              <dt>Кровля</dt>
              <dd>{p.roof || '—'}</dd>
              <dt>Лифт</dt>
              <dd>{yesNo(p.elevator)}</dd>
              <dt>Газ</dt>
              <dd>{yesNo(p.gas)}</dd>
              <dt>Тепловой пункт</dt>
              <dd className="num">{p.heat_node ?? '—'}</dd>
              <dt>Участок водопровода</dt>
              <dd className="num">{p.water_section ?? '—'}</dd>
            </dl>
          </Card>
        </div>
      </div>
    </div>
  );
}

export function House() {
  const { id = '' } = useParams();
  const { date, mode } = useApp();
  const q = useApi<HouseCard>(() => api.house(id, date, mode), [id, date, mode], id);
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [id]);
  if (q.data === undefined) {
    return (
      <div className="page">
        {q.error ? (
          <div className="state-wrap">
            <ErrorBox message={q.error} onRetry={q.reload} />
            <Link to="/" className="back">
              ← вернуться к списку домов
            </Link>
          </div>
        ) : (
          <Loading rows={10} />
        )}
      </div>
    );
  }
  return <Async q={q}>{(card) => <HouseView card={card} id={id} date={date} reload={q.reload} />}</Async>;
}
