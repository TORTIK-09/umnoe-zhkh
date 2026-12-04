// Экран «Приоритеты»: ранжированный список домов + план на неделю, УК и сетевые аварии.
import { Fragment, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api';
import type { Mode, NetIncident, Plan, RankItem, Ranking, UkRow } from '../api';
import { arr, fmtDate, fmtDayMonth, fmtNum, fmtPct, isNum, NET_KIND_LABEL, normStatus, plural, reasonText, STATUSES } from '../lib';
import { useApi, useApp } from '../state';
import { Async, Card, Delta, Pager, RiskNum, ScopeChip, Segmented, Select, Sparkline, StatusChip } from '../ui';

const LIMIT = 50;
// фильтры переживают переход в карточку дома и обратно
const saved = { district: '', uk: '', topic: '', status: '', offset: 0 };

function BaselineCell({ item, k }: { item: RankItem; k: number }) {
  const b = item.baseline_rank;
  // «замечен» — как в определении метрик: первые K и статус «риск» или выше
  const st = normStatus(item.status);
  const inTop = isNum(item.rank) && item.rank <= k && (st === 'риск' || st === 'системная');
  const bInTop = isNum(b) && b <= k;
  let note: { text: string; cls: string } | null = null;
  if (inTop && !bInTop) note = { text: 'подсчёт не видит', cls: 'miss' };
  else if (!inTop && bInTop) note = { text: 'в топе подсчёта', cls: 'false' };
  return (
    <div className="basecell" title="Место дома, если просто считать жалобы за 30 дней">
      <span className="num">{isNum(b) ? `№ ${fmtNum(b)}` : 'жалоб нет'}</span>
      {note && <small className={note.cls}>{note.text}</small>}
    </div>
  );
}

function RankTable({ data, k, showCut }: { data: Ranking; k: number; showCut: boolean }) {
  const nav = useNavigate();
  const items = arr(data.items);
  return (
    <div className="table-wrap">
      <table className="table rank-table">
        <thead>
          <tr>
            <th className="c-rank">№</th>
            <th>Адрес</th>
            <th className="c-risk">Риск</th>
            <th className="c-delta" title="Изменение риска за 7 дней">
              7 дн.
            </th>
            <th>Статус</th>
            <th title="Где искать причину">Уровень</th>
            <th className="c-reason">Главная причина</th>
            <th className="c-spark">30 дней</th>
            <th className="c-base" title="Место дома при простом подсчёте жалоб за 30 дней">
              По подсчёту
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((it, i) => {
            const cut = showCut && it.rank === k && i < items.length - 1;
            return (
              <Fragment key={it.house_id}>
                <tr
                  className="row-link"
                  tabIndex={0}
                  onClick={() => nav(`/house/${it.house_id}`)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') nav(`/house/${it.house_id}`);
                  }}
                >
                  <td className="c-rank num">{isNum(it.rank) ? it.rank : '—'}</td>
                  <td className="c-addr">
                    <Link to={`/house/${it.house_id}`} onClick={(e) => e.stopPropagation()}>
                      {it.address || `Дом ${it.house_id}`}
                    </Link>
                    <small>
                      <span className="addr-sub">
                        {it.district || '—'} · {it.uk_name || 'УК не указана'}
                      </span>
                      {it.inspected && <span className="inspected" title="По дому есть отметка проверки">проверен</span>}
                    </small>
                  </td>
                  <td className="c-risk">
                    <RiskNum risk={it.risk} />
                  </td>
                  <td className="c-delta">
                    <Delta value={it.delta7} />
                  </td>
                  <td>
                    <StatusChip status={it.status} />
                  </td>
                  <td>
                    <ScopeChip scope={it.scope} />
                  </td>
                  <td className="c-reason">
                    <div className="reason-wrap" title={reasonText(it.reason, it.top_topic_name) || undefined}>
                      {it.top_topic_name && <span className="topic-tag">{it.top_topic_name}</span>}
                      <span className="reason">{reasonText(it.reason, it.top_topic_name) || '—'}</span>
                    </div>
                  </td>
                  <td className="c-spark">
                    <Sparkline values={it.spark} />
                  </td>
                  <td className="c-base">
                    <BaselineCell item={it} k={k} />
                  </td>
                </tr>
                {cut && (
                  <tr className="cut-row" aria-hidden="true">
                    <td colSpan={9}>
                      <span>первые {k} — недельная мощность инспекции</span>
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function UkBlock({ date }: { date: string }) {
  const q = useApi<UkRow[]>(() => api.uks(date), [date]);
  return (
    <Card title="Управляющие компании" pad={false}>
      <Async q={q} compact rows={5} isEmpty={(d) => arr(d).length === 0} emptyTitle="Нет данных по компаниям">
        {(rows) => {
          const list = arr(rows);
          const max = Math.max(2, ...list.map((r) => (isNum(r.ratio) ? r.ratio : 0)));
          return (
            <table className="table mini">
              <thead>
                <tr>
                  <th>Компания</th>
                  <th className="r" title="Во сколько раз частота инцидентов выше ожидаемой для таких домов">
                    к норме
                  </th>
                  <th className="r" title="Доля инцидентов, вернувшихся после закрытия">
                    возвраты
                  </th>
                  <th className="r" title="Медианный срок закрытия, дней">
                    срок
                  </th>
                </tr>
              </thead>
              <tbody>
                {list.map((r) => (
                  <tr key={String(r.uk_id)} className={r.flag ? 'flagged' : ''}>
                    <td>
                      <div className="uk-name">
                        {r.flag && <i className="flag-dot" title="Частоты выше нормы по многим домам — проверять компанию" />}
                        <span>{r.name || `УК ${r.uk_id}`}</span>
                      </div>
                      <div className="ratio-track" title={isNum(r.prob_worse) ? `Вероятность, что хуже нормы: ${fmtPct(r.prob_worse)}` : undefined}>
                        <i className="ratio-one" style={{ left: `${(1 / max) * 100}%` }} />
                        <i className="ratio-bar" style={{ width: `${isNum(r.ratio) ? Math.min(100, (r.ratio / max) * 100) : 0}%` }} />
                      </div>
                    </td>
                    <td className="r num strong">{isNum(r.ratio) ? `×${fmtNum(r.ratio, 2)}` : '—'}</td>
                    <td className="r num">{fmtPct(r.reopen_share)}</td>
                    <td className="r num">{isNum(r.median_close_days) ? `${fmtNum(r.median_close_days, r.median_close_days % 1 ? 1 : 0)} дн.` : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          );
        }}
      </Async>
    </Card>
  );
}

function NetBlock({ date }: { date: string }) {
  const q = useApi<NetIncident[]>(() => api.networks(date), [date]);
  return (
    <Card
      title="Сетевые аварии"
      aside={
        <Link className="hint link" to="/map">
          на карте
        </Link>
      }
      pad={false}
    >
      <Async q={q} compact rows={3} isEmpty={(d) => arr(d).length === 0} emptyTitle="Сетевых аварий нет" emptyText="На эту дату дома не объединены в сетевые инциденты.">
        {(rows) => (
          <ul className="netlist">
            {arr(rows)
              .slice(0, 6)
              .map((n) => {
                const hs = arr(n.houses).length;
                return (
                  <li key={String(n.net_id)}>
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
                    <div className="net-note">Причина в сети — риск домов не завышается</div>
                  </li>
                );
              })}
          </ul>
        )}
      </Async>
    </Card>
  );
}

function PlanDialog({ date, mode, onClose }: { date: string; mode: Mode; onClose: () => void }) {
  const [visitsText, setVisitsText] = useState('20');
  const visits = Math.max(1, Math.min(200, Math.round(Number(visitsText) || 20)));
  const [applied, setApplied] = useState(20);
  useEffect(() => {
    const t = window.setTimeout(() => setApplied(visits), 300);
    return () => window.clearTimeout(t);
  }, [visits]);
  const q = useApi<Plan>(() => api.plan(date, applied, mode), [date, applied, mode]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog" role="dialog" aria-modal="true" aria-label="План на неделю">
        <header className="dialog-head">
          <div>
            <h2>План проверок на неделю</h2>
            <div className="hint">по состоянию на {fmtDate(date)} · дома с наибольшим риском, сгруппированы по районам</div>
          </div>
          <label className="visits">
            <span>выездов</span>
            <input type="number" min={1} max={200} value={visitsText} onChange={(e) => setVisitsText(e.target.value)} />
          </label>
          <button className="icon-btn" onClick={onClose} aria-label="Закрыть">
            <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
              <path d="M3 3l10 10M13 3L3 13" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            </svg>
          </button>
        </header>
        <div className="dialog-body">
          <Async q={q} isEmpty={(d) => arr(d.groups).every((g) => arr(g.items).length === 0)} emptyTitle="Проверять нечего" emptyText="На эту дату нет непроверенных домов со статусом «риск» или «системная».">
            {(plan) => (
              <div className="plan">
                {arr(plan.groups).map((g) => {
                  const items = arr(g.items);
                  if (!items.length) return null;
                  return (
                    <section key={g.district} className="plan-group">
                      <h3>
                        {g.district || 'Район не указан'}
                        <span className="num">
                          {items.length} {plural(items.length, 'выезд', 'выезда', 'выездов')}
                        </span>
                      </h3>
                      <ol>
                        {items.map((it) => (
                          <li key={it.house_id}>
                            <RiskNum risk={it.risk} />
                            <div className="plan-main">
                              <Link to={`/house/${it.house_id}`} onClick={onClose}>
                                {it.address}
                              </Link>
                              <small>
                                {it.top_topic_name ? `${it.top_topic_name} · ` : ''}
                                {reasonText(it.reason, it.top_topic_name)}
                              </small>
                            </div>
                            <ScopeChip scope={it.scope} small />
                          </li>
                        ))}
                      </ol>
                    </section>
                  );
                })}
              </div>
            )}
          </Async>
        </div>
      </div>
    </div>
  );
}

export function Priorities() {
  const { meta, date, mode, setMode } = useApp();
  const [district, setDistrict] = useState(saved.district);
  const [uk, setUk] = useState(saved.uk);
  const [topic, setTopic] = useState(saved.topic);
  const [status, setStatus] = useState(saved.status);
  const [offset, setOffset] = useState(saved.offset);
  const [planOpen, setPlanOpen] = useState(false);
  Object.assign(saved, { district, uk, topic, status, offset });

  const set = (fn: (v: string) => void) => (v: string) => {
    fn(v);
    setOffset(0);
  };
  const q = useApi<Ranking>(
    () => api.ranking({ date, district: district || undefined, uk_id: uk || undefined, topic: topic || undefined, status: status || undefined, mode, limit: LIMIT, offset }),
    [date, district, uk, topic, status, mode, offset],
  );
  const filtered = !!(district || uk || topic || status);
  const k = isNum(meta.k) ? meta.k : 20;
  const total = q.data && isNum(q.data.total) ? q.data.total : 0;

  return (
    <div className="page page-priorities">
      <div className="pri-main">
        <div className="toolbar">
          <h1>Приоритеты проверок</h1>
          <div className="filters">
            <Select label="Район" all="все районы" value={district} onChange={set(setDistrict)} options={arr(meta.districts).map((d) => ({ value: d, label: d }))} />
            <Select label="УК" all="все компании" value={uk} onChange={set(setUk)} options={arr(meta.uks).map((u) => ({ value: String(u.uk_id), label: u.name }))} />
            <Select
              label="Тема"
              all="все темы"
              value={topic}
              onChange={set(setTopic)}
              options={arr(meta.topics)
                .filter((t) => t.inspectable !== false)
                .map((t) => ({ value: t.code, label: t.name }))}
            />
            <Select label="Статус" all="все статусы" value={status} onChange={set(setStatus)} options={STATUSES.map((s) => ({ value: s, label: s }))} />
            {filtered && (
              <button
                className="btn btn-ghost btn-small"
                onClick={() => {
                  setDistrict('');
                  setUk('');
                  setTopic('');
                  setStatus('');
                  setOffset(0);
                }}
              >
                сбросить
              </button>
            )}
          </div>
          <div className="toolbar-right">
            <Segmented<Mode>
              label="Веса модели"
              value={mode}
              onChange={(m) => {
                setMode(m);
                setOffset(0);
              }}
              options={[
                { value: 'fixed', label: 'экспертные веса', title: 'Стартовые веса, заданные экспертом' },
                { value: 'learned', label: 'после обучения', title: 'Веса, дообученные на результатах проверок' },
              ]}
            />
            <button className="btn btn-primary" onClick={() => setPlanOpen(true)}>
              План на неделю
            </button>
          </div>
        </div>

        <Card pad={false} className="card-table">
          <Async q={q} rows={12} isEmpty={(d) => arr(d.items).length === 0} emptyTitle="Домов не найдено" emptyText={filtered ? 'Под выбранные фильтры на эту дату не подходит ни один дом. Сбросьте фильтры.' : 'На эту дату рейтинг пуст.'}>
            {(d) => <RankTable data={d} k={k} showCut={!filtered && offset === 0} />}
          </Async>
          {total > 0 && (
            <footer className="table-foot">
              <span className="hint">
                Всего домов: <b className="num">{fmtNum(total)}</b>
                {filtered ? ' (с учётом фильтров)' : ''} · «по подсчёту жалоб» — место дома, если просто считать обращения за 30 дней
              </span>
              <Pager offset={offset} limit={LIMIT} total={total} onChange={setOffset} />
            </footer>
          )}
        </Card>
      </div>

      <aside className="pri-side">
        <UkBlock date={date} />
        <NetBlock date={date} />
      </aside>

      {planOpen && <PlanDialog date={date} mode={mode} onClose={() => setPlanOpen(false)} />}
    </div>
  );
}
