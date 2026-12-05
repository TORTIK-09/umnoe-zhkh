import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Brand } from '../../Brand';
import '@fontsource/golos-text/cyrillic-400.css';
import '@fontsource/golos-text/cyrillic-600.css';
import './orgs.css';

type Values = Record<string, number | null>;
type Company = {id: string; name: string; values: Values; places: Record<string, number>; rank: number | null; rankChange?: number | null; score: number | null};
type Snapshot = {referenceDate?: string | null; received?:number; sinceStart?:number; assigned?:number; date: string; weights: Record<string, number>; priors: Record<string, number>; companies: Company[]};
type QuarterResult = {companies:number; houses:number; protocols:number; protocols_per_house:number};
type Holdout = {comparable:boolean; companies:number; last_protocol?:string; few_complaints?:QuarterResult; many_complaints?:QuarterResult};
type Quality = {mentionsLinked?:number; mentionsTotal?:number; sampleHouses?:number; sampleAgree?:number; holdout?:Holdout|null; date: string; houses: number; linked: number; reliable: number; disputed: number;
  audit: {correct:number; incorrect:number; unclear:number; total:number; review_note?:string} | null};
type CaseRow = [kind:string, group:string, first:number, next:number, firstDay:string, nextDay:string, visibleFrom:string];
type AppealRow = [group:string, id:number, date:string, sourceRow:number|null];
type CardDetails = {
  addresses: Record<string, string>;
  periods: Record<string, [house:number, from:string, to:string|null][]>;
  groups: Record<string, string>;
  topics: Record<string, Record<string, Record<string, number>>>;
  reviews?: Record<string,string> | null;
  results?: Record<string, Record<string, [string,string]>> | null;
  appeals?: Record<string, AppealRow[]> | null;
  risk: Record<string, Record<string, string>>;
  riskDates?: string[] | null;
  protocols: Record<string, [id:number, date:string, article:string, decision:string, fine:number|null, paid:number|null, visibleFrom?:string][]>;
  cases: Record<string, CaseRow[]> | null;
};
type Report = {details?:CardDetails|null; quality?:Quality|null; version: number; priorHouses: number; window: number; metrics?: string[]; snapshots: Snapshot[]};
type SortKey = 'rank' | 'name' | 'houses' | 'voices_per_house' | 'orders_per_house' | 'protocols_per_house' | 'complaints_total' | 'unfulfilled_share' | 'rankChange' | 'score';

const oversightMetric = (report: Report) => Array.isArray(report.metrics) && report.metrics.includes('orders_per_house')
  ? 'orders_per_house' : 'protocols_per_house';
const ratingGroups = (report: Report) => [
  {name: 'Жалобы', metrics: ['voices_per_house', 'repeat_share', 'urgent_share']},
  {name: 'Исполнение', metrics: ['unfulfilled_share', 'broken_share', 'risk_share']},
  {name: 'Надзор', metrics: [oversightMetric(report), 'repeat_orders']},
];
const labels: Record<string, string> = {
  voices_per_house: 'Голосов на дом', repeat_share: 'Доля повторных тем по домам',
  urgent_share: 'Доля срочных голосов', broken_share: 'Доля ответов с невыполненным обещанием или возвратом',
  unfulfilled_share: 'Невыполненные среди выполненных и невыполненных',
  risk_share: 'Доля домов в зоне риска', protocols_per_house: 'Протоколов на дом',
  orders_per_house: 'Предписаний на дом', repeat_orders: 'Протоколы о неисполнении предписаний',
};
const number = new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 2});
const fmt = (n: number | null | undefined) => n == null ? '—' : number.format(n);
const pct = (n: number) => fmt(n * 100) + ' %';
const val = (key: string, n: number | null) => n != null && key.endsWith('_share') ? pct(n) : fmt(n);
const dayName = (date: string) => new Date(date + 'T12:00:00').toLocaleDateString('ru-RU', {day:'numeric', month:'long', year:'numeric'});
const groupWeight = (s: Snapshot, keys: string[]) => keys.reduce((sum, k) => sum + (s.weights[k] ?? 0), 0);

function DateSelect({report, day, change}: {report: Report; day: string; change: (d: string) => void}) {
  return <label className="date-select">Дата расчёта
    <select aria-label="Дата расчёта" value={day} onChange={e => change(e.target.value)}>
      {[...report.snapshots].reverse().map(s => <option key={s.date} value={s.date}>{dayName(s.date)}</option>)}
    </select>
  </label>;
}

