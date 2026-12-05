// Экран «Дом»: риск и его объяснение, лента инцидентов, история, обращения, отметка проверки.
import { useEffect, useMemo, useState } from 'react';
import type { CSSProperties, ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, ChevronDown } from 'lucide-react';
import { api } from '../api';
import type { Appeal, HouseCard, HouseTasks, Incident, InspectionResult } from '../api';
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
  normStatus,
  plural,
  reasonText,
  ruText,
  RESULT_LABEL,
  riskColor,
  scopeLabel,
  SOURCE_LABEL,
  STATUS_COLOR,
} from '../lib';
import { useApi, useApp, useSize } from '../state';
import { Async, Card, Empty, ErrorBox, FactTags, Loading, ScopeChip, Select, StatusChip } from '../ui';
import './house-desk.css';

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
  const W = Math.max(labelW + 60, width);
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

function HouseAppeal({ appeal }: { appeal: Appeal }) {
  const topic = appeal.topics?.[0];
  const source = [appeal.subject, appeal.subsubject].filter(Boolean).join(' → ');
  return (
    <li>
      <details className="house-appeal">
        <summary>
          <span className="house-appeal-meta">
            <strong>{topic?.name || topic?.topic || 'Обращение'}</strong>
            <time dateTime={appeal.registered_at}>{fmtDateTime(appeal.registered_at)}</time>
            {appeal.facts?.danger && <span className="house-appeal-danger">Опасность</span>}
          </span>
          <span className="house-appeal-preview">{appeal.text || 'Текст обращения отсутствует'}</span>
          <ChevronDown size={16} aria-hidden="true" />
        </summary>
        <div className="house-appeal-body">
          <p className="appeal-text">{appeal.text || 'Текст обращения отсутствует'}</p>
          {appeal.answer && (
            <div className="house-appeal-answer">
              <h3>Ответ ведомства</h3>
              <p>{appeal.answer}</p>
            </div>
          )}
          {appeal.answer !== undefined && !appeal.answer && <p className="muted">Ответа в данных нет</p>}
          <div className="house-appeal-source">
            <span>{channelLabel(appeal.channel)}</span>
            {source && <span>{source}</span>}
            {appeal.agency && <span>{appeal.agency}</span>}
            {appeal.relevant === false && <span>Не для инспекции</span>}
            {isNum(appeal.duplicate_of) && <span>Повтор записи № {appeal.duplicate_of}</span>}
          </div>
          <FactTags facts={appeal.facts} />
        </div>
      </details>
    </li>
  );
}

function HouseDetails({ title, meta, children }: { title: string; meta?: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <details className="house-details" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <span>{title}</span>
        {meta !== undefined && <span className="house-details-meta">{meta}</span>}
        <ChevronDown size={16} aria-hidden="true" />
      </summary>
      {open && <div className="house-details-body">{children}</div>}
    </details>
  );
}

const fmtRub = (v: number | null | undefined) => (typeof v === 'number' ? `${fmtNum(v)} ₽` : '—');

