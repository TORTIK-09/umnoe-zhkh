// Типизированный клиент API «Домового». Типы зеркалят раздел «API-контракт» в docs/plan.md.
// В режиме VITE_MOCK=1 запросы обслуживает генератор из ./mock (подгружается лениво и
// в обычную сборку не попадает).

export type Status = 'норма' | 'наблюдение' | 'риск' | 'системная';
export type Scope = 'apartment' | 'entrance' | 'house' | 'network';
export type Mode = 'fixed' | 'learned';
export type InspectionResult = 'confirmed' | 'partial' | 'rejected';

export interface UkRef {
  uk_id: number | string;
  name: string;
}
export interface TopicRef {
  code: string;
  name: string;
  inspectable: boolean;
}
export interface FeatureRef {
  code: string;
  label: string;
}
export interface ChannelRef {
  code: string;
  name: string;
}
export interface Meta {
  city: string;
  date_min: string;
  date_max: string;
  houses: number;
  appeals: number;
  k: number;
  districts: string[];
  uks: UkRef[];
  topics: TopicRef[];
  features: FeatureRef[];
  channels: ChannelRef[];
}

export interface RankItem {
  rank: number;
  house_id: number;
  address: string;
  district: string;
  uk_name: string;
  risk: number;
  delta7: number;
  status: Status;
  scope: Scope;
  top_topic: string | null;
  top_topic_name: string | null;
  reason: string;
  spark: number[];
  baseline_rank: number | null;
  inspected: boolean;
}
export interface Ranking {
  date: string;
  total: number;
  items: RankItem[];
}
export interface Plan {
  date: string;
  visits: number;
  groups: { district: string; items: RankItem[] }[];
}

export interface MapStatic {
  width: number;
  height: number;
  districts: { name: string; x: number; y: number; w: number; h: number }[];
  streets: { name: string; x1: number; y1: number; x2: number; y2: number }[];
  houses: { house_id: number; x: number; y: number; w: number; h: number; address: string }[];
}
export interface NetIncident {
  net_id: number | string;
  kind: string;
  node_id: number | string;
  topic: string;
  topic_name: string;
  started: string;
  last: string;
  houses: number[];
  appeals: number;
}
export interface MapDay {
  date: string;
  houses: { house_id: number; risk: number; status: Status; scope: Scope }[];
  networks: NetIncident[];
}

export interface AppealTopic {
  topic: string;
  name: string;
  conf: number;
}
export interface AppealFacts {
  duration_days: number | null;
  place: string | null;
  repeat: boolean;
  danger: boolean;
  vulnerable: boolean;
  escalation: boolean;
  blames_uk: boolean;
}
export interface Appeal {
  appeal_id: number;
  registered_at: string;
  channel: string;
  text: string;
  raw_address: string | null;
  house_id: number | null;
  address: string | null;
  addr_confidence: number | null;
  topics: AppealTopic[];
  terms: { term: string; topic: string }[];
  facts: AppealFacts;
  incident_id: number | null;
  duplicate_of: number | null;
  relevant: boolean;
}
export interface AppealsPage {
  total: number;
  items: Appeal[];
}

export interface Contribution {
  feature: string;
  label: string;
  value: number;
  text: string;
  contribution: number;
}
export interface Pair {
  topic: string;
  topic_name: string;
  p: number;
  status: Status;
  scope: Scope;
  contributions: Contribution[];
}
export interface Incident {
  incident_id: number;
  topic: string;
  topic_name: string;
  started: string;
  last: string;
  appeals: number;
  voices: number;
  apartments: number;
  entrances: number[];
  scope: Scope;
  reopened: boolean;
  closed_at: string | null;
  /** Сетевая авария, к которой отнесён инцидент (если известна на выбранную дату). */
  net_id: string | null;
}
export interface Passport {
  year: number | null;
  series: string | null;
  floors: number | null;
  entrances: number | null;
  apartments: number | null;
  roof: string | null;
  elevator: boolean | null;
  gas: boolean | null;
  heat_node: number | string | null;
  water_section: number | string | null;
}
export interface Inspection {
  date: string;
  result: InspectionResult;
  note: string | null;
  source: string | null;
}
export interface HouseCard {
  house_id: number;
  address: string;
  district: string;
  passport: Passport;
  uk: {
    uk_id: number | string;
    name: string;
    ratio: number | null;
    flag: boolean;
    reopen_share: number | null;
    median_close_days: number | null;
  };
  risk: number;
  status: Status;
  scope: Scope;
  rank: number | null;
  inspected: boolean;
  reasons: string[];
  checklist: string[];
  pairs: Pair[];
  incidents: Incident[];
  /** baseline_count — число ВСЕХ жалоб по дому за последние 30 дней (то, что видит простой подсчёт). */
  history: { date: string; risk: number; baseline_count: number }[];
  precursors: { from_name: string; to_name: string; lift: number; text: string }[];
  first_flagged: {
    domovoy: string | null;
    baseline_top: string | null;
    baseline_threshold: string | null;
  };
  inspections: Inspection[];
}

