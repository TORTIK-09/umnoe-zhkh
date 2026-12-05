// Обработчик запросов режима VITE_MOCK=1: те же пути и формы ответов, что в API-контракте.
import { ApiError } from '../api';
import type {
  Appeal,
  AppealsPage,
  Contribution,
  HouseCard,
  HouseTaskItem,
  HouseTasks,
  Inspection,
  TaskOutcome,
  MapDay,
  MapStatic,
  Meta,
  NetIncident,
  NewTopic,
  Pair,
  Plan,
  ProofReport,
  RankItem,
  Ranking,
  Refit,
  UkRow,
  Weights,
} from '../api';
import * as W from './world';
import { searchTerms } from '../lib';

type Params = Record<string, string | number | boolean | null | undefined>;

const str = (v: unknown): string => (v === undefined || v === null ? '' : String(v));
const num = (v: unknown, def: number): number => {
  const n = Number(v);
  return v === undefined || v === null || v === '' || !Number.isFinite(n) ? def : n;
};
function day(params: Params): number {
  const i = W.idxOf(params.date);
  if (i === null) throw new ApiError('Запрос отклонён: дата вне диапазона данных', 422);
  return i;
}
const ru = (v: number, d = 1) => v.toFixed(d).replace('.', ',');

// --- состояние, изменяемое POST-запросами ---------------------------------
const inspections = new Map<number, Inspection[]>();
const corrections = new Map<number, string>();
const clusterNames = new Map<number, string>();
let refits = 0;

function virtualInspections(h: W.MHouse, t: number): Inspection[] {
  const f = W.firstFlagged();
  const hi = h.id - 1;
  const d0 = f.dom[hi];
  if (d0 < 0 || d0 + 9 > t || h.id === W.heroId || W.h01(h.id, 501) < 0.45) return [];
  const good = h.defect !== null;
  return [
    {
      date: W.dateOf(d0 + 9),
      result: good ? (h.defect?.level === 'entrance' ? 'partial' : 'confirmed') : 'rejected',
      note: good ? 'Дефект подтверждён при осмотре' : 'Системной проблемы не выявлено',
      source: 'виртуальный инспектор',
    },
  ];
}
function inspectionsOf(h: W.MHouse, t: number): Inspection[] {
  const live = (inspections.get(h.id) ?? []).filter((i) => (W.idxOf(i.date) ?? 0) <= t);
  return [...virtualInspections(h, t), ...live];
}

function rankItem(h: W.MHouse, t: number, fixed: boolean): RankItem {
  const s = W.snap(t, fixed);
  const hi = h.id - 1;
  const top = W.topTopicOf(h, t);
  const spark: number[] = [];
  for (let k = 29; k >= 0; k--) spark.push(t - k >= 0 ? W.riskAt(h, t - k, fixed) : 0);
  const risk = Math.round(s.risk[hi] * 10) / 10;
  return {
    rank: s.rank[hi],
    house_id: h.id,
    address: h.address,
    district: h.district,
    uk_name: W.UKS[h.uk].name,
    risk,
    delta7: Math.round((risk - (t >= 7 ? W.riskAt(h, t - 7, fixed) : 0)) * 10) / 10,
    status: W.statusOf(risk),
    scope: W.scopeOf(h, t),
    top_topic: top,
    top_topic_name: top ? W.TOPIC_NAME[top] : null,
    reason: W.reasonsOf(h, t)[0],
    spark,
    baseline_rank: s.count[hi] > 0 ? s.brank[hi] : null,
    inspected: inspectionsOf(h, t).length > 0,
  };
}

function ranking(p: Params): Ranking {
  const t = day(p);
  const fixed = str(p.mode) === 'fixed';
  const s = W.snap(t, fixed);
  const ukId = str(p.uk_id);
  let list = s.order.map((hi) => W.houses[hi]);
  if (p.district) list = list.filter((h) => h.district === str(p.district));
  if (ukId) list = list.filter((h) => String(W.UKS[h.uk].uk_id) === ukId);
  if (p.topic) list = list.filter((h) => W.topTopicOf(h, t) === str(p.topic));
  if (p.status) list = list.filter((h) => W.statusOf(s.risk[h.id - 1]) === str(p.status));
  const terms = searchTerms(str(p.q));
  if (terms.length) list = list.filter((h) => {
    const address = searchTerms(h.address).join(' ');
    return terms.every((term) => address.includes(term));
  });
  const limit = Math.max(1, Math.min(500, num(p.limit, 50)));
  const offset = Math.max(0, num(p.offset, 0));
  return {
    date: W.dateOf(t),
    total: list.length,
    items: list.slice(offset, offset + limit).map((h) => rankItem(h, t, fixed)),
  };
}