/** Протоколы жилищного надзора по дому — только в настоящих данных */
function Protocols({ card }: { card: HouseCard }) {
  const list = arr(card.protocols);
  if (card.protocols === undefined) return null;
  return (
    <div className="house-protocols">
      {list.length === 0 ? (
        <p className="muted">На выбранную дату протоколов нет</p>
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
    </div>
  );
}

const APPEALS_PAGE_SIZE = 5;

// --- история заявок и решений внутри дома (спека 5, пункт 8б) ---

const OUTCOME_CLASS: Record<string, string> = {
  resolved: 'task-ok',
  not_resolved: 'task-bad',
  unknown: 'task-unknown',
  in_work: 'task-open',
};

function HouseTasks({ id }: { id: string }) {
  const q = useApi<HouseTasks>(() => api.houseTasks(id), [id], `housetasks:${id}`);
  return (
    <Async q={q} isEmpty={(d) => d.total === 0} emptyTitle={'Истории заявок нет'} emptyText={'По этому дому ещё не было заявок.'}>
      {({ counts, avg_days, total, items }) => (
        <Card title="История заявок" aside={
          <div className="task-summary">
            <div><strong>{total}</strong> заявок за год</div>
            <div><span className="task-ok">{counts.resolved} решено</span></div>
            <div><span className="task-bad">{counts.not_resolved} не решено</span></div>
            <div><span className="task-unknown">{counts.unknown} неизвестно</span></div>
            <div><span className="task-open">{counts.in_work} в работе</span></div>
            {avg_days != null && <div>Средний срок {avg_days} дн.</div>}
          </div>
        }>
          <div className="tasks-scroll">
          <table className="table tasks">
            <thead>
              <tr>
                <th>Дата</th>
                <th>Тема</th>
                <th className="r">Серьёзность</th>
                <th className="r">Дней</th>
                <th>Кто решал</th>
                <th>Исход</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it) => (
                <tr key={it.task_id} className={`task-row ${OUTCOME_CLASS[it.outcome]}`}>
                  <td className="num"><time dateTime={it.date ?? ''}>{it.date ? fmtDate(it.date) : '—'}</time></td>
                  <td>{it.theme}</td>
                  <td className="num r"><span className={`sev sev-${it.severity}`}>{it.severity}</span></td>
                  <td className="num r">{it.days_spent != null ? it.days_spent : '—'}</td>
                  <td>{it.solved_by ?? '—'}</td>
                  <td><span className={`chip chip-outcome ${OUTCOME_CLASS[it.outcome] ?? ''}`}>{it.outcome_name}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </Card>
      )}
    </Async>
  );
}

function HouseAppeals({ id, date, topics }: { id: string; date: string; topics: { value: string; label: string }[] }) {
  const [topic, setTopic] = useState('');
  const [limit, setLimit] = useState(APPEALS_PAGE_SIZE);
  const q = useApi(() => api.houseAppeals(id, date, topic || undefined, 100), [id, date, topic], topic);
  const selectTopic = (value: string) => {
    setTopic(value);
    setLimit(APPEALS_PAGE_SIZE);
  };
  return (
    <Card
      title="Обращения жителей"
      className="house-appeals"
      aside={topics.length > 0 && <Select label="Тема" all="Все темы" value={topic} onChange={selectTopic} options={topics} />}
      pad={false}
    >
      <Async q={q} rows={3} compact isEmpty={(list) => list.length === 0} emptyTitle={topic ? 'По этой теме обращений нет' : 'Обращений нет'}>
        {(list) => (
          <>
            <ul className="house-appeal-list">
              {list.slice(0, limit).map((appeal) => <HouseAppeal key={appeal.appeal_id} appeal={appeal} />)}
            </ul>
            {list.length > limit && (
              <div className="more">
                <button type="button" className="btn btn-small" onClick={() => setLimit((count) => count + APPEALS_PAGE_SIZE)}>
                  Показать ещё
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

const INSPECTION_OPTIONS: { value: InspectionResult; label: string }[] = [
  { value: 'confirmed', label: 'Подтвердилась' },
  { value: 'partial', label: 'Подтвердилась частично' },
  { value: 'rejected', label: 'Не подтвердилась' },
];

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
      setMsg({ ok: true, text: 'Результат сохранён' });
      setResult(null);
      setNote('');
      onSaved();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : 'Не удалось сохранить результат' });
    } finally {
      setBusy(false);
    }
  };
  const checklist = arr(card.checklist).filter(Boolean);
  const inspections = arr(card.inspections);
  return (
    <Card title="Проверка" className="house-inspection">
      {checklist.length > 0 && (
        <div className="house-checks">
          <h3>Что проверить на месте</h3>
          <ul className="checklist">
            {checklist.map((item, index) => (
              <li key={index}>
                <label><input type="checkbox" /><span>{item}</span></label>
              </li>
            ))}
          </ul>
        </div>
      )}

      <form className="house-inspection-form" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
        <div className="house-inspection-title">
          <h3>Результат проверки</h3>
          <time dateTime={date}>{fmtDate(date)}</time>
        </div>
        <fieldset disabled={busy}>
          <legend className="house-form-legend">Проблема на объекте</legend>
          {INSPECTION_OPTIONS.map(({ value, label }) => (
            <label key={value} className={result === value ? 'selected' : undefined}>
              <input type="radio" name="house-inspection-result" value={value} checked={result === value} onChange={() => setResult(value)} />
              <span>{label}</span>
            </label>
          ))}
        </fieldset>
        <label className="house-inspection-note">
          <span>Заметка <span className="muted">(необязательно)</span></span>
          <textarea className="input" rows={2} value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} disabled={busy} />
        </label>
        <div className="insp-actions">
          <button type="submit" className="btn btn-primary" disabled={!result || busy}>
            {busy ? 'Сохраняем…' : 'Записать результат'}
          </button>
          {msg && <span className={msg.ok ? 'msg-ok' : 'msg-err'} role={msg.ok ? 'status' : 'alert'}>{msg.text}</span>}
        </div>
      </form>

      {inspections.length > 0 && (
        <HouseDetails title="История проверок" meta={fmtNum(inspections.length)}>
          <ul className="insp-list">
            {inspections.map((inspection, index) => (
              <li key={index}>
                <time dateTime={inspection.date}>{fmtDate(inspection.date)}</time>
                <span className={`insp-res ${inspection.result}`}>{RESULT_LABEL[inspection.result] ?? inspection.result}</span>
                {inspection.note && <span className="insp-note">{inspection.note}</span>}
                {inspection.source && <span className="muted insp-src">{SOURCE_LABEL[inspection.source] ?? inspection.source}</span>}
              </li>
            ))}
          </ul>
        </HouseDetails>
      )}
    </Card>
  );
}

// --- карточка ------------------------------------------------------------

const HOUSE_STATUS = {
  норма: 'В норме',
  наблюдение: 'Под наблюдением',
  риск: 'Есть риск',
  системная: 'Признаки системной проблемы',
};

function RiskDetails({ card, date, reasons }: { card: HouseCard; date: string; reasons: string[] }) {
  const { theme } = useApp();
  const colors = useSeriesColors();
  const pairs = arr(card.pairs);
  const [topic, setTopic] = useState(pairs[0]?.topic ?? '');
  const pair = pairs.find((item) => item.topic === topic) ?? pairs[0];
  const contributions = arr(pair?.contributions).slice().sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution));
  return (
    <div className="house-detail-stack">
      <Card
        title="Расчёт риска по теме"
        aside={pairs.length > 1 && (
          <label className="select house-risk-topic">
            <span>Тема</span>
            <select value={pair?.topic} onChange={(event) => setTopic(event.target.value)}>
              {pairs.map((item) => <option key={item.topic} value={item.topic}>{item.topic_name || item.topic}</option>)}
            </select>
          </label>
        )}
      >
        {pair ? (
          <>
            <p className="pair-head">
              <span>{pair.topic_name || pair.topic} · вероятность системной проблемы <strong>{fmtPct(pair.p)}</strong></span>
              <StatusChip status={pair.status} small />
              <ScopeChip scope={pair.scope} small />
            </p>
            {pair === pairs[0] && reasons.length > 0 && (
              <ul className="house-risk-reasons">
                {reasons.map((reason, index) => <li key={index}>{reason}</li>)}
              </ul>
            )}
            {contributions.length > 0 && (
              <>
                <ContributionBars
                  items={contributions.map((c) => ({ key: c.feature, label: c.label || c.feature, text: ruText(c.text), value: c.value, contribution: c.contribution }))}
                  posColor={riskColor(isNum(pair.p) ? pair.p * 100 : card.risk, theme)}
                  negColor={colors.neg}
                />
                <p className="hint contrib-note">Полоса вправо повышает расчётный риск, влево — снижает</p>
              </>
            )}
          </>
        ) : <p className="muted">Расчёта по темам нет</p>}
      </Card>
      <Card title="Динамика риска и обращений"><History card={card} date={date} /></Card>
      <Card title="Инциденты по темам"><Swimlanes incidents={arr(card.incidents)} date={date} /></Card>
      {arr(card.precursors).length > 0 && (
        <Card title="Связи между темами в данных города">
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
    </div>
  );
}

function HouseFacts({ card }: { card: HouseCard }) {
  const p = card.passport;
  const uk = card.uk;
  const reopenShare = uk?.reopen_share;
  const closeDays = uk?.median_close_days;
  const passport: [string, string | number | boolean | null | undefined][] = [
    ['Год постройки', p?.year], ['Серия', p?.series], ['Этажей', p?.floors],
    ['Подъездов', p?.entrances], ['Квартир', p?.apartments], ['Кровля', p?.roof],
    ['Лифт', p?.elevator], ['Газ', p?.gas], ['Тепловой пункт', p?.heat_node],
    ['Участок водопровода', p?.water_section],
  ];
  const fields = passport.filter(([, value]) => value != null && value !== '');
  return (
    <div className="house-detail-stack">
      <Card title="Управляющая компания">
        <div className="uk-card">
          <div className="uk-title">
            {uk?.flag ? <i className="flag-dot" /> : null}
            <b>{uk?.name || 'не указана'}</b>
          </div>
          {isNum(uk?.ratio) ? (
            <p>
              Частота инцидентов по домам компании составляет <b className="num">{fmtNum(uk.ratio, 2)}</b> от нормы для таких домов.
            </p>
          ) : (
            <p className="muted">Сравнение с нормой недоступно.</p>
          )}
          {(isNum(reopenShare) || isNum(closeDays)) && (
            <dl className="uk-stats">
              {isNum(reopenShare) && <div>
                <dt>Возвраты после закрытия</dt>
                <dd className="num">{fmtPct(reopenShare)}</dd>
              </div>}
              {isNum(closeDays) && <div>
                <dt>Срок закрытия заявки (медиана)</dt>
                <dd className="num">{fmtNum(closeDays, closeDays % 1 ? 1 : 0)} дн.</dd>
              </div>}
            </dl>
          )}
          {uk?.flag ? <p className="uk-flag">Частота инцидентов выше нормы по многим домам компании.</p> : null}
        </div>
      </Card>
      <Card title="Паспорт дома">
        {fields.length > 0 ? (
          <dl className="passport">
            {fields.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{typeof value === 'boolean' ? (value ? 'Есть' : 'Нет') : value}</dd>
              </div>
            ))}
          </dl>
        ) : <p className="muted">Данных паспорта нет</p>}
      </Card>
    </div>
  );
}