export interface NewTopic {
  cluster_id: number | string;
  size: number;
  growth30: number;
  first_seen: string;
  terms: string[];
  examples: string[];
  districts: string[];
  name: string | null;
}

export interface Weights {
  month: string;
  items: { feature: string; label: string; start: number; current: number }[];
  n_marks: number;
}
export interface Refit {
  n_marks: number;
  items: { feature: string; label: string; before: number; after: number }[];
}

export interface UkRow {
  uk_id: number | string;
  name: string;
  houses: number;
  ratio: number | null;
  prob_worse: number | null;
  reopen_share: number | null;
  median_close_days: number | null;
  flag: boolean | string | null;
}

export interface ApproachMetrics {
  p10: number | null;
  p20: number | null;
  p50: number | null;
  recall: number | null;
  median_delay_days: number | null;
}
export interface Trap {
  id: string | number;
  step: number;
  name: string;
  description: string;
  passed: boolean;
  detail: string;
  /** Сколько случаев такой ловушки было в городе и сколько из них пройдено. */
  n?: number | null;
  n_ok?: number | null;
}
export interface AlarmSide {
  houses_per_day: number | null;
  precision: number | null;
  recall: number | null;
  median_delay_days: number | null;
  /** Для подсчёта жалоб: порог N жалоб за 30 дней. */
  threshold?: number | null;
}
export interface LeadStats {
  /** Плюс — «Домовой» раньше подсчёта, минус — позже. */
  median_days: number | null;
  earlier_share: number | null;
  compared: number | null;
  baseline_never: number | null;
  domovoy_never: number | null;
}
export interface Alarm {
  domovoy?: AlarmSide | null;
  baseline_same_volume?: AlarmSide | null;
  baseline_threshold?: AlarmSide | null;
  lead_same_volume?: LeadStats | null;
  lead_threshold?: LeadStats | null;
}
export interface QueueSide {
  visits: number | null;
  precision: number | null;
  recall: number | null;
  median_delay_days: number | null;
}
export interface Queue {
  domovoy?: QueueSide | null;
  baseline?: QueueSide | null;
  visits_per_week?: number | null;
  lead_median_days?: number | null;
  lead_mean_days?: number | null;
  earlier_share?: number | null;
  compared?: number | null;
  baseline_never?: number | null;
  domovoy_never?: number | null;
}
export interface ProofReport {
  seeds: number[];
  k: number;
  metrics: {
    domovoy: ApproachMetrics;
    baseline_top: ApproachMetrics;
    baseline_threshold: ApproachMetrics;
  };
  /** «Домовой» со стартовыми (экспертными) весами — до обучения на отметках. */
  metrics_fixed?: ApproachMetrics | null;
  lead: {
    median_days: number | null;
    histogram: { bucket: string; count: number }[];
    /** Дефектные дома, которые простой подсчёт так и не заметил. В compared НЕ входят. */
    baseline_never: number;
    /** Дефектные дома, которые не заметил «Домовой». В compared НЕ входят. */
    domovoy_never?: number | null;
    /** Дома, замеченные обоими способами, — по ним построена гистограмма. */
    compared: number;
  };
  totals?: { defects?: number | null; houses?: number | null; appeals?: number | null } | null;
  /** Сигналы тревоги без ограничения длины списка. Может отсутствовать. */
  alarm?: Alarm | null;
  /** Рабочая очередь: раз в неделю первые 20 домов, не проверенных за 60 дней. Может отсутствовать. */
  queue?: Queue | null;
  traps: Trap[];
  text: {
    f1_all: number | null;
    f1_heldout: number | null;
    accuracy_all?: number | null;
    accuracy_heldout?: number | null;
    address_match: number | null;
    address_resolved?: number | null;
    heldout_curve?: { month: number; accuracy: number | null }[] | null;
    dedup_precision: number | null;
    incident_purity: number | null;
  };
  learning_curve: { month: string; fixed_p20: number | null; learned_p20: number | null }[];
  timeline: { date: string; domovoy_p20: number | null; baseline_p20: number | null }[];
}

export interface Ok {
  ok: boolean;
}

// ---------------------------------------------------------------------------

export const IS_MOCK = import.meta.env.VITE_MOCK === '1';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

type Params = Record<string, string | number | boolean | null | undefined>;

function queryString(params?: Params): string {
  if (!params) return '';
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue;
    q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : '';
}

