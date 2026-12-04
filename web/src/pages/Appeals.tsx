// Экран «Обращения»: как машина поняла каждое обращение, исправление темы в один клик.
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import type { Appeal, AppealsPage } from '../api';
import { arr, channelLabel, fmtDateTime, fmtNum, isNum, KNOWN_CHANNELS } from '../lib';
import { useApi, useApp } from '../state';
import { Async, Card, Conf, FactTags, Pager, Select } from '../ui';
import { AppealText } from './House';

const LIMIT = 30;
const ADDR_CONFIDENT = 0.75;
const TOPIC_CONFIDENT = 0.45;

function AppealRow({ a, onCorrected }: { a: Appeal; onCorrected: (id: number, topicName: string) => void }) {
  const { meta } = useApp();
  const [busy, setBusy] = useState(false);
  const [fixed, setFixed] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const topics = arr(a.topics);
  const current = topics[0]?.topic ?? '';
  const lowTopic = topics.length === 0 || !topics.some((t) => isNum(t.conf) && t.conf >= TOPIC_CONFIDENT);
  const lowAddr = !isNum(a.house_id) || !isNum(a.addr_confidence) || a.addr_confidence < ADDR_CONFIDENT;

  const correct = async (topic: string) => {
    if (!topic || topic === current) return;
    setBusy(true);
    setErr(null);
    try {
      await api.correctAppeal(a.appeal_id, topic);
      setFixed(topic);
      onCorrected(a.appeal_id, arr(meta.topics).find((t) => t.code === topic)?.name ?? topic);
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Не удалось сохранить исправление.');
    } finally {
      setBusy(false);
    }
  };
  const fixedName = fixed ? (arr(meta.topics).find((t) => t.code === fixed)?.name ?? fixed) : null;

  return (
    <li className={`appeal-row${a.relevant === false ? ' irrelevant' : ''}${lowTopic || lowAddr ? ' uncertain' : ''}`}>
      <div className="appeal-main">
        <div className="appeal-meta">
          <span className="num">№ {a.appeal_id}</span>
          <span className="num">{fmtDateTime(a.registered_at)}</span>
          <span className="channel">{channelLabel(a.channel)}</span>
          {isNum(a.duplicate_of) && <span className="fact">дубль обращения № {a.duplicate_of}</span>}
          {a.relevant === false && <span className="fact">не относится к инспекции</span>}
        </div>
        <AppealText a={a} />
        <FactTags facts={a.facts} />
      </div>

      <div className="appeal-understood">
        <div className="und-block">
          <div className="und-cap">Тема</div>
          {topics.length ? (
            topics.map((t) => (
              <div className="und-topic" key={t.topic}>
                <span>{t.name || t.topic}</span>
                <Conf value={t.conf} low={TOPIC_CONFIDENT} />
              </div>
            ))
          ) : (
            <span className="muted">не определена</span>
          )}
          {fixedName && <div className="msg-ok">Исправлено на «{fixedName}» — пример уйдёт в дообучение</div>}
          {err && <div className="msg-err">{err}</div>}
          <label className="correct">
            <select value="" disabled={busy} onChange={(e) => correct(e.target.value)} aria-label="Исправить тему">
              <option value="">{busy ? 'сохраняем…' : 'исправить тему…'}</option>
              {arr(meta.topics)
                .filter((t) => t.code !== current)
                .map((t) => (
                  <option key={t.code} value={t.code}>
                    {t.name}
                  </option>
                ))}
            </select>
          </label>
        </div>
        <div className="und-block">
          <div className="und-cap">Адрес</div>
          <div className="und-addr">
            <span className="raw" title="Как написал заявитель">
              {a.raw_address ? `«${a.raw_address}»` : 'адрес не указан'}
            </span>
            <svg viewBox="0 0 20 10" width="18" height="9" aria-hidden="true">
              <path d="M0 5h16M12 1l5 4-5 4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            {isNum(a.house_id) ? <Link to={`/house/${a.house_id}`}>{a.address || `дом ${a.house_id}`}</Link> : <span className="unresolved">дом не найден</span>}
          </div>
          <div className="und-conf">
            <Conf value={a.addr_confidence} low={ADDR_CONFIDENT} />
            {lowAddr && <span className="hint">в риск не идёт — ждёт разбора</span>}
          </div>
        </div>
        <div className="und-block">
          <div className="und-cap">Инцидент</div>
          {isNum(a.incident_id) ? (
            isNum(a.house_id) ? (
              <Link to={`/house/${a.house_id}`} className="num">
                № {a.incident_id}
              </Link>
            ) : (
              <span className="num">№ {a.incident_id}</span>
            )
          ) : (
            <span className="muted">не привязано</span>
          )}
        </div>
      </div>
    </li>
  );
}