function plan(p: Params): Plan {
  const t = day(p);
  const visits = Math.max(1, Math.min(200, Math.round(num(p.visits, 20))));
  const s = W.snap(t, false);
  const chosen = s.order
    .map((hi) => W.houses[hi])
    .filter((h) => s.risk[h.id - 1] >= 20 && W.scopeOf(h, t) !== 'network')
    .slice(0, visits)
    .map((h) => rankItem(h, t, false));
  const groups = new Map<string, RankItem[]>();
  for (const it of chosen) groups.set(it.district, [...(groups.get(it.district) ?? []), it]);
  return {
    date: W.dateOf(t),
    visits,
    groups: [...groups.entries()]
      .map(([district, items]) => ({ district, items }))
      .sort((a, b) => b.items.reduce((x, i) => x + i.risk, 0) - a.items.reduce((x, i) => x + i.risk, 0)),
  };
}

function netIncidents(t: number): NetIncident[] {
  return W.nets
    .filter((n) => t >= n.start && t <= n.start + n.len + W.NET_VISIBLE_DAYS)
    .map((n) => {
      const joined = n.houses.filter((id) => {
        const h = W.houseById.get(id);
        const inc = h ? W.incidentsOf(h).find((i) => i.net === n.net_id) : undefined;
        return inc ? inc.start <= t : false;
      });
      const appeals = joined.reduce((a, id) => {
        const h = W.houseById.get(id);
        const inc = h ? W.incidentsOf(h).find((i) => i.net === n.net_id) : undefined;
        return a + (inc ? Math.max(1, Math.round(inc.appeals * Math.min(1, (t - inc.start + 1) / (n.len + 1)))) : 0);
      }, 0);
      return {
        net_id: n.net_id,
        kind: n.kind,
        node_id: n.node,
        topic: n.topic,
        topic_name: W.TOPIC_NAME[n.topic],
        started: W.dateOf(n.start),
        last: W.dateOf(Math.min(t, n.start + n.len)),
        houses: joined,
        appeals,
      };
    })
    .filter((n) => n.houses.length >= 3)
    .sort((a, b) => (a.started < b.started ? 1 : -1));
}

function mapStatic(): MapStatic {
  return {
    width: W.MAP_W,
    height: W.MAP_H,
    districts: W.districtRects,
    streets: W.streets,
    houses: W.houses.map((h) => ({ house_id: h.id, x: h.x, y: h.y, w: h.w, h: h.h, address: h.address })),
  };
}
function mapDay(p: Params): MapDay {
  const t = day(p);
  const s = W.snap(t, false);
  return {
    date: W.dateOf(t),
    houses: W.houses.map((h) => ({
      house_id: h.id,
      risk: Math.round(s.risk[h.id - 1] * 10) / 10,
      status: W.statusOf(s.risk[h.id - 1]),
      scope: W.scopeOf(h, t),
    })),
    networks: netIncidents(t),
  };
}

function findHouse(idRaw: string): W.MHouse {
  const h = W.houseById.get(Number(idRaw));
  if (!h) throw new ApiError('Не найдено: дома с таким номером нет', 404);
  return h;
}