function Method({s, report}: {s: Snapshot; report: Report}) {
  const hasRank = s.companies.some(c => c.rank !== null);
  const groups = ratingGroups(report);
  return <details className="method">
    <summary>Как считается место</summary>
    <p>Компании сравниваются по данным за {report.window} дней. Первое место получает УК с наименьшим итоговым баллом.</p>
    {hasRank && <>
      <div className="weight-bar" aria-hidden="true">{groups.map((g,i) => <i key={g.name} className={'g'+i} style={{width:String(100 * groupWeight(s,g.metrics))+'%'}} />)}</div>
      <dl className="weights">{groups.map((g,i) => {
        const w = groupWeight(s,g.metrics);
        return <div key={g.name}><dt><i className={'dot g'+i}/>{g.name}</dt><dd>{w ? pct(w) : 'Нет данных'}</dd></div>;
      })}</dl>
    </>}
    {oversightMetric(report) === 'orders_per_house' && <p>Предписания считаются по отметкам инспектора «Не решено» за выбранный период. Каждая отметка относится к УК, которая управляла домом в этот день. Количество делится на число домов компании на дату расчёта.</p>}
    <p>Число квартир неизвестно. В больших домах голосов на дом может быть больше из-за числа жителей.</p>
    <div className="method-note">Для места нужны хотя бы пять домов с надёжной привязкой к УК.</div>
  </details>;
}

function QualityPanel({quality}: {quality: Quality}) {
  const {audit,holdout} = quality;
  const few=holdout?.few_complaints, many=holdout?.many_complaints;
  return <details className="method quality"><summary>Качество справочника</summary>
    <p>Проверка всего набора на {dayName(quality.date)}</p>
    <div className="quality-stats">
      <div><span>Точность по выборке</span><strong>{audit?.total ? pct(audit.correct / audit.total) : 'Нет проверки'}</strong></div>
      {audit && <div className="caption">Из {fmt(audit.total)} случайных присвоенных упоминаний УК подтверждено {fmt(audit.correct)}. Ошибок — {fmt(audit.incorrect)}, неясных — {fmt(audit.unclear)}.</div>}
      {audit?.review_note && <div className="caption">{audit.review_note}</div>}
      {quality.mentionsTotal != null && quality.mentionsLinked != null && <><div><span>Упоминания с найденной организацией</span><strong>{quality.mentionsTotal ? pct(quality.mentionsLinked/quality.mentionsTotal) : '—'}</strong></div>
        <div className="caption">{fmt(quality.mentionsLinked)} из {fmt(quality.mentionsTotal)} обнаруженных упоминаний в ответах и записях журнала. Учитываются организации всех типов.</div></>}
      <div><span>Дома с привязкой</span><strong>{quality.houses ? pct(quality.linked / quality.houses) : '—'}</strong></div>
      <div className="caption">{fmt(quality.linked)} из {fmt(quality.houses)} домов. Без привязки — {quality.houses ? pct((quality.houses-quality.linked)/quality.houses) : '—'}. Порог рейтинга по надёжности привязки прошли {fmt(quality.reliable)}.</div>
      <div><span>Дома со спорной УК</span><strong>{fmt(quality.disputed)}</strong></div>
      {quality.sampleHouses != null && quality.sampleAgree != null && <div className="caption">В выборке домов с двумя источниками ответ и протокол однозначно указали одну УК у {fmt(quality.sampleAgree)} из {fmt(quality.sampleHouses)}{quality.sampleHouses>0 && <> ({pct(quality.sampleAgree/quality.sampleHouses)})</>}.</div>}
    </div>
    {holdout && <details className="footnote"><summary>Жалобы и последующие протоколы</summary>
      {few && many ? <p>Среди компаний с наименьшим числом голосов на дом в первом полугодии 2026 года во втором полугодии пришлось {fmt(few.protocols_per_house)} протокола на дом ({fmt(few.protocols)} на {fmt(few.houses)} домов, {fmt(few.companies)} УК). В четверти с наибольшим числом голосов — {fmt(many.protocols_per_house)} ({fmt(many.protocols)} на {fmt(many.houses)} домов, {fmt(many.companies)} УК). {holdout.last_protocol && <>Последний протокол датирован {dayName(holdout.last_protocol)}.</>}</p> :
      <p>Для сравнения четвертей данных недостаточно. Порог по размеру портфеля прошли {fmt(holdout.companies)} УК.</p>}
    </details>}</details>;
}