function HouseView({ card, id, date, reload }: { card: HouseCard; id: string; date: string; reload: () => void }) {
  const { theme } = useApp();
  const pair = arr(card.pairs)[0];
  const topicName = pair?.topic_name || pair?.topic;
  const reasons = arr(card.reasons).filter(Boolean).map((reason) => reasonText(reason, topicName));
  const status = normStatus(card.status);
  const hasRank = isNum(card.rank) && card.rank > 0;
  const risk = isNum(card.risk) ? fmtNum(card.risk) : '—';
  const topicOptions = useMemo(() => {
    const topics = new Map<string, string>();
    for (const item of arr(card.incidents)) {
      if (item?.topic) topics.set(item.topic, item.topic_name || item.topic);
    }
    return [...topics].map(([value, label]) => ({ value, label }));
  }, [card.incidents]);

  return (
    <div className="page page-house">
      <Link to="/" className="house-back">
        <ArrowLeft size={16} aria-hidden="true" /> К приоритетам
      </Link>
      <header className="house-heading">
        <div>
          <h1>{card.address || `Дом № ${card.house_id}`}</h1>
          <p className="house-address-meta">{[card.district, card.uk?.name].filter(Boolean).join(' · ')}</p>
        </div>
        <div className="house-score" style={{ '--house-risk-color': status && status !== 'норма' ? riskColor(card.risk, theme) : undefined } as CSSProperties}>
          <div className="house-score-value">
            <span>Риск дома</span>
            <strong>{risk}</strong>
            {isNum(card.risk) && <span>из 100</span>}
          </div>
          <p>{hasRank && <span>№ {card.rank} в списке</span>}{status && <span>{HOUSE_STATUS[status]}</span>}</p>
        </div>
      </header>

      <div className="house-desk">
        <Card className="house-why" title={reasons.length ? 'Главная причина риска' : 'Оценка дома'}>
          {topicName && <h3>{topicName}</h3>}
          <p>{reasons[0] || 'Причины риска не отмечены'}</p>
          {card.scope && card.scope !== 'house' && reasons.length > 0 && (
            <p className="muted">Уровень возможной проблемы · {scopeLabel(card.scope)}</p>
          )}
        </Card>
        <InspectionForm card={card} date={date} onSaved={reload} />
        <HouseAppeals id={id} date={date} topics={topicOptions} />
      </div>

      <div className="house-reference">
        <HouseDetails title="Расчёт и динамика риска">
          <RiskDetails card={card} date={date} reasons={reasons} />
        </HouseDetails>
        <HouseDetails title="Сведения о доме">
          <HouseFacts card={card} />
        </HouseDetails>
        {card.protocols !== undefined && (
          <HouseDetails title="Протоколы жилищного надзора" meta={fmtNum(card.protocols.length)}>
            <Protocols card={card} />
          </HouseDetails>
        )}
        <HouseTasks id={id} />
      </div>
    </div>
  );
}

export function House() {
  const { id = '' } = useParams();
  const { date, mode } = useApp();
  const cardKey = `${id}:${date}:${mode}`;
  const q = useApi<HouseCard>(() => api.house(id, date, mode), [id, date, mode], cardKey);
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
  return <Async q={q}>{(card) => <HouseView key={cardKey} card={card} id={id} date={date} reload={q.reload} />}</Async>;
}