function pairOf(h: W.MHouse, topic: string, t: number, p: number): Pair {
  const s = W.pairStats(h, topic, t);
  const d = h.defect;
  const isDefect = d !== null && (d.topic === topic || d.chain === topic) && t >= d.onset;
  const prog = isDefect && d ? Math.min(1, (t - d.onset) / d.ramp) : 0;
  const sev: Record<string, number> = { gas: 1, facade: 0.85, electric: 0.8, roof: 0.7, sewer: 0.7, heating: 0.65, elevator: 0.6, cold_water: 0.5, hot_water: 0.45, pests: 0.4, entrance: 0.25, yard: 0.25 };
  const values: Record<string, [number, string]> = {
    excess: [
      Math.min(0.99, s.n90 / (s.n90 + s.expected * 2.2)),
      `${s.n90} инц. за 90 дней при норме ${ru(s.expected)}`,
    ],
    breadth: [
      Math.min(1, s.entrances / Math.max(1, h.entrances)) * (s.lastScope === 'apartment' ? 0.2 : 1),
      s.lastScope === 'apartment' ? 'обращения из одной квартиры' : `подъездов: ${s.entrances} из ${h.entrances}, квартир: ${Math.min(s.apartments, h.apartments)}`,
    ],
    recurrence: [Math.min(1, s.n365 / 8), `${s.n365} инц. за год`],
    reopen: [Math.min(1, s.reopens / 3), s.reopens ? `возвратов после закрытия: ${s.reopens}` : 'возвратов нет'],
    duration: [Math.min(1, s.openDays / 30), s.openDays ? `открыт ${s.openDays} дн.` : 'открытых инцидентов нет'],
    trend: [isDefect ? 0.25 + 0.6 * prog * (d && d.fixedAt !== null && t > d.fixedAt ? 0 : 1) : 0.05, isDefect ? 'частота растёт последние 4 недели' : 'роста нет'],
    severity: [sev[topic] ?? 0.3, `вес темы «${(W.TOPIC_NAME[topic] ?? topic).toLowerCase()}»`],
    escalation: [Math.min(1, s.reopens * 0.22), s.reopens ? 'есть угрозы жаловаться выше' : 'признаков эскалации нет'],
    precursor: [
      isDefect && d && d.chain && t > d.onset + 30 ? 0.7 : 0,
      isDefect && d && d.chain && t > d.onset + 30
        ? `ожидается «${W.TOPIC_NAME[d.chain === topic ? d.topic : d.chain].toLowerCase()}»: связь ×3,4`
        : 'цепочек не найдено',
    ],
  };
  const fixedDrop = d && d.fixedAt !== null && t > d.fixedAt + 10;
  const contributions: Contribution[] = W.FEATURES.map((f) => {
    const [v, text] = values[f.code] ?? [0, ''];
    let c = f.w * v;
    if (f.code === 'trend' && fixedDrop) c = -0.9;
    if (f.code === 'breadth' && s.lastScope === 'apartment') c = -0.45;
    if (f.code === 'duration' && s.openDays === 0 && s.n90 > 0) c = -0.2;
    return {
      feature: f.code,
      label: f.label,
      value: Math.round(v * 100) / 100,
      text: f.code === 'trend' && fixedDrop ? 'после ремонта частота падает' : text,
      contribution: Math.round(c * 100) / 100,
    };
  });
  return {
    topic,
    topic_name: W.TOPIC_NAME[topic] ?? topic,
    p: Math.round(p * 1000) / 1000,
    status: W.statusOf(p * 100),
    scope: isDefect && d ? d.level : s.lastScope,
    contributions,
  };
}

function houseCard(idRaw: string, p: Params): HouseCard {
  const h = findHouse(idRaw);
  const t = day(p);
  const s = W.snap(t, false);
  const hi = h.id - 1;
  const risk = Math.round(s.risk[hi] * 10) / 10;
  const incs = W.incidentsOf(h).filter((i) => i.start <= t);
  const top = W.topTopicOf(h, t);
  const topics = [...new Set(incs.filter((i) => i.start > t - 365).map((i) => i.topic))];
  const pairs: Pair[] = [];
  if (top && risk >= 5) {
    pairs.push(pairOf(h, top, t, risk / 100));
    topics
      .filter((x) => x !== top)
      .slice(0, 3)
      .forEach((x, k) => pairs.push(pairOf(h, x, t, Math.max(0.05, (risk / 100) * (0.42 - k * 0.12)))));
  }
  const f = W.firstFlagged();
  const fl = (v: number) => (v >= 0 && v <= t ? W.dateOf(v) : null);
  const history: HouseCard['history'] = [];
  for (let k = 0; k <= t; k++) history.push({ date: W.dateOf(k), risk: W.riskAt(h, k, false), baseline_count: W.countAt(h, k) });
  const d = h.defect;
  const uk = W.UKS[h.uk];
  return {
    house_id: h.id,
    address: h.address,
    district: h.district,
    passport: {
      year: h.year,
      series: h.series,
      floors: h.floors,
      entrances: h.entrances,
      apartments: h.apartments,
      roof: h.roof,
      elevator: h.elevator,
      gas: h.gas,
      heat_node: h.node,
      water_section: h.section,
    },
    uk: { uk_id: uk.uk_id, name: uk.name, ratio: ukRatio(uk, t), flag: ukRatio(uk, t) > 1.4, reopen_share: null, median_close_days: null },
    risk,
    status: W.statusOf(risk),
    scope: W.scopeOf(h, t),
    rank: s.rank[hi],
    inspected: inspectionsOf(h, t).length > 0,
    reasons: W.reasonsOf(h, t),
    checklist: top ? (W.CHECKLIST[top] ?? []) : [],
    pairs,
    incidents: incs.map((i) => ({
      incident_id: i.incident_id,
      topic: i.topic,
      topic_name: W.TOPIC_NAME[i.topic] ?? i.topic,
      started: W.dateOf(i.start),
      last: W.dateOf(Math.min(t, i.end)),
      appeals: i.end <= t ? i.appeals : Math.max(1, Math.round((i.appeals * (t - i.start + 1)) / (i.end - i.start + 1))),
      voices: i.voices,
      apartments: i.apartments,
      entrances: i.entrances,
      scope: i.scope,
      reopened: i.reopened,
      closed_at: i.closed !== null && i.closed <= t ? W.dateOf(i.closed) : null,
      net_id: null,
    })),
    history,
    precursors:
      d && d.chain && t >= d.onset + 14
        ? [
            {
              from_name: W.TOPIC_NAME[d.topic],
              to_name: W.TOPIC_NAME[d.chain],
              lift: 3.4,
              text: `В истории города после темы «${W.TOPIC_NAME[d.topic].toLowerCase()}» в течение 60 дней в 3,4 раза чаще обычного появляется «${W.TOPIC_NAME[d.chain].toLowerCase()}». В этом доме первая тема уже есть.`,
            },
          ]
        : [],
    first_flagged: { domovoy: fl(f.dom[hi]), baseline_top: fl(f.top[hi]), baseline_threshold: fl(f.thr[hi]) },
    inspections: inspectionsOf(h, t),
  };
}