function UnknownReplies({values}: {values: Values}) {
  if (!values.complaints_unknown || values.complaints_no_answer == null) return null;
  return <details className="footnote"><summary>Почему у {fmt(values.complaints_unknown)} жалоб исход неизвестен</summary>
    <dl className="facts">{[
      ['Пустое поле ответа', 'no_answer'], ['Сообщён срок или следующий шаг', 'planned'],
      ['Обращение переслали', 'routed'], ['Ответ упомянут во вложении', 'attachment'],
      ['Прочие ответы без установленного исхода', 'other'],
    ].map(([label,key])=><div key={key}><dt>{label}</dt><dd>{fmt(values['complaints_'+key])}</dd></div>)}</dl>
    <p>Если в ответе упомянуты и пересылка, и запланированные работы, жалоба показана один раз в строке со следующим шагом.</p>
  </details>;
}

const outcomes: Record<string,string> = {done:'Выполнено', unfulfilled:'Невыполнено', refused:'Отказ', unknown:'Исход неизвестен'};
const evidence: Record<string,string> = {review:'Проверено по тексту', rules:'Распознано автоматически', repeat:'Повторное обращение'};

function TopicAppeals({name, count, rows, results, reviews}: {reviews?: Record<string,string>|null; name: string; count: number; rows: AppealRow[]; results?: Record<string,[string,string]>}) {
  const [open, setOpen] = useState(false);
  const hasSource = rows.some(row => row[3] != null);
  return <details className="topic-appeals" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>{name} ({fmt(count)})</summary>
    {open && <div className="card-list"><table className="details"><thead><tr>
      <th>№ обращения</th><th>Дата обращения</th>{results && <th>Исход на дату</th>}{hasSource && <th>Строка исходного файла</th>}
    </tr></thead><tbody>{[...rows].sort((a,b) => b[2].localeCompare(a[2]) || a[1]-b[1]).map(([,id,date,source]) =>
      <tr key={id}><th scope="row">{id}</th><td>{dayName(date)}</td>{results && <td>{outcomes[results[id]?.[0] ?? 'unknown']}
        {results[id] && <small className="outcome-basis">{results[id][1] === 'review' && reviews?.[id] ? reviews[id] : evidence[results[id][1]]}</small>}</td>}{hasSource && <td>{source ?? '—'}</td>}</tr>)}
    </tbody></table></div>}
  </details>;
}

