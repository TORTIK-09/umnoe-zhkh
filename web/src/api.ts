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
  /** real — настоящие наборы данных, demo — вымышленный город */
  kind?: 'real' | 'demo';
  city_key?: string | null;
  has_map?: boolean;
  /** region — карта области по границам округов (настоящие данные), scheme — условная схема города */
  map_kind?: 'region' | 'scheme';
  has_proof?: boolean;
  notes?: string[];
  protocols?: number | null;
  /** территории, закреплённые за пользователем; пусто — без ограничений */
  territories?: string[];
  work_districts?: string[];
  all_districts?: string[];
}

export interface CityRef {
  key: string;
  name: string;
  about: string;
  kind: 'real' | 'demo';
}
export interface Cities {
  cities: CityRef[];
  default: string;
  current: string;
}

/** Протокол жилищного надзора по дому (только настоящие данные) */
export interface Protocol {
  protocol_id: number;
  date: string;
  article: string;
  basis: string;
  subject_kind: string;
  org_raw: string;
  decision: string;
  fine: number | null;
  paid: number | null;
  appealed: number;
  confidence: number;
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

/** Округ на карте области: контур уже в координатах карты (спека 5, пункт 13). */
export interface MapRegion {
  name: string;
  /** контур — готовая строка для <path d> */
  d: string;
  cx: number;
  cy: number;
  box: [number, number, number, number];
  houses: number;
  open_tasks: number;
  risk_houses: number;
}
export interface MapRegions {
  width: number;
  height: number;
  attribution: string;
  /** округа, закреплённые за пользователем; пусто — вся область */
  home: string[];
  regions: MapRegion[];
  coverage: { houses: number; placed: number; exact: number; near: number; street: number; region: number; share_exact: number; share_found: number };
}
export interface MapRegionHouse {
  house_id: number;
  x: number;
  y: number;
  address: string;
  /** house — найден сам дом; остальное — положение приблизительное */
  kind: 'house' | 'near' | 'street' | 'region';
  open_tasks?: number;
  risk?: number;
  status?: string;
  place?: string;
  note?: string;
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
  /** только настоящие данные: ответ ведомства и тема из источника */
  answer?: string;
  subject?: string | null;
  subsubject?: string | null;
  agency?: string | null;
  group?: string | null;
  group_name?: string | null;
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
  protocols?: Protocol[];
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
// Спека 5, пункт 8б: история заявок и решений внутри дома

export type TaskOutcome = 'resolved' | 'not_resolved' | 'unknown' | 'in_work';

export interface HouseTaskVisit {
  no: number;
  planned_for: string | null;
  arrived_at: string | null;
  outcome: string | null;
  note: string | null;
}

export interface HouseTaskFile {
  file_id: number;
  name: string;
  mime: string;
  size: number;
  uploaded_at: string;
}

export interface HouseTaskItem {
  task_id: number;
  date: string | null;
  theme: string;
  severity: number;
  severity_name: string;
  repeat_appeal: boolean;
  repeat_visit: boolean;
  solved_by: string | null;
  days_spent: number | null;
  outcome: TaskOutcome;
  outcome_name: string;
  status: string;
  result: string | null;
  result_text: string | null;
  close_reason: string | null;
  visits: HouseTaskVisit[];
  files: HouseTaskFile[];
}

export interface HouseTasks {
  house: { house_id: number; address: string | null; district: string | null };
  today: string;
  total: number;
  counts: { resolved: number; not_resolved: number; unknown: number; in_work: number };
  avg_days: number | null;
  items: HouseTaskItem[];
}

// ---------------------------------------------------------------------------
// Спека 2: контроль ответов ведомств

export type CaseKind = 'broken_promise' | 'open_promise' | 'returned' | 'ping_pong' | 'ignored';
export type AnswerOutcome = 'done' | 'promise' | 'redirect' | 'refusal' | 'formal' | 'empty' | 'explain';

/** Названия исходов и видов случаев для экрана — коды пользователю не показываем. */
export const ANSWER_OUTCOMES: AnswerOutcome[] = ['done', 'promise', 'redirect', 'refusal', 'formal', 'empty', 'explain'];
export const ANSWER_OUTCOME_LABEL: Record<AnswerOutcome, string> = {
  done: 'Сообщили, что устранено',
  promise: 'Пообещали сделать',
  redirect: 'Переадресовали',
  refusal: 'Отказали или не нашли нарушений',
  formal: 'Формальный ответ',
  empty: 'Ответа нет',
  explain: 'Разъяснили правила',
};
export const CASE_KINDS: CaseKind[] = ['broken_promise', 'open_promise', 'returned', 'ping_pong', 'ignored'];
export const CASE_KIND_LABEL: Record<CaseKind, string> = {
  broken_promise: 'Обещание не выполнено',
  open_promise: 'Обещание без срока, жалобы идут',
  returned: 'Вернулись после «устранено»',
  ping_pong: 'Переадресация по кругу',
  ignored: 'Нет ответа по существу',
};

/** Обращение в ленте с исходом ответа. */
export interface AnswerSummary {
  appeal_id: number;
  date: string;
  outcome: AnswerOutcome;
  outcomes_all: AnswerOutcome[];
  due_date: string | null;
  answer_date: string | null;
  answer_date_source: 'text' | 'estimate' | null;
  evidence: string | null;
  org_raw: string | null;
  text: string;
  address_raw: string | null;
  house_id: number | null;
  house_address: string | null;
  group_code: string | null;
  municipality: string | null;
  agency: string | null;
}
export interface AnswersPage {
  /** false — таблицы контроля ответов для города ещё не посчитаны */
  ready: boolean;
  note?: string;
  total: number;
  items: AnswerSummary[];
}

export interface CaseItem {
  case_id: number;
  kind: CaseKind;
  serial: boolean;
  house_id: number;
  address: string | null;
  district: string | null;
  group_code: string;
  group_name: string;
  subject: string | null;
  agency: string | null;
  urgency: string | null;
  due_date: string | null;
  days_after: number;
  answer_date: string | null;
  answer_date_source: 'text' | 'estimate' | null;
  first_appeal_id: number;
  first_date: string;
  first_text: string;
  /** ответ ведомства без обращения к заявителю */
  first_answer: string;
  first_outcome: AnswerOutcome | null;
  /** фрагмент ответа, по которому найден случай (обещание, «устранено», переадресация) */
  first_evidence: string | null;
  next_appeal_id: number;
  next_date: string;
  next_text: string;
  next_answer: string;
  next_outcome: AnswerOutcome | null;
  next_evidence: string | null;
}
export interface AnswersCasesPage {
  ready: boolean;
  note?: string;
  total: number;
  items: CaseItem[];
  /** true — на сервере есть привязка домов к компаниям и фильтр org_id работает */
  org_filter: boolean;
}
export interface AnswersFilters {
  ready: boolean;
  agencies: string[];
  municipalities: string[];
  groups: { code: string; name: string }[];
}

export interface AnswerShares {
  total: number;
  promises: number;
  share_done: number;
  share_promise: number;
  share_redirect: number;
  share_refusal: number;
  share_formal: number;
  share_empty: number;
  share_explain: number;
}
export interface AgencyRow extends AnswerShares {
  agency: string;
  /** случаев «обещание не выполнено» и их доля от ответов с обещанием */
  broken: number;
  share_broken: number;
}
export interface AnswerGroupRow extends AnswerShares {
  group_code: string;
  group_name: string;
}
export interface AnswersSummaryData extends Omit<AnswerShares, 'promises'> {
  ready: boolean;
  note?: string;
  by_outcome: Record<AnswerOutcome, number>;
  promises: number;
  promises_with_due: number;
  agency_by: AgencyRow[];
  group_by: AnswerGroupRow[];
  /** кварталы, за которые есть ответы: «2026-1» */
  quarters: string[];
  cases_total: number;
  cases_by_kind: Record<CaseKind, number>;
}
export interface AnswersProofData {
  ready: boolean;
  note: string;
  /** точность на размеченной выборке не измерялась — всегда false, пока разметки нет */
  accuracy_measured: boolean;
  outcomes_parsed: number;
  by_outcome: Record<AnswerOutcome, number>;
  promises: number;
  promises_with_due: number;
  answer_date_from_text: number;
  cases_found: number;
  cases_by_kind: Record<CaseKind, number>;
  cases_serial_by_kind: Record<CaseKind, number>;
  created_at: string | null;
}

// ---------------------------------------------------------------------------

export const IS_MOCK = import.meta.env.VITE_MOCK === '1';

export class ApiError extends Error {
  status: number;
  /** Текст ошибки от сервера (`detail`) без служебной приставки — если сервер его прислал. */
  detail: string | null;
  constructor(message: string, status: number, detail: string | null = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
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

export type UserRole = 'admin' | 'administrator' | 'worker' | 'user';
export type ComplaintStatus = 'new' | 'in_progress' | 'resolved';

export interface PortalUser {
  user_id: number;
  email: string;
  full_name: string;
  role: UserRole;
  role_label: string;
  phone?: string | null;
  house_id?: number | null;
  address?: string | null;
  apartment?: number | null;
  entrance?: number | null;
  district?: string | null;
  block_reason?: string | null;
  bio?: string | null;
  notify_email?: boolean;
  view_key?: string;
  active?: boolean;
  created_at?: string;
  territories?: string[];
  menu_layout?: 'top' | 'side';
}

export interface CaptchaChallenge {
  captcha_id: string;
  svg: string;
}

export interface PortalEmail {
  email_id: number;
  from_email: string;
  to_email: string;
  user_id?: number | null;
  subject: string;
  body_text: string;
  body_html: string;
  kind: string;
  complaint_id?: number | null;
  appeal_id?: number | null;
  status: string;
  smtp_info?: string | null;
  created_at: string;
}

export interface PortalComplaint {
  complaint_id: number;
  appeal_id: number;
  user_id?: number | null;
  user_email: string;
  user_name: string;
  user_phone?: string | null;
  house_id?: number | null;
  address?: string | null;
  raw_address?: string | null;
  entrance?: number | null;
  apartment?: number | null;
  topic: string;
  topic_name: string;
  text: string;
  status: ComplaintStatus;
  status_label: string;
  worker_id?: number | null;
  worker_name?: string | null;
  resolution_note?: string | null;
  incident_id?: number | null;
  created_at: string;
  updated_at: string;
  resolved_at?: string | null;
  district?: string;
  uk_name?: string;
  checklist?: string[];
  link_sig?: string;
  email_notification?: PortalEmail;
}

export interface HouseDirectoryItem {
  house_id: number;
  address: string;
  district: string;
  uk_name: string;
  entrances: number;
  apartments: number;
}

export interface SmtpConfig {
  smtp_from: string;
  smtp_host: string;
  smtp_port: number;
  smtp_user: string;
  smtp_security: string;
  has_password: boolean;
}

const CITY_KEY = 'domovoy-city';

/** Выбранный город; null — тот, что сервер считает основным */
export function getCity(): string | null {
  try {
    return window.localStorage.getItem(CITY_KEY);
  } catch {
    return null;
  }
}

/** Запоминает город и перезагружает приложение: у каждого города свои данные и свой вход */
export function switchCity(key: string): void {
  try {
    window.localStorage.setItem(CITY_KEY, key);
  } catch {
    /* ignore */
  }
  document.cookie = `domovoy_city=${encodeURIComponent(key)}; path=/; max-age=31536000; SameSite=Strict`;
  window.location.assign('/');
}

const citySuffix = (): string => {
  const c = getCity();
  return c ? `:${c}` : '';
};
const TOKEN_KEY = 'domovoy-auth-token';
const VIEW_KEY = 'domovoy-view-key';
const TAB_INIT_KEY = 'domovoy-tab-initialized';

export function getAuthToken(): string | null {
  try {
    return window.sessionStorage.getItem(TOKEN_KEY + citySuffix());
  } catch {
    return null;
  }
}

export function getViewKey(): string | null {
  try {
    return window.sessionStorage.getItem(VIEW_KEY + citySuffix());
  } catch {
    return null;
  }
}

export function isTabInitialized(): boolean {
  try {
    return window.sessionStorage.getItem(TAB_INIT_KEY + citySuffix()) === '1';
  } catch {
    return false;
  }
}

export function markTabInitialized(): void {
  try {
    window.sessionStorage.setItem(TAB_INIT_KEY + citySuffix(), '1');
  } catch {
    /* ignore */
  }
}

export function setAuthSession(token: string, viewKey?: string): void {
  try {
    window.sessionStorage.setItem(TOKEN_KEY + citySuffix(), token);
    if (viewKey) window.sessionStorage.setItem(VIEW_KEY + citySuffix(), viewKey);
    window.sessionStorage.setItem(TAB_INIT_KEY + citySuffix(), '1');
  } catch {
    /* ignore */
  }
}

export function clearAuthSession(): void {
  try {
    window.sessionStorage.removeItem(TOKEN_KEY + citySuffix());
    window.sessionStorage.removeItem(VIEW_KEY + citySuffix());
    window.sessionStorage.removeItem(TAB_INIT_KEY + citySuffix());
  } catch {
    /* ignore */
  }
}

/** Скачать файл, который сервер собирает по запросу (выгрузка в Excel). Возвращает имя файла из ответа. */
export async function download(path: string, body: unknown, fallbackName: string): Promise<string> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const token = getAuthToken();
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const vk = getViewKey();
  if (vk) headers['X-Domovoy-View-Key'] = vk;
  const city = getCity();
  if (city) headers['X-Domovoy-City'] = city;
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { method: 'POST', headers, body: JSON.stringify(body), credentials: 'same-origin' });
  } catch {
    throw new ApiError('Нет связи с сервером.', 0);
  }
  if (!res.ok) {
    const parsed: unknown = await res.json().catch(() => null);
    throw new ApiError(detailOf(parsed) || 'Файл не удалось собрать.', res.status);
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 5000);
  return name;
}

export async function request<T>(method: 'GET' | 'POST', path: string, params?: Params, body?: unknown): Promise<T> {
  if (import.meta.env.VITE_MOCK === '1') {
    const mock = await import('./mock/server');
    return mock.handle(method, path, params ?? {}, body) as Promise<T>;
  }
  const ctrl = new AbortController();
  const timer = window.setTimeout(() => ctrl.abort(), TIMEOUT_MS);
  const headers: Record<string, string> = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const token = getAuthToken();
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const vk = getViewKey();
  if (vk) headers['X-Domovoy-View-Key'] = vk;
  const city = getCity();
  if (city) headers['X-Domovoy-City'] = city;
  let res: Response;
  try {
    res = await fetch(`/api${path}${queryString(params)}`, {
      method,
      headers: Object.keys(headers).length ? headers : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      credentials: 'same-origin',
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
      res.status === 401
        ? 'Требуется авторизация'
        : res.status === 403
          ? 'Доступ запрещён'
          : res.status === 404
            ? 'Не найдено'
            : res.status === 422
              ? 'Запрос отклонён'
              : res.status >= 500
                ? 'Сервер данных недоступен или вернул ошибку'
                : 'Ошибка запроса';
    throw new ApiError(detail ? `${base}: ${detail}` : `${base} (код ${res.status}).`, res.status, detail);
  }
  if (parsed === null) {
    throw new ApiError('Сервер вернул ответ, который не удалось разобрать.', res.status);
  }
  return parsed as T;
}

export interface RankingQuery {
  date?: string;
  q?: string;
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
  appeal_id?: number;
  channel?: string;
  topic?: string;
  uncertain?: boolean;
  limit?: number;
  offset?: number;
}

export const api = {
  meta: () => request<Meta>('GET', '/meta'),
  cities: (): Promise<Cities | null> =>
    import.meta.env.VITE_MOCK === '1' ? Promise.resolve(null) : request<Cities>('GET', '/cities').catch(() => null),
  ranking: (q: RankingQuery) => request<Ranking>('GET', '/ranking', { ...q }),
  plan: (date: string, visits: number, mode?: Mode) => request<Plan>('GET', '/plan', { date, visits, mode }),
  mapStatic: () => request<MapStatic>('GET', '/map/static'),
  map: (date: string, mode?: Mode) => request<MapDay>('GET', '/map', { date, mode }),
  mapRegions: () => request<MapRegions>('GET', '/real/map/regions'),
  mapRegionHouses: (region: string) => request<{ region: string | null; houses: MapRegionHouse[] }>('GET', '/real/map/houses', { region }),
  house: (id: number | string, date: string, mode?: Mode) =>
    request<HouseCard>('GET', `/houses/${encodeURIComponent(String(id))}`, { date, mode }),
  houseAppeals: (id: number | string, date: string, topic?: string, limit = 100) =>
    request<Appeal[]>('GET', `/houses/${encodeURIComponent(String(id))}/appeals`, { date, topic, limit }),
  houseTasks: (id: number | string) =>
    request<HouseTasks>('GET', `/real/houses/${encodeURIComponent(String(id))}/tasks`),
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

  // --- Авторизация, капча, восстановление пароля, профиль, портал жителя, кабинет работника и админ-панель ---
  getCaptcha: () => request<CaptchaChallenge>('GET', '/auth/captcha'),
  authLogin: (body: { email: string; password: string }) =>
    request<{ token: string; user: PortalUser }>('POST', '/auth/login', undefined, body),
  authRegister: (body: {
    email: string;
    password: string;
    full_name: string;
    phone?: string;
    house_id?: number | null;
    address?: string;
    entrance?: number | null;
    apartment?: number | null;
    initial_complaint_text?: string;
    initial_complaint_topic?: string;
    captcha_id: string;
    captcha_answer: string;
  }) =>
    request<{
      token: string;
      user: PortalUser;
      email_notification: PortalEmail;
      initial_complaint?: PortalComplaint | null;
    }>('POST', '/auth/register', undefined, body),
  authForgotPassword: (email: string) =>
    request<{ ok: boolean; demo?: boolean; email_notification?: PortalEmail }>('POST', '/auth/forgot-password', undefined, { email }),
  authResetPassword: (body: { email: string; code: string; new_password: string }) =>
    request<Ok>('POST', '/auth/reset-password', undefined, body),
  authLogout: () => request<Ok>('POST', '/auth/logout', undefined, {}),
  authMe: () => request<{ user: PortalUser }>('GET', '/auth/me'),
  verifyLink: (path: string, sig = '') =>
    request<{ ok: boolean; sig: string }>('POST', '/auth/verify-link', undefined, { path, sig }),
  setMenuLayout: (layout: 'top' | 'side') => request<{ ok: boolean; menu_layout: 'top' | 'side' }>('POST', '/profile/menu', undefined, { layout }),
  getProfile: () => request<{ user: PortalUser }>('GET', '/profile'),
  updateProfile: (body: {
    full_name: string;
    email: string;
    phone?: string;
    bio?: string;
    house_id?: number | null;
    address?: string;
    entrance?: number | null;
    apartment?: number | null;
    district?: string;
    notify_email?: boolean;
    current_password?: string;
  }) => request<{ ok: boolean; user: PortalUser }>('POST', '/profile', undefined, body),
  updateProfilePassword: (body: { current_password: string; new_password: string }) =>
    request<Ok>('POST', '/profile/password', undefined, body),
  housesDirectory: (q = '', limit = 50) =>
    request<HouseDirectoryItem[]>('GET', '/portal/houses-directory', { q, limit }),
  myComplaints: () =>
    request<{ items: PortalComplaint[]; domain_email: string }>('GET', '/portal/my-complaints'),
  submitComplaint: (body: {
    text: string;
    house_id?: number | null;
    raw_address?: string;
    entrance?: number | null;
    apartment?: number | null;
    phone?: string;
    topic?: string;
  }) => request<PortalComplaint>('POST', '/portal/complaints', undefined, body),
  myEmails: () => request<{ items: PortalEmail[]; domain_email: string }>('GET', '/portal/my-emails'),
  workerComplaints: (q: { status?: string; topic?: string; district?: string; search?: string } = {}) =>
    request<{
      items: PortalComplaint[];
      counts: { total: number; new: number; in_progress: number; resolved: number };
      worker: PortalUser;
    }>('GET', '/worker/complaints', { ...q }),
  workerTakeComplaint: (complaintId: number, workerId?: number) =>
    request<PortalComplaint>('POST', `/worker/complaints/${complaintId}/take`, undefined, {
      worker_id: workerId ?? null,
    }),
  workerResolveComplaint: (complaintId: number, resolutionNote: string) =>
    request<PortalComplaint>('POST', `/worker/complaints/${complaintId}/resolve`, undefined, {
      resolution_note: resolutionNote,
    }),
  workerReassignComplaint: (complaintId: number, body: { worker_id: number; reason?: string }) =>
    request<PortalComplaint>('POST', `/worker/complaints/${complaintId}/reassign`, undefined, body),
  adminUsers: (role = '') => request<{ items: PortalUser[] }>('GET', '/admin/users', { role }),
  adminCreateUser: (body: {
    email: string;
    password: string;
    full_name: string;
    role: UserRole;
    phone?: string;
    district?: string;
    house_id?: number | null;
  }) => request<PortalUser>('POST', '/admin/users', undefined, body),
  adminUpdateUserRole: (userId: number, role: UserRole, active = true, blockReason = '') =>
    request<PortalUser>('POST', `/admin/users/${userId}/role`, undefined, {
      role,
      active,
      block_reason: blockReason,
    }),
  adminSetTerritories: (userId: number, territories: string[]) =>
    request<PortalUser>('POST', `/admin/users/${userId}/territories`, undefined, { territories }),
  authOptions: (): Promise<{ citizen_intake: boolean; demo: boolean }> =>
    import.meta.env.VITE_MOCK === '1'
      ? Promise.resolve({ citizen_intake: true, demo: true })
      : request<{ citizen_intake: boolean; demo: boolean }>('GET', '/auth/options').catch(() => ({ citizen_intake: false, demo: false })),
  adminGetSmtp: () => request<SmtpConfig>('GET', '/admin/smtp'),
  adminSaveSmtp: (body: {
    smtp_from: string;
    smtp_host: string;
    smtp_port: number;
    smtp_user: string;
    smtp_password?: string;
    smtp_security: string;
  }) => request<Ok>('POST', '/admin/smtp', undefined, body),

  // --- Спека 2: контроль ответов ведомств ---
  answersCases: (params?: {
    kind?: CaseKind;
    agency?: string;
    municipality?: string;
    group?: string;
    org_id?: string;
    no_serial?: boolean;
    limit?: number;
    offset?: number;
  }) => request<AnswersCasesPage>('GET', '/real/answers/cases', params),
  answersFilters: () => request<AnswersFilters>('GET', '/real/answers/filters'),
  answersSummary: (params?: {
    date_from?: string;
    date_to?: string;
    agency?: string;
    group?: string;
    channel?: string;
  }) => request<AnswersSummaryData>('GET', '/real/answers/summary', params),
  answersAppeals: (params?: {
    outcome?: AnswerOutcome;
    agency?: string;
    group?: string;
    q?: string;
    limit?: number;
    offset?: number;
  }) => request<AnswersPage>('GET', '/real/answers/appeals', params),
  answersProof: () => request<AnswersProofData>('GET', '/real/answers/proof'),
};