function toAppeal(i: number): Appeal {
  const a = W.appealsAll()[i];
  const hh = Math.floor(a.minute / 60);
  const mm = a.minute % 60;
  const corrected = corrections.get(i + 1);
  const h = a.house_id !== null ? W.houseById.get(a.house_id) : undefined;
  return {
    appeal_id: i + 1,
    registered_at: `${W.dateOf(a.day)}T${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}:00`,
    channel: a.channel,
    text: a.text,
    raw_address: a.raw_address,
    house_id: a.house_id,
    address: h ? h.address : null,
    addr_confidence: a.addr_conf,
    topics: corrected
      ? [{ topic: corrected, name: W.TOPIC_NAME[corrected] ?? corrected, conf: 1 }]
      : a.topics.map((x) => ({ topic: x.topic, name: W.TOPIC_NAME[x.topic] ?? x.topic, conf: x.conf })),
    terms: a.terms,
    facts: a.facts,
    incident_id: a.incident_id,
    duplicate_of: a.dupIdx !== null ? a.dupIdx + 1 : null,
    relevant: corrected ? !['neighbors', 'billing', 'other'].includes(corrected) : a.relevant,
  };
}
function topicMatch(i: number, topic: string): boolean {
  if (!topic) return true;
  const c = corrections.get(i + 1);
  return c ? c === topic : W.appealsAll()[i].topics.some((x) => x.topic === topic);
}
function isUncertain(i: number): boolean {
  if (corrections.has(i + 1)) return false;
  const a = W.appealsAll()[i];
  return a.addr_conf < 0.75 || Math.max(0, ...a.topics.map((x) => x.conf)) < 0.45;
}

function houseAppeals(idRaw: string, p: Params): Appeal[] {
  const h = findHouse(idRaw);
  const t = day(p);
  const all = W.appealsAll();
  const topic = str(p.topic);
  const limit = Math.max(1, Math.min(500, num(p.limit, 100)));
  const out: Appeal[] = [];
  const idx = W.appealIdxOfHouse(h.id);
  for (let k = idx.length - 1; k >= 0 && out.length < limit; k--) {
    const i = idx[k];
    if (all[i].day > t || !topicMatch(i, topic)) continue;
    out.push(toAppeal(i));
  }
  return out;
}

