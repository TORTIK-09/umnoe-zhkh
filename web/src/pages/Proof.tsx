// Экран «Доказательство»: метрики против базовых подходов, ловушки, обучение, веса.
import { useEffect, useMemo, useState } from 'react';
import type { CSSProperties } from 'react';
import { api } from '../api';
import type { ApproachMetrics, LeadStats, ProofReport, Refit, Trap, Weights } from '../api';
import { Bars, CompareBars, TimeChart } from '../charts';
import { arr, decimals, fmtAvg, fmtDate, fmtDateLong, fmtMonth, fmtNum, fmtPct, fmtSigned, isNum, plural, ruText } from '../lib';
import { useApi, useApp } from '../state';
import { Async, Card, Empty } from '../ui';

const STEP_NAME: Record<number, string> = {
  1: 'Чисто',
  2: 'Шум ввода',
  3: 'Обманчивые объёмы',
  4: 'Люди',
  5: 'Среда',
  6: 'Управляющие компании',
  7: 'Время',
  8: 'Неизвестное',
};

function useColors() {
  const { theme } = useApp();
  return theme === 'dark'
    ? { dom: 'var(--accent)', fixed: '#bc9469', base: '#a7a29b', thr: '#777778' }
    : { dom: 'var(--accent)', fixed: '#b69e73', base: '#79746a', thr: '#b4aea2' };
}

function Mark({ ok }: { ok: boolean }) {
  return (
    <span className={`mark ${ok ? 'ok' : 'fail'}`} role="img" aria-label={ok ? 'пройдена' : 'не пройдена'}>
      <svg viewBox="0 0 14 14" width="14" height="14" aria-hidden="true">
        {ok ? <path d="M2.5 7.5l3 3 6-7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /> : <path d="M3.5 3.5l7 7M10.5 3.5l-7 7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />}
      </svg>
    </span>
  );
}

function Comparison({ p }: { p: ProofReport }) {
  const c = useColors();
  const m = p.metrics ?? ({} as ProofReport['metrics']);
  const fixed = p.metrics_fixed ?? null;
  const rows = (pickV: (a: ApproachMetrics) => number | null | undefined) => [
    { name: fixed ? 'Домовой после обучения' : 'Домовой', value: m.domovoy ? pickV(m.domovoy) : null, color: c.dom, strong: true },
    ...(fixed ? [{ name: 'Домовой до обучения', value: pickV(fixed), color: c.fixed }] : []),
    { name: 'Топ по числу жалоб', value: m.baseline_top ? pickV(m.baseline_top) : null, color: c.base },
    { name: 'Порог жалоб', value: m.baseline_threshold ? pickV(m.baseline_threshold) : null, color: c.thr },
  ];
  const blocks: { title: string; hint: string; pick: (a: ApproachMetrics) => number | null | undefined }[] = [
    { title: 'Точность в первых 10', hint: 'доля действительно проблемных домов', pick: (a) => a.p10 },
    { title: 'Точность в первых 20', hint: 'недельная мощность инспекции', pick: (a) => a.p20 },
    { title: 'Точность в первых 50', hint: 'если бы инспекция успевала больше', pick: (a) => a.p50 },
    { title: 'Полнота', hint: 'доля найденных домов с дефектами', pick: (a) => a.recall },
  ];
  const delays = rows((a) => a.median_delay_days);
  const maxDelay = Math.max(1, ...delays.map((d) => (isNum(d.value) ? d.value : 0)));
  return (
    <div className="cmp-grid">
      {blocks.map((b) => (
        <div className="cmp-block" key={b.title}>
          <div className="cmp-title">
            {b.title}
            {b.hint && <small>{b.hint}</small>}
          </div>
          <CompareBars rows={rows(b.pick)} fmt={(v) => fmtPct(v)} />
        </div>
      ))}
      <div className="cmp-block">
        <div className="cmp-title">
          Задержка обнаружения, медиана
          <small>дней от начала дефекта — меньше лучше</small>
        </div>
        <CompareBars rows={delays} max={maxDelay} fmt={(v) => `${fmtAvg(v, 1)} дн.`} />
      </div>
    </div>
  );
}