function Portfolio({company, day, report}: {company: Company; day: string; report: Report}) {
  const data = report.details;
  if (!data) return <p className="footnote">В этой выгрузке нет подробных списков домов, тем и протоколов.</p>;
  const start = new Date(day + 'T00:00:00Z');
  start.setUTCDate(start.getUTCDate() - report.window + 1);
  const firstDay = start.toISOString().slice(0,10);
  const latest = day === report.snapshots[report.snapshots.length-1].date;
  const address = (id: number) => data.addresses[id] || ('Дом № ' + id);
  const houses = (data.periods[company.id] ?? []).filter(([,from,to]) => from <= day && (!to || day < to))
    .map(([id]) => id).sort((a,b) => address(a).localeCompare(address(b), 'ru', {numeric:true}));
  const topics = Object.entries(data.topics[day]?.[company.id] ?? {}).sort((a,b) => b[1]-a[1]);
  const appealsByTopic: Record<string, AppealRow[]> = {};
  for (const house of houses) for (const row of data.appeals?.[house] ?? []) {
    if (firstDay <= row[2] && row[2] <= day) (appealsByTopic[row[0]] ??= []).push(row);
  }
  const protocols = (data.protocols[company.id] ?? []).filter(([,date,,,,,visibleFrom]) => date >= firstDay && date <= day && (visibleFrom ?? date) <= day);
  const cases = houses.flatMap(house => (data.cases?.[house] ?? [])
    .filter(([, , , , first, , visible]) => first >= firstDay && visible <= day)
    .map(row => ({house, row}))).sort((a,b) => b.row[5].localeCompare(a.row[5]));
  return <section className="portfolio" aria-label="Подробности по домам и обращениям">
    <details><summary>Дома компании ({fmt(houses.length)})</summary>
      {houses.length ? <div className="card-list"><table className="details"><thead><tr><th>Адрес</th><th>Риск на дату</th></tr></thead>
        <tbody>{houses.map(h => <tr key={h}><th scope="row">{address(h)}</th><td>{data.risk[day]?.[h] ??
          (data.riskDates?.includes(day) ? 'Без сигнала' : 'Нет данных на дату')}</td></tr>)}</tbody></table></div>
        : <p>На эту дату нет домов с надёжной привязкой.</p>}
    </details>
    <details><summary>Жалобы по группам тем</summary>
      {topics.length && data.appeals ? topics.map(([code,count]) =>
        <TopicAppeals key={code} name={data.groups[code] ?? code} count={count} rows={appealsByTopic[code] ?? []} reviews={data.reviews} results={data.results ? (data.results[day] ?? {}) : undefined}/>)
        : topics.length ? <dl className="facts">{topics.map(([code,count]) =>
        <div key={code}><dt>{data.groups[code] ?? code}</dt><dd>{fmt(count)}</dd></div>)}</dl> : <p>За период жалоб по темам МКД не зарегистрировано.</p>}
    </details>
    <details><summary>Протоколы надзора ({fmt(protocols.length)})</summary>
      {protocols.length ? <>
        {!latest && <p className="footnote">Даты решений и платежей неизвестны. Их можно посмотреть на последнюю дату набора.</p>}
        <div className="card-list"><table className="details"><thead><tr><th>Дата протокола</th><th>Статья</th><th>Решение</th><th>Штраф, ₽</th><th>Оплата, ₽</th></tr></thead>
          <tbody>{protocols.map(([id,date,article,decision,fine,paid]) => <tr key={id}><th scope="row">{dayName(date)}</th>
            <td>{article}</td><td>{latest ? decision : 'Нет данных на дату'}</td>
            <td>{latest ? fmt(fine) : '—'}</td><td>{latest && fine != null && paid == null ? 'Нет записи' : latest ? fmt(paid) : '—'}
              {latest && paid != null && fine != null && (paid>fine || paid<0) && <small>Суммы в журнале расходятся. Доля оплаты требует сверки.</small>}</td></tr>)}</tbody>
        </table></div></> : <p>За период протоколов не зарегистрировано.</p>}
    </details>
    <details><summary>Невыполненные обещания и возвраты{data.cases !== null && ' (' + fmt(cases.length) + ')'}</summary>
      {data.cases === null ? <p>В выгрузке нет данных контроля ответов.</p> : cases.length ?
        <div className="card-list"><table className="details"><thead><tr><th>Дом и тема</th><th>Случай</th><th>Первое обращение</th><th>Повторное</th></tr></thead>
          <tbody>{cases.map(({house,row:[kind,group,first,next,firstDate,nextDate]}) => <tr key={[house,kind,first,next].join('-')}>
            <th scope="row">{address(house)}<small>{data.groups[group] ?? group}</small></th>
            <td>{kind === 'returned' ? 'Повтор после устранения' : 'Невыполненное обещание'}</td>
            <td>№ {first}<small>{dayName(firstDate)}</small></td><td>№ {next}<small>{dayName(nextDate)}</small></td></tr>)}</tbody>
        </table></div> : <p>По обращениям за период таких случаев на выбранную дату не установлено.</p>}
    </details>
  </section>;
}