function houseTasks(idRaw: string, p: Params): HouseTasks {
  const h = findHouse(idRaw);
  const t = day(p);
  const now = W.dateOf(t);
  // заявки дома: используем обращения, привязанные к дому, как заявки
  const all = W.appealsAll();
  const idx = W.appealIdxOfHouse(h.id);
  const items: HouseTaskItem[] = [];
  for (let k = idx.length - 1; k >= 0; k--) {
    const i = idx[k];
    if (all[i].day > t) continue;
    const a = all[i];
    const d = a.day;
    const age = t - d;
    const resolved = age >= 14 && W.h01(i, 9, 1) < 0.55;
    const notResolved = age >= 7 && !resolved && W.h01(i, 9, 2) < 0.3;
    const inWork = age >= 3 && !resolved && !notResolved && W.h01(i, 9, 3) < 0.25;
    let outcome: TaskOutcome = 'in_work';
    if (resolved) outcome = 'resolved';
    else if (notResolved) outcome = 'not_resolved';
    else if (age < 3 || (inWork === false && age < 14)) outcome = 'unknown';
    let days: number | null = null;
    if (outcome !== 'in_work' && outcome !== 'unknown') days = Math.floor(3 + W.h01(i, 9, 4) * 12);
    else if (outcome === 'unknown') days = age;
    items.push({
      task_id: i + 1,
      date: W.dateOf(d),
      theme: W.TOPIC_NAME[a.topics[0]?.topic ?? 'other'] ?? 'Прочее',
      severity: Math.max(1, Math.min(5, Math.round(1 + W.h01(i, 9, 5) * 4))),
      severity_name: '',
      repeat_appeal: W.h01(i, 9, 6) < 0.25,
      repeat_visit: W.h01(i, 9, 7) < 0.1,
      solved_by: resolved ? 'Инспектор Орлова' : null,
      days_spent: days,
      outcome,
      outcome_name: outcome === 'resolved' ? 'решено' : outcome === 'not_resolved' ? 'не решено' : outcome === 'unknown' ? 'неизвестно' : 'в работе',
      status: outcome === 'resolved' ? 'done' : outcome === 'not_resolved' ? 'rejected' : outcome === 'unknown' ? 'unknown' : 'in_work',
      result: resolved ? 'solved' : notResolved ? 'not_solved' : null,
      result_text: null,
      close_reason: null,
      visits: [],
      files: [],
    });
  }
  const counts = { resolved: 0, not_resolved: 0, unknown: 0, in_work: 0 };
  let totalDays = 0, nDays = 0;
  for (const it of items) {
    counts[it.outcome] += 1;
    if (it.days_spent != null) { totalDays += it.days_spent; nDays += 1; }
  }
  return {
    house: { house_id: h.id, address: h.address, district: h.district },
    today: now,
    total: items.length,
    counts,
    avg_days: nDays ? Math.round(totalDays / nDays * 10) / 10 : null,
    items,
  };
}function appeals(p: Params): AppealsPage {
  const t = day(p);
  const all = W.appealsAll();
  const appealId = num(p.appeal_id, 0);
  const channel = str(p.channel);
  const topic = str(p.topic);
  const unc = str(p.uncertain) === 'true' || str(p.uncertain) === '1';
  const limit = Math.max(1, Math.min(200, num(p.limit, 50)));
  const offset = Math.max(0, num(p.offset, 0));
  const hit: number[] = [];
  for (let i = all.length - 1; i >= 0; i--) {
    if (appealId && i + 1 !== appealId) continue;
    const a = all[i];
    if (a.day > t) continue;
    if (channel && a.channel !== channel) continue;
    if (!topicMatch(i, topic)) continue;
    if (unc && !isUncertain(i)) continue;
    hit.push(i);
  }
  return { total: hit.length, items: hit.slice(offset, offset + limit).map(toAppeal) };
}

const CLUSTERS: { id: number; first: number; rate: number; terms: string[]; examples: string[]; districts: string[] }[] = [
  {
    id: 1,
    first: 372,
    rate: 0.62,
    terms: ['домофон', 'приложение', 'не в сети', 'ключ', 'трубка', 'курьер'],
    examples: [
      'Новый домофон не открывает дверь по ключу, приложение пишет «устройство не в сети».',
      'Умный домофон завис, трубка в квартире молчит, курьеры не могут попасть в подъезд.',
      'после замены домофона половина ключей не работает, в приложении ошибка',
    ],
    districts: ['Южный', 'Нагорный', 'Центральный'],
  },
  {
    id: 2,
    first: 288,
    rate: 0.17,
    terms: ['электросамокат', 'зарядка', 'розетка', 'площадка', 'аккумулятор'],
    examples: [
      'В подъезде заряжают электросамокаты от общей розетки, провода через всю площадку.',
      'На первом этаже склад самокатов проката, заряжают ночью, пахнет горелым пластиком.',
    ],
    districts: ['Привокзальный', 'Центральный'],
  },
  {
    id: 3,
    first: 455,
    rate: 0.3,
    terms: ['антенна', 'оператор', 'крыша', 'гул', 'оборудование связи'],
    examples: [
      'На крыше без согласия жильцов поставили оборудование сотового оператора, гудит круглые сутки.',
      'Кто разрешил антенну на нашем доме? После монтажа потекла кровля над 4 подъездом.',
    ],
    districts: ['Северный'],
  },
];
function newTopics(p: Params): NewTopic[] {
  const t = day(p);
  return CLUSTERS.filter((c) => t >= c.first + 14)
    .map((c) => {
      const age = t - c.first;
      const size = Math.round(15 + c.rate * age + (c.id === 1 ? 0.0016 * age * age : 0));
      const prevAge = Math.max(0, age - 30);
      const prev = Math.round(15 + c.rate * prevAge + (c.id === 1 ? 0.0016 * prevAge * prevAge : 0));
      return {
        cluster_id: c.id,
        size,
        growth30: size - (age < 30 ? 0 : prev),
        first_seen: W.dateOf(c.first),
        terms: c.terms,
        examples: c.examples,
        districts: c.districts,
        name: clusterNames.get(c.id) ?? null,
      };
    })
    .sort((a, b) => b.growth30 - a.growth30);
}

