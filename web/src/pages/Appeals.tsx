import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { ArrowLeft, ArrowRight, CalendarDays, ChartNoAxesColumn, ChevronDown, CircleAlert, FileText, Link2, MapPin, MessageSquare, Tag } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api';
import type { Appeal, AppealsPage } from '../api';
import { arr, channelLabel, fmtDateTime, fmtNum, isNum, KNOWN_CHANNELS } from '../lib';
import { useApi, useApp } from '../state';
import { Async, Card, Conf, FactTags, Highlight, Pager, RiskNum, Select } from '../ui';
import './appeal-desk.css';

const LIMIT = 30;
const TEXT_PREVIEW = 820;
const ADDR_CONFIDENT = 0.75;
const TOPIC_CONFIDENT = 0.45;

function AppealRow({ appeal, onOpen }: { appeal: Appeal; onOpen: () => void }) {
  const topic = appeal.topics[0];
  const address = appeal.address || appeal.raw_address;
  const needsCheck = !isNum(appeal.house_id) || !isNum(appeal.addr_confidence) || appeal.addr_confidence < ADDR_CONFIDENT
    || !appeal.topics.some((item) => isNum(item.conf) && item.conf >= TOPIC_CONFIDENT);
  return (
    <li className="appeal-row" data-needs-check={needsCheck}>
      <div className="appeal-list-main">
        <h2>
          <Link className="appeal-list-link" id={`appeal-link-${appeal.appeal_id}`} to={`/appeals?id=${appeal.appeal_id}`} onClick={onOpen}>
            Обращение № {appeal.appeal_id}<ArrowRight size={16} aria-hidden="true" />
          </Link>
        </h2>
        {address && <p className="appeal-list-address"><MapPin size={16} aria-hidden="true" />{address}</p>}
        <p className="appeal-list-excerpt">{appeal.text.trim() || 'Текст обращения отсутствует'}</p>
      </div>
      <div className="appeal-list-meta">
        <time dateTime={appeal.registered_at}>{fmtDateTime(appeal.registered_at)}</time>
        <span>{channelLabel(appeal.channel)}</span>
        {topic && <span className="appeal-list-topic"><Tag size={14} aria-hidden="true" />{topic.name || topic.topic}</span>}
        {needsCheck && <span className="appeal-list-review"><CircleAlert size={14} aria-hidden="true" />Требует проверки</span>}
      </div>
    </li>
  );
}