function Traps({ traps }: { traps: Trap[] }) {
  const groups = useMemo(() => {
    const m = new Map<number, Trap[]>();
    for (const t of traps) {
      const s = isNum(t.step) ? t.step : 0;
      m.set(s, [...(m.get(s) ?? []), t]);
    }
    return [...m.entries()].sort((a, b) => a[0] - b[0]);
  }, [traps]);
  if (!traps.length) return <Empty compact title="Таблица ловушек пуста" />;
  return (
    <div className="traps">
      {groups.map(([step, list]) => {
        const ok = list.filter((t) => t.passed).length;
        return (
          <section key={step} className="trap-group">
            <header>
              <span className="trap-step num">{step || '—'}</span>
              <b>{STEP_NAME[step] ?? 'Ступень'}</b>
              <span className={`trap-score num${ok === list.length ? ' all' : ''}`}>
                {ok}/{list.length}
              </span>
            </header>
            <ul>
              {list.map((t) => (
                <li key={String(t.id)} className={t.passed ? '' : 'failed'}>
                  <Mark ok={!!t.passed} />
                  <div>
                    <div className="trap-name">
                      {t.name}
                      {isNum(t.n) && t.n > 1 && isNum(t.n_ok) && (
                        <span className={`trap-n num${t.n_ok === t.n ? ' all' : ''}`} title="Пройдено случаев из встретившихся в городе">
                          {fmtNum(t.n_ok)} из {fmtNum(t.n)}
                        </span>
                      )}
                      {t.description && <small>{t.description}</small>}
                    </div>
                    {t.detail && <div className="trap-detail">{ruText(t.detail)}</div>}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

function WeightsView() {
  const { date } = useApp();
  const c = useColors();
  const q = useApi<Weights>(() => api.weights(date), [date]);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<Refit | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const refit = async () => {
    if (busy) return;
    setBusy(true);
    setErr(null);
    try {
      const r = await api.refit();
      setRes(r);
      q.reload();
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Не удалось переобучить веса.');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card
      title="Веса признаков риска"
      aside={
        <>
          {q.data && (
            <span className="hint">
              действуют с {fmtDate(q.data.month)} · отметок проверок: <b className="num">{fmtNum(q.data.n_marks)}</b>
            </span>
          )}
          <button className="btn btn-primary btn-small" onClick={refit} disabled={busy}>
            {busy ? 'Переобучаем…' : 'Переобучить'}
          </button>
        </>
      }
    >
      {err && <div className="msg-err block">{err}</div>}
      <Async q={q} rows={9} isEmpty={(d) => arr(d.items).length === 0} emptyTitle="Веса не переданы">
        {(w) => {
          const items = arr(w.items);
          const after = new Map(arr(res?.items).map((i) => [i.feature, i]));
          const max = Math.max(0.1, ...items.flatMap((i) => [i.start, i.current]).filter(isNum), ...arr(res?.items).flatMap((i) => [i.before, i.after]).filter(isNum)) * 1.08;
          const pos = (v: number) => `${Math.max(0, Math.min(100, (v / max) * 100))}%`;
          return (
            <>
              <div className="weights">
                <div className="weights-head">
                  <span>Признак</span>
                  <span className="w-legend">
                    <i className="w-dot start" /> экспертный <i className="w-dot cur" style={{ background: c.dom }} /> после обучения
                  </span>
                  <span className="r">эксперт</span>
                  <span className="r">сейчас</span>
                  <span className="r">{res ? 'до → после' : ''}</span>
                </div>
                {items.map((i) => {
                  const r = after.get(i.feature);
                  const cur = r && isNum(r.after) ? r.after : i.current;
                  const d = isNum(i.start) && isNum(cur) ? cur - i.start : null;
                  return (
                    <div className="weights-row" key={i.feature}>
                      <span className="w-name">{i.label || i.feature}</span>
                      <span className="w-track">
                        {isNum(i.start) && isNum(cur) && <i className="w-link" style={{ left: pos(Math.min(i.start, cur)), width: `calc(${pos(Math.max(i.start, cur))} - ${pos(Math.min(i.start, cur))})`, background: c.dom } as CSSProperties} />}
                        {isNum(i.start) && <i className="w-dot start" style={{ left: pos(i.start) }} />}
                        {isNum(cur) && <i className="w-dot cur" style={{ left: pos(cur), background: c.dom }} />}
                      </span>
                      <span className="r num muted">{fmtNum(i.start, 2)}</span>
                      <span className="r num strong">
                        {fmtNum(cur, 2)}
                        {d !== null && Math.abs(d) >= 0.005 && <small className={d > 0 ? 'up' : 'down'}>{fmtSigned(d, 2)}</small>}
                      </span>
                      <span className="r num refit-cell">
                        {r && isNum(r.before) && isNum(r.after) ? (
                          <>
                            {fmtNum(r.before, 2)} → <b>{fmtNum(r.after, 2)}</b>
                          </>
                        ) : (
                          ''
                        )}
                      </span>
                    </div>
                  );
                })}
              </div>
              <p className="hint weights-note">
                {res
                  ? `Веса переобучены на ${fmtNum(res.n_marks)} ${plural(res.n_marks, 'отметке', 'отметках', 'отметках')} проверок: в последней колонке — до и после.`
                  : 'Веса доучиваются логистической регрессией на результатах проверок с притяжением к экспертным — десяток отметок модель не ломает.'}
              </p>
            </>
          );
        }}
      </Async>
    </Card>
  );
}

/** Разница в днях словами — ровно то, что показывает число, без округления в чью-либо пользу. */
function leadWords(v: number | null | undefined): string {
  if (!isNum(v)) return 'не посчитано';
  const d = fmtAvg(Math.abs(v));
  const unit = Number.isInteger(v) ? plural(Math.abs(v), 'день', 'дня', 'дней') : 'дня';
  if (v > 0) return `Домовой раньше на ${d} ${unit}`;
  if (v < 0) return `Домовой позже на ${d} ${unit}`;
  return 'одновременно';
}
function signedDays(v: number | null | undefined): string {
  return isNum(v) ? fmtSigned(v, decimals(v)) : '—';
}

function Duel({ label, hint, dom, base, baseName = 'подсчёт жалоб', fmt, extra }: { label: string; hint?: string; dom: number | null | undefined; base: number | null | undefined; baseName?: string; fmt: (v: number) => string; extra?: string }) {
  return (
    <div className="hl">
      <div className="hl-label">{label}</div>
      <div className="hl-main">
        <span className="hl-value num">{isNum(dom) ? fmt(dom) : '—'}</span>
        <span className="hl-vs">
          <small>{baseName}</small>
          <b className="num">{isNum(base) ? fmt(base) : '—'}</b>
        </span>
      </div>
      {hint && <div className="hl-hint">{hint}</div>}
      {extra && <div className="hl-hint">{extra}</div>}
    </div>
  );
}

function Headline({ p }: { p: ProofReport }) {
  const al = p.alarm ?? null;
  const dom = al?.domovoy ?? null;
  const same = al?.baseline_same_volume ?? null;
  const ls = al?.lead_same_volume ?? null;
  const m = p.metrics ?? ({} as ProofReport['metrics']);
  const fixed = p.metrics_fixed ?? null;
  const seeds = arr(p.seeds);
  const many = seeds.length > 1;
  const thr = isNum(same?.threshold) ? `порог подсчёта подобран: ${fmtAvg(same.threshold)} ${Number.isInteger(same.threshold) ? plural(same.threshold, 'жалоба', 'жалобы', 'жалоб') : 'жалобы'} за 30 дней${many ? ' (в среднем по зёрнам)' : ''}` : undefined;
  const perDay = isNum(dom?.houses_per_day) ? `тревог в день: ${fmtNum(dom.houses_per_day, 1)}${isNum(same?.houses_per_day) ? ` и ${fmtNum(same.houses_per_day, 1)}` : ''}` : undefined;
  return (
    <Card className="headline-card" pad={false}>
      <div className="hl-grid">
        {dom && same && <Duel label="Точность тревог при равном их числе" dom={dom.precision} base={same.precision} fmt={(v) => fmtPct(v)} hint="доля тревог по домам, где дефект действительно есть" extra={perDay} />}
        {dom && same && <Duel label="Найдено дефектов" dom={dom.recall} base={same.recall} fmt={(v) => fmtPct(v)} hint="доля домов со скрытым дефектом, по которым была тревога" extra={thr} />}
        {ls && (isNum(ls.baseline_never) || isNum(ls.domovoy_never)) && (
          <div className="hl">
            <div className="hl-label">Дефектов, которые подсчёт не нашёл вовсе</div>
            <div className="hl-main">
              <span className="hl-value num">{fmtAvg(ls.baseline_never, 1)}</span>
              <span className="hl-vs">
                <small>не нашёл Домовой</small>
                <b className="num">{fmtAvg(ls.domovoy_never, 1)}</b>
              </span>
            </div>
            <div className="hl-hint">
              при равном числе тревог{many ? ' · в среднем на одно зерно отчёта' : ''}
              {isNum(ls.compared) ? ` · нашли оба: ${fmtAvg(ls.compared, 1)}` : ''}
            </div>
          </div>
        )}
        <div className="hl">
          <div className="hl-label">Точность первой двадцатки</div>
          <div className="hl-main">
            <span className="hl-value num">{isNum(m.domovoy?.p20) ? fmtPct(m.domovoy.p20) : '—'}</span>
            <span className="hl-vs">
              {fixed && (
                <>
                  <small>до обучения</small>
                  <b className="num">{fmtPct(fixed.p20)}</b>
                </>
              )}
              <small>подсчёт жалоб</small>
              <b className="num">{fmtPct(m.baseline_top?.p20)}</b>
            </span>
          </div>
          <div className="hl-hint">{fixed ? 'после обучения на отметках проверок · ' : ''}первые 20 домов на каждый день</div>
        </div>
      </div>
      <p className="hl-note">
        Настройка велась на зёрнах 1 и 2, отчёт — на {seeds.length === 1 ? 'зерне' : 'зёрнах'} {seeds.length ? seeds.join(', ') : '—'}
        {seeds.includes(11)
          ? ' (зерно 11 — демо-город, его данные открывались при разработке; остальные до отчёта не открывались)'
          : ', которые до отчёта не открывались'}. Числа — среднее на один город. Исходная метрика — первые 20 домов на каждый день; сравнение тревог и
        рабочая очередь добавлены после первого прогона, потому что исходная упирается в длину списка.
      </p>
    </Card>
  );
}

function AlarmTable({ p }: { p: ProofReport }) {
  const al = p.alarm;
  if (!al || !(al.domovoy || al.baseline_same_volume || al.baseline_threshold)) return null;
  const thr = (n: number | null | undefined) => (isNum(n) ? `от ${fmtAvg(n)} ${Number.isInteger(n) ? plural(n, 'жалобы', 'жалоб', 'жалоб') : 'жалобы'} за 30 дней` : 'порог жалоб за 30 дней');
  const rows = [
    { name: 'Домовой', sub: 'статус «риск» и выше', v: al.domovoy, strong: true },
    { name: 'Подсчёт жалоб, столько же тревог', sub: thr(al.baseline_same_volume?.threshold), v: al.baseline_same_volume },
    { name: 'Подсчёт жалоб, привычный порог', sub: thr(al.baseline_threshold?.threshold), v: al.baseline_threshold },
  ].filter((r) => r.v);
  return (
    <Card title="Сигналы тревоги" aside={<span className="hint">без ограничения длины списка</span>} pad={false}>
      <div className="table-wrap">
        <table className="table ptable">
          <thead>
            <tr>
              <th>Кто поднимает тревогу</th>
              <th className="r">домов в день</th>
              <th className="r">точность</th>
              <th className="r">найдено дефектов</th>
              <th className="r" title="Медиана дней от начала дефекта до первой тревоги">
                задержка
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.name} className={r.strong ? 'strong' : ''}>
                <td>
                  {r.name}
                  <small>{r.sub}</small>
                </td>
                <td className="r num">{fmtNum(r.v?.houses_per_day, 1)}</td>
                <td className="r num">{fmtPct(r.v?.precision)}</td>
                <td className="r num">{fmtPct(r.v?.recall)}</td>
                <td className="r num">{isNum(r.v?.median_delay_days) ? `${fmtAvg(r.v.median_delay_days, 1)} дн.` : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function QueueTable({ p }: { p: ProofReport }) {
  const q = p.queue;
  if (!q || !(q.domovoy || q.baseline)) return null;
  const rows = [
    { name: 'Очередь Домового', v: q.domovoy, strong: true },
    { name: 'Очередь по числу жалоб', v: q.baseline },
  ].filter((r) => r.v);
  return (
    <Card title="Рабочая очередь" aside={<span className="hint">{isNum(q.visits_per_week) ? `${fmtAvg(q.visits_per_week)} ${plural(q.visits_per_week, 'выезд', 'выезда', 'выездов')} в неделю · ` : ''}дом не проверяют повторно 60 дней</span>} pad={false}>
      <div className="table-wrap">
        <table className="table ptable">
          <thead>
            <tr>
              <th>Кто составляет очередь</th>
              <th className="r">выездов</th>
              <th className="r" title="Доля выездов в дома, где дефект действительно есть">
                точность
              </th>
              <th className="r">найдено дефектов</th>
              <th className="r" title="Медиана дней от начала дефекта до выезда">
                задержка
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.name} className={r.strong ? 'strong' : ''}>
                <td>{r.name}</td>
                <td className="r num">{fmtAvg(r.v?.visits, 1)}</td>
                <td className="r num">{fmtPct(r.v?.precision)}</td>
                <td className="r num">{fmtPct(r.v?.recall)}</td>
                <td className="r num">{isNum(r.v?.median_delay_days) ? `${fmtAvg(r.v.median_delay_days, 1)} дн.` : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function Speed({ p }: { p: ProofReport }) {
  const lead = p.lead ?? ({} as ProofReport['lead']);
  const q = p.queue ?? null;
  const rows: { name: string; sub: string; l: Partial<LeadStats>; mean?: number | null }[] = [];
  if (p.alarm?.lead_same_volume) rows.push({ name: 'Тревоги при равном их числе', sub: 'первая тревога Домового против первой тревоги подсчёта', l: p.alarm.lead_same_volume });
  if (p.alarm?.lead_threshold) rows.push({ name: 'Тревоги против привычного порога', sub: 'подсчёт с порогом жалоб за 30 дней', l: p.alarm.lead_threshold });
  if (q && (isNum(q.lead_median_days) || isNum(q.compared)))
    rows.push({ name: 'Рабочая очередь', sub: 'день выезда по очереди Домового и по очереди подсчёта', l: { median_days: q.lead_median_days ?? null, earlier_share: q.earlier_share ?? null, compared: q.compared ?? null, baseline_never: q.baseline_never ?? null, domovoy_never: q.domovoy_never ?? null }, mean: q.lead_mean_days });
  rows.push({ name: 'Первые 20 домов на день', sub: 'исходная метрика', l: { median_days: lead.median_days, earlier_share: null, compared: lead.compared, baseline_never: lead.baseline_never, domovoy_never: lead.domovoy_never ?? null } });
  return (
    <Card title="Скорость обнаружения" aside={<span className="hint">только дефекты, найденные обоими способами · плюс — Домовой раньше, минус — позже{arr(p.seeds).length > 1 ? ' · числа — средние по зёрнам' : ''}</span>} pad={false}>
      <div className="table-wrap">
        <table className="table ptable">
          <thead>
            <tr>
              <th>Что сравнивается</th>
              <th className="r">медиана, дней</th>
              <th className="r" title="Доля дефектов, которые Домовой заметил раньше подсчёта">
                Домовой раньше
              </th>
              <th className="r" title="Дефекты, найденные обоими способами">
                сравнимых
              </th>
              <th className="r">не нашёл подсчёт</th>
              <th className="r">не нашёл Домовой</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.name}>
                <td>
                  {r.name}
                  <small>{r.sub}</small>
                </td>
                <td className="r">
                  <span className="num">{signedDays(r.l.median_days)}</span>
                  <small>
                    {leadWords(r.l.median_days)}
                    {isNum(r.mean) ? ` · среднее ${signedDays(r.mean)}` : ''}
                  </small>
                </td>
                <td className="r num">{fmtPct(r.l.earlier_share)}</td>
                <td className="r num">{fmtAvg(r.l.compared, 1)}</td>
                <td className="r num">{fmtAvg(r.l.baseline_never, 1)}</td>
                <td className="r num">{fmtAvg(r.l.domovoy_never, 1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function ProofView({ p }: { p: ProofReport }) {
  const c = useColors();
  const text = p.text ?? ({} as ProofReport['text']);
  const curve = arr(p.learning_curve);
  const tl = arr(p.timeline);
  const traps = arr(p.traps);
  const passed = traps.filter((t) => t.passed).length;
  const totals = p.totals ?? null;
  const heldout = arr(text.heldout_curve).filter((x) => x && isNum(x.month));
  const fixedOn = !!p.metrics_fixed;
  const alarm = <AlarmTable p={p} />;
  const queue = <QueueTable p={p} />;
  const both = !!(p.alarm && p.queue);
  const hist = arr(p.lead?.histogram).map((h) => ({ label: String(h.bucket), value: isNum(h.count) ? h.count : 0 }));

  return (
    <div className="proof">
      <Headline p={p} />

      {(p.alarm || p.queue) && (
        <div className={`proof-row${both ? ' bottom' : ''}`}>
          {alarm}
          {queue}
        </div>
      )}

      <Speed p={p} />

      <div className="proof-row top">
        <Card title="Первые 20 на день: разница во времени" aside={<span className="hint">число дефектов</span>}>
          {hist.length > 0 ? (
            <>
              <div className="chart-cap">На сколько Домовой раньше подсчёта жалоб{isNum(p.lead?.compared) ? ` (найдены обоими: ${fmtNum(p.lead.compared)})` : ''}</div>
              <Bars data={hist} color={c.dom} unit="дефектов" height={170} />
            </>
          ) : (
            <Empty compact title="Гистограмма не передана" />
          )}
        </Card>
        <Card
          title={fixedOn ? 'Первые 20 на день: четыре подхода' : 'Первые 20 на день: три подхода'}
          aside={
            <span className="hint">
              {totals && isNum(totals.houses) ? `${fmtNum(totals.houses)} ${plural(totals.houses, 'дом', 'дома', 'домов')} · ` : ''}
              {totals && isNum(totals.appeals) ? `${fmtNum(totals.appeals)} ${plural(totals.appeals, 'обращение', 'обращения', 'обращений')} · ` : ''}
              {totals && isNum(totals.defects) ? `скрытых дефектов: ${fmtNum(totals.defects)} · ` : ''}
              K = {isNum(p.k) ? p.k : '—'}
            </span>
          }
        >
          <Comparison p={p} />
        </Card>
      </div>

      <div className="proof-row mid">
        <Card title="Лестница ловушек" aside={<span className="hint">пройдено <b className="num">{passed}</b> из <b className="num">{traps.length}</b></span>}>
          <Traps traps={traps} />
        </Card>
        <div className="proof-col">
          <Card title="Понимание текста">
            <div className="text-q">
              <div className="cmp-title">
                Качество определения темы (F1)
                <small>отложенные формулировки не встречались при настройке</small>
              </div>
              <CompareBars
                rows={[
                  { name: 'Все обращения', value: text.f1_all, color: c.dom, strong: true },
                  { name: 'Отложенные формулировки', value: text.f1_heldout, color: c.base },
                ]}
                fmt={(v) => fmtNum(v, 2)}
              />
              {(isNum(text.accuracy_all) || isNum(text.accuracy_heldout)) && (
                <>
                  <div className="cmp-title second">
                    Доля верно определённых тем
                    <small>та же проверка, но в процентах обращений</small>
                  </div>
                  <CompareBars
                    rows={[
                      { name: 'Все обращения', value: text.accuracy_all, color: c.dom, strong: true },
                      { name: 'Отложенные формулировки', value: text.accuracy_heldout, color: c.base },
                    ]}
                    fmt={(v) => fmtPct(v)}
                  />
                </>
              )}
              {heldout.length > 0 && (
                <div className="heldout">
                  <div className="cmp-title second">
                    Как система выучивает новые формулировки
                    <small>доля верных тем на отложенных формулировках — по месяцам с их появления</small>
                  </div>
                  {heldout.length > 1 ? (
                    <TimeChart
                      labels={heldout.map((x) => String(x.month))}
                      series={[{ key: 'acc', name: 'Верных тем', color: c.dom, values: heldout.map((x) => x.accuracy), area: true }]}
                      height={150}
                      yMax={1}
                      yFmt={(v) => fmtPct(v)}
                      xFmt={(m) => `${m}-й мес.`}
                      xTip={(m) => `${m}-й месяц после появления формулировок`}
                      title="Точность на отложенных формулировках по месяцам"
                    />
                  ) : (
                    <p className="hint">
                      {heldout[0].month}-й месяц: {fmtPct(heldout[0].accuracy)} — для кривой нужно хотя бы два месяца.
                    </p>
                  )}
                </div>
              )}
              <dl className="text-stats">
                <div>
                  <dt>Адреса сведены верно</dt>
                  <dd className="num">{fmtPct(text.address_match)}</dd>
                </div>
                {isNum(text.address_resolved) && (
                  <div>
                    <dt>Обращений с найденным домом</dt>
                    <dd className="num">{fmtPct(text.address_resolved)}</dd>
                  </div>
                )}
                <div>
                  <dt>Точность склейки дублей</dt>
                  <dd className="num">{fmtPct(text.dedup_precision)}</dd>
                </div>
                <div>
                  <dt>Чистота инцидентов</dt>
                  <dd className="num">{fmtPct(text.incident_purity)}</dd>
                </div>
              </dl>
            </div>
          </Card>
          <Card title="Кривая обучения" aside={<span className="hint">точность в первых 20 по месяцам</span>}>
            {curve.length > 1 ? (
              <TimeChart
                legend
                labels={curve.map((x) => String(x.month))}
                series={[
                  { key: 'learned', name: 'После обучения', color: c.dom, values: curve.map((x) => x.learned_p20) },
                  { key: 'fixed', name: 'Экспертные веса', color: c.base, values: curve.map((x) => x.fixed_p20), dashed: true },
                ]}
                height={190}
                yMax={1}
                yFmt={(v) => fmtPct(v)}
                xFmt={fmtMonth}
              />
            ) : (
              <Empty compact title="Кривая обучения не передана" />
            )}
          </Card>
          <Card title="Точность в первых 20 во времени" aside={<span className="hint">по неделям</span>}>
            {tl.length > 1 ? (
              <TimeChart
                legend
                labels={tl.map((x) => String(x.date))}
                series={[
                  { key: 'dom', name: 'Домовой', color: c.dom, values: tl.map((x) => x.domovoy_p20), area: true },
                  { key: 'base', name: 'Топ по числу жалоб', color: c.base, values: tl.map((x) => x.baseline_p20), dashed: true },
                ]}
                height={200}
                yMax={1}
                yFmt={(v) => fmtPct(v)}
                xFmt={fmtMonth}
                xTip={fmtDateLong}
              />
            ) : (
              <Empty compact title="Ряд точности не передан" />
            )}
          </Card>
        </div>
      </div>

      <details className="work-disclosure"><summary>Веса расчёта</summary><WeightsView /></details>
    </div>
  );
}

export function Proof() {
  const q = useApi<ProofReport | 'pending'>(() => api.proofOrPending(), []);
  const pending = q.data === 'pending';
  // отчёт по зёрнам считается отдельно от базы: пока его нет, раз в 20 секунд проверяем снова
  useEffect(() => {
    if (!pending) return;
    const t = window.setInterval(q.reload, 20000);
    return () => window.clearInterval(t);
  }, [pending, q.reload]);
  return (
    <div className="page page-proof">
      <header className="work-page-heading">
        <h1>Качество расчёта</h1>
      </header>
      <Async q={q} rows={12}>
        {(p) =>
          p !== 'pending' ? (
            <ProofView p={p} />
          ) : (
            <div className="proof">
              <Card>
                <div className="pending">
                  <div>
                    <b>Отчёт о качестве ещё собирается</b>
                    <p>Страница автоматически проверит, когда он будет готов.</p>
                  </div>
                  <button className="btn btn-small" onClick={q.reload}>
                    Проверить сейчас
                  </button>
                </div>
              </Card>
              <details className="work-disclosure"><summary>Веса расчёта</summary><WeightsView /></details>
            </div>
          )
        }
      </Async>
    </div>
  );
}