function detailOf(body: unknown): string | null {
  if (body && typeof body === 'object' && 'detail' in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === 'string') return d;
    if (Array.isArray(d)) {
      return d
        .map((x) => (x && typeof x === 'object' && 'msg' in x ? String((x as { msg: unknown }).msg) : String(x)))
        .join('; ');
    }
  }
  return null;
}

const TIMEOUT_MS = 20000;

async function request<T>(method: 'GET' | 'POST', path: string, params?: Params, body?: unknown): Promise<T> {
  if (import.meta.env.VITE_MOCK === '1') {
    const mock = await import('./mock/server');
    return mock.handle(method, path, params ?? {}, body) as Promise<T>;
  }
  const ctrl = new AbortController();
  const timer = window.setTimeout(() => ctrl.abort(), TIMEOUT_MS);
  let res: Response;
  try {
    res = await fetch(`/api${path}${queryString(params)}`, {
      method,
      headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: ctrl.signal,
    });
  } catch (e) {
    const aborted = e instanceof DOMException && e.name === 'AbortError';
    throw new ApiError(
      aborted
        ? 'Сервер не ответил за 20 секунд.'
        : 'Нет связи с сервером данных. Проверьте, что API запущен (порт 8000).',
      0,
    );
  } finally {
    window.clearTimeout(timer);
  }
  let parsed: unknown = null;
  const text = await res.text().catch(() => '');
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
  }
  if (!res.ok) {
    const detail = detailOf(parsed);
    const base =
      res.status === 404
        ? 'Не найдено'
        : res.status === 422
          ? 'Запрос отклонён'
          : res.status >= 500
            ? 'Сервер данных недоступен или вернул ошибку'
            : 'Ошибка запроса';
    throw new ApiError(detail ? `${base}: ${detail}` : `${base} (код ${res.status}).`, res.status);
  }
  if (parsed === null) {
    throw new ApiError('Сервер вернул ответ, который не удалось разобрать.', res.status);
  }
  return parsed as T;
}

export interface RankingQuery {
  date?: string;
  district?: string;
  uk_id?: string;
  topic?: string;
  status?: string;
  mode?: Mode;
  limit?: number;
  offset?: number;
}
export interface AppealsQuery {
  date?: string;
  channel?: string;
  topic?: string;
  uncertain?: boolean;
  limit?: number;
  offset?: number;
}

export const api = {
  meta: () => request<Meta>('GET', '/meta'),
  ranking: (q: RankingQuery) => request<Ranking>('GET', '/ranking', { ...q }),
  plan: (date: string, visits: number, mode?: Mode) => request<Plan>('GET', '/plan', { date, visits, mode }),
  mapStatic: () => request<MapStatic>('GET', '/map/static'),
  map: (date: string, mode?: Mode) => request<MapDay>('GET', '/map', { date, mode }),
  house: (id: number | string, date: string, mode?: Mode) =>
    request<HouseCard>('GET', `/houses/${encodeURIComponent(String(id))}`, { date, mode }),
  houseAppeals: (id: number | string, date: string, topic?: string, limit = 100) =>
    request<Appeal[]>('GET', `/houses/${encodeURIComponent(String(id))}/appeals`, { date, topic, limit }),
  appeals: (q: AppealsQuery) =>
    request<AppealsPage>('GET', '/appeals', { ...q, uncertain: q.uncertain ? true : undefined }),
  correctAppeal: (id: number, topic: string) =>
    request<Ok>('POST', `/appeals/${encodeURIComponent(String(id))}/correct`, undefined, { topic }),
  newTopics: (date: string) => request<NewTopic[]>('GET', '/topics/new', { date }),
  nameTopic: (clusterId: number | string, name: string) =>
    request<Ok>('POST', `/topics/new/${encodeURIComponent(String(clusterId))}/name`, undefined, { name }),
  inspect: (id: number | string, body: { date: string; result: InspectionResult; note: string }) =>
    request<Ok>('POST', `/houses/${encodeURIComponent(String(id))}/inspection`, undefined, body),
  weights: (date: string) => request<Weights>('GET', '/learn/weights', { date }),
  refit: () => request<Refit>('POST', '/learn/refit', undefined, {}),
  uks: (date: string) => request<UkRow[]>('GET', '/uks', { date }),
  networks: (date: string) => request<NetIncident[]>('GET', '/networks', { date }),
  proof: () => request<ProofReport>('GET', '/proof'),
  /** 'pending' — отчёт ещё не собран (404) или прямо сейчас перезаписывается (503). */
  proofOrPending: async (): Promise<ProofReport | 'pending'> => {
    try {
      return await request<ProofReport>('GET', '/proof');
    } catch (e) {
      if (e instanceof ApiError && (e.status === 404 || e.status === 503)) return 'pending';
      throw e;
    }
  },
};