function weightNow(code: string, base: number, month: number, k: number): number {
  const drift: Record<string, number> = { excess: 0.05, breadth: -0.12, recurrence: 0.22, reopen: 0.38, duration: -0.18, trend: 0.1, severity: -0.06, escalation: -0.2, precursor: 0.27 };
  const grow = Math.min(1, month / 12) + k * 0.3;
  return Math.round((base * (1 + (drift[code] ?? 0) * grow) + W.h01(month, k, code.length) * 0.04) * 100) / 100;
}
function monthIdx(t: number): number {
  const d = W.dateOf(t);
  return (Number(d.slice(0, 4)) - 2025) * 12 + Number(d.slice(5, 7)) - 5;
}
function marksCount(t: number): number {
  let n = 0;
  inspections.forEach((l) => (n += l.length));
  return Math.round(t * 0.52) + n;
}
function weights(p: Params): Weights {
  const t = day(p);
  const m = monthIdx(t);
  return {
    month: W.dateOf(t).slice(0, 7),
    items: W.FEATURES.map((f) => ({ feature: f.code, label: f.label, start: f.w, current: weightNow(f.code, f.w, m, refits) })),
    n_marks: marksCount(t),
  };
}
function refit(): Refit {
  const m = monthIdx(W.DAYS - 1);
  const before = W.FEATURES.map((f) => weightNow(f.code, f.w, m, refits));
  refits += 1;
  return {
    n_marks: marksCount(W.DAYS - 1),
    items: W.FEATURES.map((f, i) => ({ feature: f.code, label: f.label, before: before[i], after: weightNow(f.code, f.w, m, refits) })),
  };
}

function ukRatio(uk: (typeof W.UKS)[number], t: number): number {
  const k = Math.min(1, 0.35 + t / 300);
  return Math.round((1 + (uk.ratio - 1) * k + (W.h01(uk.uk_id, Math.floor(t / 14)) - 0.5) * 0.04) * 100) / 100;
}
function uks(p: Params): UkRow[] {
  const t = day(p);
  return W.UKS.map((uk, i) => {
    const ratio = ukRatio(uk, t);
    const prob = Math.round(Math.max(0.01, Math.min(0.99, 1 / (1 + Math.exp(-(ratio - 1.12) * 9)))) * 100) / 100;
    return {
      uk_id: uk.uk_id,
      name: uk.name,
      houses: W.houses.filter((h) => h.uk === i).length,
      ratio,
      prob_worse: prob,
      reopen_share: Math.round((uk.reopen * (0.7 + 0.3 * Math.min(1, t / 200)) + (W.h01(uk.uk_id, 7, Math.floor(t / 20)) - 0.5) * 0.02) * 100) / 100,
      median_close_days: uk.close,
      flag: ratio > 1.4 && prob > 0.9,
    };
  }).sort((a, b) => (b.ratio ?? 0) - (a.ratio ?? 0));
}