function Card({selected, s, report, changeDay, close}: {selected: Company; s: Snapshot; report: Report; changeDay: (d: string) => void; close: () => void}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { const dialog = ref.current!; dialog.showModal(); return () => { if (dialog.open) dialog.close(); }; }, []);
  const c = s.companies.find(item => item.id === selected.id);
  const n = s.companies.filter(item => item.rank !== null).length;
  return <dialog ref={ref} aria-labelledby="company-title" onCancel={close} onClick={e => { if (e.target === e.currentTarget) close(); }}>
    <article className="card-content">
      <header className="card-head"><span>Карточка компании</span><button autoFocus onClick={close} aria-label="Закрыть карточку">Закрыть <b aria-hidden="true">×</b></button></header>
      <h2 id="company-title">{selected.name}</h2><DateSelect report={report} day={s.date} change={changeDay}/>
      {!c ? <p className="message">На эту дату сведений о компании ещё нет.</p> : <>
        <div className="card-stats">
          <div><small>Место в области</small><strong>{c.rank === null ? 'Без места' : <>{fmt(c.rank)} <em>из {n}</em></>}</strong></div>
          <div><small>Итоговый балл</small><strong>{fmt(c.score)}</strong></div>
          <div><small>Домов у компании</small><strong>{fmt(c.values.houses)}</strong></div>
        </div>
        {c.rank != null && <p className="footnote">{s.referenceDate && c.rankChange != null
          ? 'Изменение места относительно ' + dayName(s.referenceDate) + ' — ' +
            (c.rankChange === 0 ? 'без изменений.' : (c.rankChange > 0 ? 'выше на ' : 'ниже на ') + fmt(Math.abs(c.rankChange)) + '.')
          : 'Для сравнения мест за три месяца недостаточно данных.'}</p>}
        {c.values.complaints_total != null && <section><h3>Жалобы по домам УК за {report.window} дней</h3>
          <dl className="facts">{[
            ['Всего жалоб','complaints_total'], ['Выполнено','complaints_done'], ['Невыполнено','complaints_unfulfilled'],
            ['Отказы','complaints_refused'], ['Исход неизвестен','complaints_unknown'],
          ].map(([label,key])=><div key={key}><dt>{label}</dt><dd>{fmt(c.values[key])}</dd></div>)}</dl>
          <UnknownReplies values={c.values}/>
          <p className="footnote">Каждое обращение учитывается один раз. Выполнение означает, что в ответе сообщено о результате работ или дан конкретный ответ на поставленный вопрос. Для рейтинга невыполненные делятся на сумму выполненных и невыполненных. Отказы заявителя или компании учитываются отдельно. Обещание, отсутствие ответа или доступной даты результата сами по себе не подтверждают невыполнение.</p>
        </section>}
        {c.rank === null ? <p className="message">На дату расчёта у компании меньше пяти домов с надёжной привязкой. Место и балл для неё не рассчитываются.</p> : <>
          <h3>Из чего сложился балл</h3>
          <p>Вклад каждого показателя равен его месту после сглаживания, умноженному на вес. Сумма вкладов даёт итоговый балл.</p>
          <div className="overflow"><table className="details"><thead><tr><th>Показатель</th><th>Значение УК</th><th>Место¹</th><th>Вес</th><th>Вклад</th></tr></thead>
          {ratingGroups(report).map(g => <tbody key={g.name}><tr className="group-row"><th colSpan={5}>{g.name} <span>{groupWeight(s,g.metrics) ? pct(groupWeight(s,g.metrics)) : 'нет данных для сравнения'}</span></th></tr>
            {g.metrics.map(k => <tr key={k}><th scope="row">{labels[k]}</th><td>{c.values[k] == null && s.weights[k] ? <><small>Среднее по области</small>{val(k,s.priors[k])}</> : val(k,c.values[k])}</td><td>{fmt(c.places[k])}</td>
              <td>{s.weights[k] ? pct(s.weights[k]) : '—'}</td><td>{s.weights[k] ? fmt(c.places[k] * s.weights[k]) : '—'}</td></tr>)}</tbody>)}
          <tfoot><tr><th colSpan={4}>Итоговый балл</th><td>{fmt(c.score)}</td></tr></tfoot></table></div>
          <p className="footnote">¹ Для сравнения к показателю УК добавляется областное среднее с весом {report.priorHouses} домов. Равные значения получают среднее место. В таблице числа округлены.</p>
        </>}
        {oversightMetric(report) === 'orders_per_house' && <section><h3>Предписания инспектора</h3>
          {c.values.orders_issued == null ? <p>В этом отчёте нет журнала отметок инспектора.</p> : <dl className="facts">
            <div><dt>Отметок «Не решено»</dt><dd>{fmt(c.values.orders_issued)}</dd></div>
            <div><dt>Домов на дату расчёта</dt><dd>{fmt(c.values.houses)}</dd></div>
            <div><dt>Предписаний на дом</dt><dd>{fmt(c.values.orders_per_house)}</dd></div>
          </dl>}
        </section>}
        <h3>Протоколы и штрафы</h3>
        <dl className="facts">{[
          ['Протоколов за период',fmt(c.values.protocols)],['По ст. 14.1.3, ч. 2 / ч. 3',fmt(c.values.protocols_14_1_3_part2)+' / '+fmt(c.values.protocols_14_1_3_part3)],
          [labels.repeat_orders,fmt(c.values.repeat_orders)],['Сумма штрафов',c.values.fines == null ? 'Нет данных на дату' : fmt(c.values.fines)+' ₽'],
          ['Доля оплаченной суммы',val('paid_share',c.values.paid_share)],
          ['Доля прекращённых и возвращённых протоколов',val('dismissed_share',c.values.dismissed_share)],
        ].map(([label,value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
        <Portfolio company={c} day={s.date} report={report}/>
      </>}
    </article>
  </dialog>;
}

function TablePage({report}: {report: Report}) {
  const [day,changeDay] = useState(report.snapshots[report.snapshots.length-1]?.date ?? '');
  const [tab,setTab] = useState<'rank'|'small'>('rank');
  const [query,setQuery] = useState('');
  const [sort,setSort] = useState<{key:SortKey; asc:boolean}>({key:'rank',asc:true});
  const [selected,select] = useState<Company | null>(null);
  const oversight = oversightMetric(report);
  const headers: [SortKey,string][] = [['rank','Место'],['name','Компания'],['houses','Домов'],['complaints_total','Всего жалоб'],['voices_per_house','Голосов на дом'],['unfulfilled_share','Доля невыполненных'],[oversight,labels[oversight]],['score','Балл'],['rankChange','Изменение места за 3 мес.']];
  const s = report.snapshots.find(item => item.date === day);
  if (!s) return <main><h1>Рейтинг управляющих компаний</h1><p>В отчёте ещё нет дат расчёта.</p></main>;
  const ranked = s.companies.filter(c => c.rank != null);
  const visible = s.companies.filter(c => (tab === 'rank' ? c.rank !== null : c.rank === null)
    && c.name.toLocaleLowerCase('ru').includes(query.trim().toLocaleLowerCase('ru')));
  visible.sort((a,b) => {
    const k=sort.key;
    if (k === 'name') return (sort.asc ? 1 : -1) * a.name.localeCompare(b.name,'ru');
    const x = k==='rank'||k==='score'||k==='rankChange' ? a[k] : a.values[k], y = k==='rank'||k==='score'||k==='rankChange' ? b[k] : b.values[k];
    if (x==null && y!=null) return 1;
    if (x!=null && y==null) return -1;
    return (sort.asc ? 1 : -1)*((x??0)-(y??0)) || a.name.localeCompare(b.name,'ru');
  });
  const totals: Values = {};
  for (const c of s.companies) for (const [k,v] of Object.entries(c.values)) {
    if (k.startsWith('complaints_') && v != null) totals[k]=(totals[k]??0)+v;
  }
  const count = (metric: string) => fmt(totals[metric]??0);
  return <main>
    <header className="page-head"><div><h1>Рейтинг управляющих компаний</h1><p>Калининградская область · данные за {report.window} дней</p></div><DateSelect report={report} day={day} change={changeDay}/></header>
    <div className="summary">
      <div><strong>{fmt(ranked.length)}</strong><span>УК в рейтинге</span></div>
      <div><strong>{fmt(ranked.reduce((n,c)=>n+(c.values.houses??0),0))}</strong><span>Домов у этих УК</span></div>
      <div><strong>{fmt(s.companies.length-ranked.length)}</strong><span>Компаний без места</span></div>
    </div>
    <section className="listing" aria-label="Список компаний">
      <div className="tools"><div className="segments" aria-label="Категория компаний">
        <button aria-pressed={tab==='rank'} onClick={()=>setTab('rank')}>В рейтинге</button>
        <button aria-pressed={tab==='small'} onClick={()=>setTab('small')}>Мало данных</button></div>
        <input aria-label="Поиск по названию" type="search" placeholder="Поиск по названию" value={query} onChange={e=>setQuery(e.target.value)}/></div>
      {visible.length ? <div className="overflow" tabIndex={0} role="region" aria-label="Таблица рейтинга"><table className="roster"><thead><tr>{headers.map(([k,label])=><th key={k} aria-sort={sort.key===k ? (sort.asc?'ascending':'descending') : undefined}>
        <button onClick={()=>setSort({key:k,asc:k===sort.key ? !sort.asc : true})}>{label} <span aria-hidden="true">{sort.key===k?(sort.asc?'↑':'↓'):'↕'}</span></button></th>)}</tr></thead>
        <tbody>{visible.map(c=><tr key={c.id}><td>{fmt(c.rank)}</td><th scope="row"><button onClick={()=>select(c)}>{c.name}</button></th>
          <td>{fmt(c.values.houses)}</td><td>{fmt(c.values.complaints_total)}</td><td>{fmt(c.values.voices_per_house)}</td><td>{val('unfulfilled_share', c.values.unfulfilled_share)}</td><td>{fmt(c.values[oversight])}</td><td>{fmt(c.score)}</td><td>{c.rankChange==null ? '—' : (c.rankChange>0 ? '+' : '')+fmt(c.rankChange)}</td></tr>)}</tbody></table></div>
        : <div className="empty" role="status">{query.trim() ? 'Компаний с таким названием не найдено.' : tab==='rank' ? 'На эту дату ни одна компания ещё не набрала пять домов.' : 'На эту дату компаний без места нет.'}</div>}
    </section>
    <div className="rating-notes">
      <Method s={s} report={report}/>
      {report.quality && <QualityPanel quality={report.quality}/>}
      {s.received != null && (
        <details className="method rating-intake">
          <summary>Обращения, учтённые в расчёте</summary>
          <p className="intake"><strong>{fmt(s.received)}</strong> обращений по области за {report.window} дней ·
            {' '}{fmt(s.assigned)} жалоб по темам МКД отнесены к УК · {fmt(s.sinceStart)} обращений с начала наблюдений.
            <br/>По отнесённым к УК жалобам: выполнено {count('complaints_done')}, невыполнено {count('complaints_unfulfilled')},
            {' '}отказы {count('complaints_refused')}, исход неизвестен {count('complaints_unknown')}.
            {(totals.complaints_reviewed ?? 0) > 0 && <> По текстам проверено {count('complaints_reviewed')} из {fmt(s.assigned)} жалоб.</>}
          </p>
          <UnknownReplies values={totals}/>
        </details>
      )}
      {s.received == null && <UnknownReplies values={totals}/>}
    </div>
    {selected && <Card selected={selected} s={s} report={report} changeDay={changeDay} close={()=>select(null)}/>}
  </main>;
}

function readReport(raw: string): Report {
  const r = JSON.parse(raw);
  if (r?.version !== 1 || !Array.isArray(r.snapshots) || !r.snapshots.every((s: Snapshot) =>
      typeof s?.date === 'string' && Array.isArray(s.companies) && s.weights && s.priors &&
      s.companies.every(c => typeof c.name==='string' && c.values && c.places))) throw Error('формат');
  return r;
}
function App() {
  const [report,setReport] = useState<Report|null>(() => {
    const raw = document.getElementById('uk-report')?.textContent;
    return raw && raw!=='null' ? readReport(raw) : null;
  });
  const [error,setError] = useState('');
  const standalone = window.self === window.top;
  return <div className={standalone ? 'rating-document' : 'rating-document rating-embedded'}>{standalone && <header className="rating-brand"><div><Brand /><span className="brand-section">Управляющие компании</span></div></header>}
    {report ? <TablePage report={report}/> : <main><h1>Рейтинг управляющих компаний</h1><section className="load"><h2>Открыть расчёт</h2><p>Выберите HTML-отчёт, собранный из базы рейтинга. Файл откроется на этом устройстве.</p>
      <input type="file" accept=".html" aria-label="Файл расчёта" onChange={async e=>{
        const file=e.target.files?.[0]; if(!file) return;
        try {
          const content=await file.text();
          const json=content.match(/<script id="uk-report" type="application\/json">([\s\S]*?)<\/script>/)?.[1];
          setReport(readReport(json??'null')); setError('');
        } catch {setError('В файле нет расчёта поддерживаемой версии. Выберите HTML-отчёт рейтинга.');}
      }}/>
      {error && <p role="alert">{error}</p>}</section></main>}</div>;
}
if (window.parent !== window) {
  window.addEventListener('message', (event) => {
    if (event.source !== window.parent) return;
    const theme = event.data?.domovoyTheme;
    if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
  });
}
createRoot(document.getElementById('root')!).render(<App/>);