function DetailField({ icon: Icon, label, children }: { icon: typeof MapPin; label: string; children: ReactNode }) {
  return (
    <div className="appeal-detail-field">
      <dt><Icon size={18} strokeWidth={1.7} aria-hidden="true" />{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function AppealRisk({ houseId }: { houseId: number }) {
  const { date, mode } = useApp();
  const risk = useApi(() => api.house(houseId, date, mode), [houseId, date, mode], `${houseId}:${date}:${mode}`);
  if (!isNum(risk.data?.risk)) return null;
  return <DetailField icon={ChartNoAxesColumn} label="Риск дома"><RiskNum risk={risk.data.risk} /></DetailField>;
}

function AppealDetails({ appeal, refreshing, onCorrected }: { appeal: Appeal; refreshing: boolean; onCorrected: () => void }) {
  const { meta } = useApp();
  const [section, setSection] = useState<'content' | 'answer'>('content');
  const [expanded, setExpanded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ error: boolean; text: string } | null>(null);
  const currentTopic = appeal.topics[0]?.topic;
  const canExpand = appeal.text.trim().length > TEXT_PREVIEW;
  const text = appeal.text.trim();
  const excerpt = text.slice(0, TEXT_PREVIEW);
  const visibleText = canExpand && !expanded ? `${excerpt.replace(/\s+\S*$/u, '')}…` : text;
  const answer = appeal.answer?.trim();
  const showAnswer = section === 'answer' && !!answer;
  const source = [appeal.subject, appeal.subsubject].filter(Boolean).join(' → ');

  async function correct(topic: string) {
    if (!topic || topic === currentTopic || busy) return;
    setBusy(true);
    setNotice(null);
    try {
      await api.correctAppeal(appeal.appeal_id, topic);
      setNotice({ error: false, text: 'Тема обновлена' });
      onCorrected();
    } catch (error) {
      setNotice({ error: true, text: error instanceof Error ? error.message : 'Не удалось сохранить тему' });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {answer && (
        <div className="appeal-section-nav" role="group" aria-label="Разделы обращения">
          <button type="button" aria-pressed={!showAnswer} onClick={() => setSection('content')}><FileText size={17} aria-hidden="true" />Содержание</button>
          <button type="button" aria-pressed={showAnswer} onClick={() => setSection('answer')}><MessageSquare size={17} aria-hidden="true" />Ответ ведомства</button>
        </div>
      )}
      <div className="appeal-detail-grid">
        <section className="appeal-reading" data-answer={showAnswer} aria-labelledby="appeal-reading-title">
          <h2 id="appeal-reading-title">{showAnswer ? 'Ответ ведомства' : 'Содержание'}</h2>
          {showAnswer ? (
            <>
              {appeal.agency && <p className="appeal-reading-source">{appeal.agency}</p>}
              <p className="appeal-text">{answer}</p>
            </>
          ) : (
            <>
              <div className="appeal-reading-meta">
                <time dateTime={appeal.registered_at}><CalendarDays size={16} aria-hidden="true" />{fmtDateTime(appeal.registered_at)}</time>
                <span><MessageSquare size={16} aria-hidden="true" />{channelLabel(appeal.channel)}</span>
              </div>
              <p className="appeal-text" id="appeal-content">
                {text ? <Highlight text={visibleText} terms={appeal.terms.map((term) => term.term)} /> : 'Текст обращения отсутствует'}
              </p>
              {canExpand && (
                <button className="appeal-expand" type="button" aria-controls="appeal-content" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
                  {expanded ? 'Свернуть текст' : 'Показать полностью'}<ChevronDown size={16} aria-hidden="true" />
                </button>
              )}
              <FactTags facts={appeal.facts} />
              {appeal.answer !== undefined && !answer && <p className="appeal-reading-source">Ответа нет</p>}
            </>
          )}
        </section>
        <aside className="appeal-detail-aside" aria-label="Сведения об обращении">
          <dl>
            <DetailField icon={MapPin} label="Адрес">
              {isNum(appeal.house_id) ? (
                <Link to={`/house/${appeal.house_id}`}>{appeal.address || `Дом № ${appeal.house_id}`}</Link>
              ) : <p>{appeal.raw_address || 'Адрес не указан'}</p>}
              {isNum(appeal.house_id) && appeal.raw_address && appeal.raw_address !== appeal.address && (
                <p className="appeal-reading-source">В обращении: {appeal.raw_address}</p>
              )}
              {isNum(appeal.house_id) ? <Conf value={appeal.addr_confidence} low={ADDR_CONFIDENT} /> : appeal.raw_address && <p className="appeal-reading-source">Дом не найден</p>}
            </DetailField>
            <DetailField icon={Tag} label="Тема">
              {appeal.topics.length ? (
                <ul className="appeal-detail-topics">
                  {appeal.topics.map((topic) => (
                    <li key={topic.topic}>{topic.name || topic.topic}<Conf value={topic.conf} low={TOPIC_CONFIDENT} /></li>
                  ))}
                </ul>
              ) : <p>Тема не определена</p>}
              {source && <p className="appeal-reading-source">Тема в источнике: {source}</p>}
              <select aria-label="Уточнить тему" value="" disabled={busy || refreshing} onChange={(e) => correct(e.target.value)}>
                <option value="">{busy ? 'Сохраняем…' : 'Уточнить тему'}</option>
                {arr(meta.topics).filter((topic) => topic.code !== currentTopic).map((topic) => (
                  <option value={topic.code} key={topic.code}>{topic.name}</option>
                ))}
              </select>
              {notice && <p className={notice.error ? 'msg-err' : 'msg-ok'} role={notice.error ? 'alert' : 'status'}>{notice.text}</p>}
            </DetailField>
            {isNum(appeal.house_id) && <AppealRisk houseId={appeal.house_id} />}
            {isNum(appeal.incident_id) && (
              <DetailField icon={Link2} label="Инцидент">
                {isNum(appeal.house_id) ? <Link to={`/house/${appeal.house_id}`}>№ {appeal.incident_id}</Link> : <span>№ {appeal.incident_id}</span>}
              </DetailField>
            )}
            {isNum(appeal.duplicate_of) && (
              <DetailField icon={Link2} label="Дубль обращения">
                <Link to={`/appeals?id=${appeal.duplicate_of}`}>№ {appeal.duplicate_of}</Link>
              </DetailField>
            )}
          </dl>
        </aside>
      </div>
    </>
  );
}

function AppealScreen({ selectedId, onCorrected }: { selectedId: string; onCorrected: () => void }) {
  const { date } = useApp();
  const appealId = Number(selectedId);
  const valid = /^\d+$/.test(selectedId) && Number.isSafeInteger(appealId) && appealId > 0;
  const q = useApi<AppealsPage>(
    () => valid ? api.appeals({ date, appeal_id: appealId, limit: 1 }) : Promise.resolve({ items: [], total: 0 }),
    [date],
    selectedId,
  );
  const heading = useRef<HTMLHeadingElement>(null);
  useLayoutEffect(() => {
    heading.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: 'instant' });
  }, [selectedId]);

  return (
    <div className="page page-appeals appeal-detail">
      <header className="work-page-heading appeal-detail-heading">
        <Link className="appeal-back" to="/appeals"><ArrowLeft size={17} aria-hidden="true" />К списку обращений</Link>
        <h1 ref={heading} tabIndex={-1}>{valid ? `Обращение № ${appealId}` : 'Обращение'}</h1>
        {q.data?.items[0]?.relevant === false && <p className="appeal-reading-source">Не относится к инспекции</p>}
      </header>
      <Async q={q} rows={4} isEmpty={(data) => !data.items.length} emptyTitle="Обращение не найдено">
        {(data) => (
          <AppealDetails key={data.items[0].appeal_id} appeal={data.items[0]} refreshing={q.loading} onCorrected={() => { q.reload(); onCorrected(); }} />
        )}
      </Async>
    </div>
  );
}

export function Appeals() {
  const { meta, date } = useApp();
  const [params] = useSearchParams();
  const selected = params.get('id');
  const [channel, setChannel] = useState('');
  const [topic, setTopic] = useState('');
  const [uncertain, setUncertain] = useState(false);
  const [offset, setOffset] = useState(0);
  const returnTo = useRef<{ id: number; top: number } | null>(null);
  const q = useApi<AppealsPage>(
    () => api.appeals({ date, channel: channel || undefined, topic: topic || undefined, uncertain, limit: LIMIT, offset }),
    [date, channel, topic, uncertain, offset],
  );
  useLayoutEffect(() => {
    if (selected !== null || !returnTo.current) return;
    const { id, top } = returnTo.current;
    document.getElementById(`appeal-link-${id}`)?.focus({ preventScroll: true });
    window.scrollTo({ top, behavior: 'instant' });
    returnTo.current = null;
  }, [selected]);

  const set = <T,>(fn: (value: T) => void) => (value: T) => {
    fn(value);
    setOffset(0);
  };
  const channels = useMemo(() => {
    const fromMeta = arr(meta.channels);
    if (fromMeta.length) {
      const known = fromMeta.map((entry) => ({ value: entry.code, label: entry.name || channelLabel(entry.code) }));
      const extra = channel && !known.some((entry) => entry.value === channel) ? [{ value: channel, label: channelLabel(channel) }] : [];
      return [...known, ...extra];
    }
    const codes = new Set<string>(KNOWN_CHANNELS);
    for (const appeal of arr(q.data?.items)) if (appeal.channel) codes.add(appeal.channel);
    if (channel) codes.add(channel);
    return [...codes].map((code) => ({ value: code, label: channelLabel(code) }));
  }, [q.data, channel, meta.channels]);
  const total = q.data?.total ?? 0;

  if (selected !== null) return <AppealScreen selectedId={selected} onCorrected={q.reload} />;

  return (
    <div className="page page-appeals">
      <header className="work-page-heading appeal-overview">
        <h1>Все обращения</h1>
        <div className="appeal-overview-count" role="status">
          {q.data && !q.loading && !q.error && (
            <><span>Найдено</span><strong className="num">{fmtNum(total)}</strong></>
          )}
        </div>
      </header>
      <div className="toolbar work-filters">
        <div className="filters">
          <Select label="Канал" all="Все каналы" value={channel} onChange={set(setChannel)} options={channels} />
          <Select label="Тема" all="Все темы" value={topic} onChange={set(setTopic)} options={arr(meta.topics).map((entry) => ({ value: entry.code, label: entry.name }))} />
          <label className={`toggle${uncertain ? ' on' : ''}`}>
            <input type="checkbox" checked={uncertain} onChange={(e) => set(setUncertain)(e.target.checked)} />
            <span>Только требующие проверки</span>
          </label>
        </div>
      </div>
      <Card pad={false}>
        <Async q={q} rows={10} isEmpty={(data) => !data.items.length}
          emptyTitle={uncertain ? 'Нет обращений для проверки' : 'Обращений нет'}>
          {(data) => (
            <ul className="appeal-stream">
              {data.items.map((appeal) => (
                <AppealRow key={appeal.appeal_id} appeal={appeal} onOpen={() => { returnTo.current = { id: appeal.appeal_id, top: window.scrollY }; }} />
              ))}
            </ul>
          )}
        </Async>
        {total > LIMIT && (
          <footer className="table-foot appeal-list-footer"><Pager offset={offset} limit={LIMIT} total={total} onChange={setOffset} /></footer>
        )}
      </Card>
    </div>
  );
}