function proof(): ProofReport {
  const months: string[] = [];
  for (let m = 1; m < 18; m++) {
    const y = 2025 + Math.floor((4 + m) / 12);
    months.push(`${y}-${String(((4 + m) % 12) + 1).padStart(2, '0')}`);
  }
  const timeline: ProofReport['timeline'] = [];
  for (let t = 35; t < W.DAYS; t += 7) {
    const k = Math.min(1, (t - 35) / 200);
    timeline.push({
      date: W.dateOf(t),
      domovoy_p20: Math.round((0.66 + 0.21 * k + (W.h01(t, 601) - 0.5) * 0.09) * 100) / 100,
      baseline_p20: Math.round((0.3 + 0.07 * Math.sin(t / 40) + (W.h01(t, 602) - 0.5) * 0.1) * 100) / 100,
    });
  }
  const T = (id: string, step: number, name: string, description: string, passed: boolean, detail: string) => ({ id, step, name, description, passed, detail });
  return {
    seeds: [11, 12, 13],
    k: 20,
    metrics: {
      domovoy: { p10: 0.93, p20: 0.87, p50: 0.71, recall: 0.78, median_delay_days: 24 },
      baseline_top: { p10: 0.43, p20: 0.38, p50: 0.33, recall: 0.41, median_delay_days: 61 },
      baseline_threshold: { p10: 0.37, p20: 0.32, p50: 0.3, recall: 0.52, median_delay_days: 55 },
    },
    lead: {
      median_days: 34,
      histogram: [
        { bucket: '< 0', count: 3 },
        { bucket: '0–7', count: 6 },
        { bucket: '8–14', count: 9 },
        { bucket: '15–30', count: 17 },
        { bucket: '31–60', count: 22 },
        { bucket: '61–90', count: 11 },
        { bucket: '> 90', count: 7 },
      ],
      baseline_never: 41,
      compared: 75,
    },
    traps: [
      T('clean', 1, 'Очевидно проблемный дом', 'Аккуратные тексты, точные адреса', true, 'В первой пятёрке через 9 дней после начала дефекта'),
      T('typos', 2, 'Опечатки, капс, сокращения', 'Тема определяется по искажённому тексту', true, 'F1 на зашумлённых текстах 0,89'),
      T('addr', 2, 'Варианты записи адреса', '«Ленина 5/2», «пятый дом, 2 корпус»', true, '96 % адресов сведены к верному дому'),
      T('multi', 2, 'Один человек — три канала', 'Не считать трижды', true, '93 % дубликатов склеены в один голос'),
      T('outage', 3, 'Массовая разовая авария', '30 жалоб за вечер — не системная проблема', true, 'Ни один дом не получил статус «риск»; у подсчёта жалоб — 11 из 12 в топе'),
      T('quiet', 3, 'Тихая хроническая течь', '2 жалобы в месяц полгода', true, 'Замечена на 71 день раньше подсчёта жалоб'),
      T('size', 3, 'Большой дом против маленького', 'Норма учитывает число квартир', true, 'Крупные дома без дефектов в топ-20 не попадают'),
      T('serial', 4, 'Серийный жалобщик', '25+ обращений одного человека', true, 'Уровень причины «квартира», риск дома не выше 12'),
      T('copy', 4, 'Коллективное письмо копипастом', 'Одинаковый текст от разных людей', true, 'Один инцидент, 14 голосов'),
      T('offtopic', 4, 'Соседи и не-ЖКХ темы', 'Не должны идти в риск', true, '97 % помечены как не относящиеся к инспекции'),
      T('two', 4, 'Две проблемы в одном обращении', 'Обе темы распознаны', true, 'Вторая тема найдена в 81 % случаев'),
      T('season', 5, 'Пуск отопления', 'Сезонный всплеск — не сигнал', true, 'В октябре доля «отопления» в топ-20 не выросла'),
      T('network', 5, 'Авария на теплосети', 'Несколько домов сразу', true, '6 из 6 аварий собраны в сетевой инцидент'),
      T('newbuild', 5, 'Новостройка с гарантийными дефектами', 'Много мелких разных тем', true, 'Статус «наблюдение», не выше'),
      T('formal', 6, 'Формальные закрытия', 'Заявка закрыта, проблема вернулась', true, 'Возвраты найдены в 88 % случаев'),
      T('baduk', 6, 'Плохая управляющая компания', 'Частоты выше нормы по многим домам', true, 'УК отмечена флагом через 74 дня'),
      T('ukjournal', 6, 'УК занижает категории', 'Журнал УК искажён', true, 'Темы берутся из текста, а не из категории журнала'),
      T('slow', 7, 'Медленный дефект со стадиями', 'Кровля → плесень → замыкание', true, 'Цепочка найдена, дом поднят за 38 дней до второй стадии'),
      T('fixed', 7, 'Проблема исчезла после ремонта', 'Риск должен упасть', true, 'Риск ниже 20 через 41 день после ремонта'),
      T('ukchange', 7, 'Смена управляющей компании', 'История дома не теряется', false, 'Рейтинг старой УК ещё 30 дней учитывает дом'),
      T('newtopic', 8, 'Новая тема вне словаря', 'Сбои домофонов нового типа', true, 'Группа найдена на 19-й день, 3 ключевых слова верны'),
      T('nohouse', 8, 'Адрес без дома', 'Не приклеивать наугад', true, 'Все такие обращения ушли в очередь неуверенных'),
      T('renamed', 8, 'Переименованная улица', 'Старое название', true, '91 % сведено по справочнику старых названий'),
      T('backdate', 8, 'Обращения задним числом', 'Учитывать с даты регистрации', false, '2 из 40 сдвинули границу инцидента назад'),
    ],
    text: { f1_all: 0.91, f1_heldout: 0.84, address_match: 0.96, dedup_precision: 0.93, incident_purity: 0.9 },
    learning_curve: months.map((month, i) => ({
      month,
      fixed_p20: Math.round((0.79 + (W.h01(i, 611) - 0.5) * 0.05) * 100) / 100,
      learned_p20: Math.round((0.79 + 0.09 * (1 - Math.exp(-i / 4)) + (W.h01(i, 612) - 0.5) * 0.03) * 100) / 100,
    })),
    timeline,
  };
}

