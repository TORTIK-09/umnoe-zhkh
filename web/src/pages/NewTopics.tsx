// Экран «Новые темы»: группы обращений, которых нет в словаре; оператор даёт им имя.
import { useMemo, useState } from 'react';
import { api } from '../api';
import type { NewTopic } from '../api';
import { arr, fmtDate, fmtNum, fmtSigned, isNum, plural } from '../lib';
import { useApi, useApp } from '../state';
import { Async, Highlight } from '../ui';

function Cluster({ c }: { c: NewTopic }) {
  const [name, setName] = useState('');
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const shown = saved ?? c.name;
  const terms = arr(c.terms).filter(Boolean);
  const submit = async () => {
    const v = name.trim();
    if (!v || busy) return;
    setBusy(true);
    setErr(null);
    try {
      await api.nameTopic(c.cluster_id, v);
      setSaved(v);
      setEditing(false);
      setName('');
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Не удалось сохранить название.');
    } finally {
      setBusy(false);
    }
  };
  return (
    <article className="cluster card">
      <header className="cluster-head">
        <div>
          <div className="cluster-cap">{shown ? 'Тема названа оператором' : 'Возможная новая тема'}</div>
          <h2 className={shown ? '' : 'unnamed'}>{shown || 'Без названия'}</h2>
        </div>
        <div className="cluster-nums">
          <div>
            <b className="num">{fmtNum(c.size)}</b>
            <span>обращений</span>
          </div>
          <div className={isNum(c.growth30) && c.growth30 > 0 ? 'grow' : ''}>
            <b className="num">{fmtSigned(c.growth30)}</b>
            <span>за 30 дней</span>
          </div>
        </div>
      </header>
      <div className="cluster-body">
        <div className="cluster-meta">
          <span>
            впервые замечена <b className="num">{fmtDate(c.first_seen)}</b>
          </span>
          {arr(c.districts).length > 0 && <span>районы: {arr(c.districts).join(', ')}</span>}
        </div>
        {terms.length > 0 && (
          <div className="terms">
            {terms.map((t) => (
              <span key={t} className="term">
                {t}
              </span>
            ))}
          </div>
        )}
        {arr(c.examples).length > 0 && (
          <ul className="examples">
            {arr(c.examples)
              .slice(0, 4)
              .map((e, i) => (
                <li key={i}>
                  <Highlight text={e} terms={terms} />
                </li>
              ))}
          </ul>
        )}
      </div>
      <footer className="cluster-foot">
        {editing || !shown ? (
          <form
            className="name-form"
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
          >
            <input className="input" placeholder="Название темы, например «Умные домофоны»" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} aria-label="Название темы" />
            <button className="btn btn-primary" type="submit" disabled={!name.trim() || busy}>
              {busy ? 'Сохраняем…' : 'Назвать тему'}
            </button>
            {shown && (
              <button className="btn btn-ghost" type="button" onClick={() => setEditing(false)}>
                отмена
              </button>
            )}
          </form>
        ) : (
          <div className="named">
            <span className="msg-ok">Название сохранено — группа будет показываться под этим именем.</span>
            <button className="btn btn-ghost btn-small" onClick={() => setEditing(true)}>
              переименовать
            </button>
          </div>
        )}
        {err && <div className="msg-err">{err}</div>}
      </footer>
    </article>
  );
}

// Сверху — названные оператором и крупные растущие группы; мелкие свёрнуты, чтобы не терялось главное.
const BIG_SIZE = 30;
const BIG_GROWTH = 10;
const TOP_SHOWN = 6;

function Clusters({ list }: { list: NewTopic[] }) {
  const [all, setAll] = useState(false);
  const { main, rest } = useMemo(() => {
    const num = (v: unknown) => (isNum(v) ? v : 0);
    const sorted = [...list].sort((a, b) => num(b.growth30) - num(a.growth30) || num(b.size) - num(a.size));
    const named = sorted.filter((c) => c.name);
    const big = sorted.filter((c) => !c.name && num(c.size) >= BIG_SIZE && num(c.growth30) >= BIG_GROWTH).slice(0, TOP_SHOWN);
    const top = [...named, ...big];
    // если «крупных» нет вовсе, не прячем всё под кнопку — показываем самые заметные
    const main = top.length ? top : sorted.slice(0, TOP_SHOWN);
    const shown = new Set(main.map((c) => c.cluster_id));
    return { main, rest: sorted.filter((c) => !shown.has(c.cluster_id)) };
  }, [list]);
  return (
    <>
      {rest.length > 0 && (
        <div className="clusters-cap hint">
          Показаны названные и самые крупные растущие группы: от {BIG_SIZE} обращений и рост от {BIG_GROWTH} за 30 дней. Всего групп на эту дату: <b className="num">{fmtNum(list.length)}</b>.
        </div>
      )}
      <div className="clusters">
        {main.map((c) => (
          <Cluster key={String(c.cluster_id)} c={c} />
        ))}
      </div>
      {rest.length > 0 && (
        <>
          <div className="more clusters-more">
            <button className="btn" onClick={() => setAll(!all)} aria-expanded={all}>
              {all ? 'Свернуть небольшие группы' : `Ещё ${fmtNum(rest.length)} ${plural(rest.length, 'группа', 'группы', 'групп')} поменьше`}
            </button>
          </div>
          {all && (
            <div className="clusters">
              {rest.map((c) => (
                <Cluster key={String(c.cluster_id)} c={c} />
              ))}
            </div>
          )}
        </>
      )}
    </>
  );
}

export function NewTopics() {
  const { date } = useApp();
  const q = useApi<NewTopic[]>(() => api.newTopics(date), [date]);
  return (
    <div className="page page-topics">
      <div className="toolbar">
        <h1>Новые темы</h1>
        <span className="hint toolbar-lead">Обращения, в которых классификатор не уверен, группируются по сходству. Устойчивая растущая группа — кандидат в новую тему словаря.</span>
      </div>
      <Async q={q} rows={8} isEmpty={(d) => arr(d).length === 0} emptyTitle="Новых тем не найдено" emptyText="На эту дату нет устойчивых групп обращений вне словаря. Сдвиньте дату вперёд — группы появляются по мере накопления обращений.">
        {(list) => <Clusters list={arr(list)} />}
      </Async>
    </div>
  );
}