export function Appeals() {
  const { meta, date } = useApp();
  const [channel, setChannel] = useState('');
  const [topic, setTopic] = useState('');
  const [uncertain, setUncertain] = useState(false);
  const [offset, setOffset] = useState(0);
  const [lastFix, setLastFix] = useState<string | null>(null);
  const q = useApi<AppealsPage>(
    () => api.appeals({ date, channel: channel || undefined, topic: topic || undefined, uncertain, limit: LIMIT, offset }),
    [date, channel, topic, uncertain, offset],
  );
  const set = <T,>(fn: (v: T) => void) => (v: T) => {
    fn(v);
    setOffset(0);
  };
  // коды каналов в справочнике /api/meta не передаются: берём известные и те, что встретились
  const channels = useMemo(() => {
    const fromMeta = arr(meta.channels);
    if (fromMeta.length) {
      const known = fromMeta.map((c) => ({ value: c.code, label: c.name || channelLabel(c.code) }));
      const extra = channel && !known.some((k) => k.value === channel) ? [{ value: channel, label: channelLabel(channel) }] : [];
      return [...known, ...extra];
    }
    const s = new Set<string>(KNOWN_CHANNELS);
    for (const a of arr(q.data?.items)) if (a?.channel) s.add(a.channel);
    if (channel) s.add(channel);
    return [...s].map((c) => ({ value: c, label: channelLabel(c) }));
  }, [q.data, channel, meta.channels]);
  const total = q.data && isNum(q.data.total) ? q.data.total : 0;

  return (
    <div className="page page-appeals">
      <div className="toolbar">
        <h1>Обращения</h1>
        <div className="filters">
          <Select label="Канал" all="все каналы" value={channel} onChange={set(setChannel)} options={channels} />
          <Select label="Тема" all="все темы" value={topic} onChange={set(setTopic)} options={arr(meta.topics).map((t) => ({ value: t.code, label: t.name }))} />
          <label className={`toggle${uncertain ? ' on' : ''}`}>
            <input type="checkbox" checked={uncertain} onChange={(e) => set(setUncertain)(e.target.checked)} />
            <span>только неуверенные</span>
          </label>
        </div>
        <div className="toolbar-right">
          {lastFix && (
            <span className="msg-ok" role="status">
              {lastFix}
            </span>
          )}
          <span className="hint">
            найдено: <b className="num">{fmtNum(total)}</b> · <mark>подсвечены</mark> слова, по которым определена тема
          </span>
        </div>
      </div>
      <Card pad={false}>
        <Async
          q={q}
          rows={10}
          isEmpty={(d) => arr(d.items).length === 0}
          emptyTitle={uncertain ? 'Очередь неуверенных пуста' : 'Обращений нет'}
          emptyText={uncertain ? 'На эту дату машина уверена во всех обращениях под выбранными фильтрами.' : 'Под выбранные фильтры на эту дату обращений нет.'}
        >
          {(d) => (
            <ul className="appeal-stream">
              {arr(d.items).map((a) => (
                <AppealRow
                  key={a.appeal_id}
                  a={a}
                  onCorrected={(id, name) => {
                    setLastFix(`Обращение № ${id}: тема исправлена на «${name}»`);
                    q.reload();
                  }}
                />
              ))}
            </ul>
          )}
        </Async>
        {total > 0 && (
          <footer className="table-foot">
            <span className="hint">Неуверенные: тема ниже {Math.round(TOPIC_CONFIDENT * 100)} % или адрес ниже {Math.round(ADDR_CONFIDENT * 100)} %</span>
            <Pager offset={offset} limit={LIMIT} total={total} onChange={setOffset} />
          </footer>
        )}
      </Card>
    </div>
  );
}