function meta(): Meta {
  return {
    city: W.CITY,
    date_min: W.dateOf(0),
    date_max: W.dateOf(W.DAYS - 1),
    houses: W.houses.length,
    appeals: W.appealsAll().length,
    k: W.K,
    districts: W.DISTRICTS,
    uks: W.UKS.map((u) => ({ uk_id: u.uk_id, name: u.name })),
    topics: W.TOPICS,
    features: W.FEATURES.map((f) => ({ code: f.code, label: f.label })),
    channels: [
      { code: 'portal', name: 'Портал' },
      { code: 'dispatch', name: 'Диспетчерская' },
      { code: 'email', name: 'Электронная почта' },
      { code: 'social', name: 'Соцсети' },
      { code: 'uk_journal', name: 'Журнал УК' },
    ],
  };
}

function route(method: string, path: string, p: Params, body: unknown): unknown {
  const b = (body && typeof body === 'object' ? body : {}) as Record<string, unknown>;
  let m: RegExpExecArray | null;
  if (method === 'GET') {
    if (path === '/meta') return meta();
    if (path === '/ranking') return ranking(p);
    if (path === '/plan') return plan(p);
    if (path === '/map/static') return mapStatic();
    if (path === '/map') return mapDay(p);
    if ((m = /^\/houses\/([^/]+)$/.exec(path))) return houseCard(decodeURIComponent(m[1]), p);
    if ((m = /^\/houses\/([^/]+)\/appeals$/.exec(path))) return houseAppeals(decodeURIComponent(m[1]), p);
    if ((m = /^\/real\/houses\/([^/]+)\/tasks$/.exec(path))) return houseTasks(decodeURIComponent(m[1]), p);
    if (path === '/appeals') return appeals(p);
    if (path === '/topics/new') return newTopics(p);
    if (path === '/learn/weights') return weights(p);
    if (path === '/uks') return uks(p);
    if (path === '/networks') return netIncidents(day(p));
    if (path === '/proof') return proof();
  } else {
    if ((m = /^\/appeals\/([^/]+)\/correct$/.exec(path))) {
      const id = Number(m[1]);
      const topic = str(b.topic);
      if (!W.TOPIC_NAME[topic]) throw new ApiError('Запрос отклонён: неизвестная тема', 422);
      if (!(id >= 1 && id <= W.appealsAll().length)) throw new ApiError('Не найдено: обращения с таким номером нет', 404);
      corrections.set(id, topic);
      return { ok: true };
    }
    if ((m = /^\/topics\/new\/([^/]+)\/name$/.exec(path))) {
      const name = str(b.name).trim();
      if (!name) throw new ApiError('Запрос отклонён: пустое название', 422);
      clusterNames.set(Number(m[1]), name);
      return { ok: true };
    }
    if ((m = /^\/houses\/([^/]+)\/inspection$/.exec(path))) {
      const h = findHouse(decodeURIComponent(m[1]));
      const result = str(b.result);
      if (result !== 'confirmed' && result !== 'partial' && result !== 'rejected') throw new ApiError('Запрос отклонён: неизвестный результат проверки', 422);
      if (W.idxOf(b.date) === null) throw new ApiError('Запрос отклонён: дата вне диапазона данных', 422);
      const list = inspections.get(h.id) ?? [];
      list.push({ date: str(b.date) || W.dateOf(W.DAYS - 1), result, note: str(b.note), source: 'инспектор' });
      inspections.set(h.id, list);
      return { ok: true };
    }
    if (path === '/learn/refit') return refit();
  }
  throw new ApiError(`Не найдено: ${method} ${path}`, 404);
}

export function handle(method: string, path: string, params: Params, body: unknown): Promise<unknown> {
  return new Promise((resolve, reject) => {
    window.setTimeout(
      () => {
        try {
          // копия через JSON — чтобы интерфейс получал то же, что пришло бы по сети
          resolve(JSON.parse(JSON.stringify(route(method, path, params, body))));
        } catch (e) {
          reject(e instanceof ApiError ? e : new ApiError(`Ошибка генератора данных: ${String(e)}`, 500));
        }
      },
      method === 'POST' ? 350 : 90,
    );
  });
}
