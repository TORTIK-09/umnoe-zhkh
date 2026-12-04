// Детерминированный вымышленный город для режима VITE_MOCK=1.
// Никакой случайности времени выполнения: всё выводится из целочисленного хеша.
import type { Scope, Status } from '../api';

export const DAYS = 540;
const START = Date.UTC(2025, 4, 1);
export const CITY = 'Калининград';

export function dateOf(i: number): string {
  return new Date(START + i * 86400000).toISOString().slice(0, 10);
}
/** Индекс дня или null, если дата вне диапазона; пустая дата — последний день. */
export function idxOf(d: unknown): number | null {
  if (d === undefined || d === null || d === '') return DAYS - 1;
  const t = Date.parse(`${String(d)}T00:00:00Z`);
  if (Number.isNaN(t)) return null;
  const i = Math.round((t - START) / 86400000);
  return i < 0 || i >= DAYS ? null : i;
}

export function h01(...n: number[]): number {
  let x = 0x9e3779b9;
  for (const v of n) {
    x = Math.imul(x ^ (v | 0), 0x85ebca6b);
    x ^= x >>> 13;
    x = Math.imul(x, 0xc2b2ae35);
    x ^= x >>> 16;
  }
  return (x >>> 0) / 4294967296;
}
export function pick<T>(arr: readonly T[], r: number): T {
  return arr[Math.min(arr.length - 1, Math.floor(r * arr.length))];
}
const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));

// --- справочники ---------------------------------------------------------

export const TOPICS: { code: string; name: string; inspectable: boolean }[] = [
  { code: 'heating', name: 'Отопление', inspectable: true },
  { code: 'hot_water', name: 'Горячая вода', inspectable: true },
  { code: 'cold_water', name: 'Холодная вода', inspectable: true },
  { code: 'sewer', name: 'Канализация', inspectable: true },
  { code: 'roof', name: 'Кровля', inspectable: true },
  { code: 'elevator', name: 'Лифт', inspectable: true },
  { code: 'electric', name: 'Электрика', inspectable: true },
  { code: 'gas', name: 'Газ', inspectable: true },
  { code: 'entrance', name: 'Подъезд', inspectable: true },
  { code: 'yard', name: 'Двор и мусор', inspectable: true },
  { code: 'facade', name: 'Фасад и конструкции', inspectable: true },
  { code: 'pests', name: 'Вредители', inspectable: true },
  { code: 'neighbors', name: 'Шум и соседи', inspectable: false },
  { code: 'billing', name: 'Начисления', inspectable: false },
  { code: 'other', name: 'Прочее', inspectable: false },
];
export const TOPIC_NAME: Record<string, string> = Object.fromEntries(TOPICS.map((t) => [t.code, t.name]));

export const FEATURES: { code: string; label: string; w: number }[] = [
  { code: 'excess', label: 'Превышение нормы', w: 2.4 },
  { code: 'breadth', label: 'Охват квартир и подъездов', w: 1.2 },
  { code: 'recurrence', label: 'Повторяемость', w: 2.2 },
  { code: 'reopen', label: 'Возвраты после закрытия', w: 1.6 },
  { code: 'duration', label: 'Длительность', w: 0.8 },
  { code: 'trend', label: 'Ускорение', w: 0.8 },
  { code: 'severity', label: 'Тяжесть', w: 1.0 },
  { code: 'escalation', label: 'Эскалация жителей', w: 0.7 },
  { code: 'precursor', label: 'Предвестники', w: 1.0 },
];

export const CHECKLIST: Record<string, string[]> = {
  heating: [
    'Замерить температуру в квартирах по стояку и на вводе в дом',
    'Проверить акт готовности к отопительному сезону и промывку системы',
    'Осмотреть тепловой узел и запорную арматуру в подвале',
    'Запросить журнал заявок управляющей компании по отоплению за сезон',
  ],
  hot_water: [
    'Замерить температуру горячей воды в точке разбора',
    'Проверить циркуляционную линию и водоподогреватель',
    'Сверить графики отключений с фактическими',
  ],
  cold_water: [
    'Замерить давление на вводе и на верхних этажах',
    'Осмотреть разводку и стояки в подвале на свищи и хомуты',
    'Проверить работу повысительных насосов',
  ],
  sewer: [
    'Осмотреть подвал: следы подтопления, состояние лежаков и выпусков',
    'Проверить акты прочистки и периодичность',
    'Оценить санитарное состояние подвала, наличие дезинфекции',
  ],
  roof: [
    'Осмотреть кровельное покрытие, примыкания и водоприёмные воронки',
    'Осмотреть чердак и квартиры верхнего этажа на следы протечек',
    'Проверить акты весеннего и осеннего осмотров',
    'Оценить необходимость включения в план текущего или капитального ремонта',
  ],
  elevator: [
    'Проверить паспорт лифта, срок службы и акт технического освидетельствования',
    'Запросить журнал остановок и договор с обслуживающей организацией',
    'Проверить работу диспетчерской связи из кабины',
  ],
  electric: [
    'Осмотреть вводно-распределительное устройство и этажные щиты',
    'Проверить следы нагрева, оплавления и влаги в щитах',
    'Запросить протоколы замеров сопротивления изоляции',
  ],
  gas: [
    'Проверить договор и акты технического обслуживания внутридомового газового оборудования',
    'Осмотреть вентиляционные каналы и акты проверки тяги',
    'Убедиться в отсутствии запаха газа в подъездах и подвале',
  ],
  entrance: [
    'Осмотреть подъезды: освещение, остекление, состояние лестничных клеток',
    'Проверить график уборки и его фактическое исполнение',
  ],
  yard: [
    'Осмотреть контейнерную площадку и график вывоза',
    'Проверить состояние придомовой территории и освещения двора',
  ],
  facade: [
    'Осмотреть фасад, балконные плиты и козырьки на трещины и отслоения',
    'Проверить наличие ограждений опасных зон',
    'Запросить заключение о техническом состоянии конструкций',
  ],
  pests: [
    'Осмотреть подвал и мусорокамеры на следы грызунов и насекомых',
    'Проверить договор и акты дератизации и дезинсекции',
  ],
};

const DISTRICT_DEFS: { name: string; streets: [string, string, string] }[] = [
  { name: 'Центральный', streets: ['Советская', 'Садовая', 'Пушкина'] },
  { name: 'Заречный', streets: ['Речная', 'Луговая', 'Мостовая'] },
  { name: 'Северный', streets: ['Полярная', 'Лесная', 'Геологов'] },
  { name: 'Привокзальный', streets: ['Вокзальная', 'Депутатская', 'Путейская'] },
  { name: 'Южный', streets: ['Виноградная', 'Солнечная', 'Южная'] },
  { name: 'Нагорный', streets: ['Нагорная', 'Каштановая', 'Обсерваторная'] },
];
export const DISTRICTS = DISTRICT_DEFS.map((d) => d.name);

export const UKS: { uk_id: number; name: string; ratio: number; close: number; reopen: number }[] = [
  { uk_id: 1, name: 'УК «Комфорт-Сервис»', ratio: 0.74, close: 3, reopen: 0.05 },
  { uk_id: 2, name: 'УК «Наш дом»', ratio: 0.86, close: 4, reopen: 0.07 },
  { uk_id: 3, name: 'ЖЭУ-3', ratio: 0.95, close: 5, reopen: 0.09 },
  { uk_id: 4, name: 'УК «Заречье»', ratio: 1.02, close: 5, reopen: 0.1 },
  { uk_id: 5, name: 'ТСЖ «Нагорное»', ratio: 1.08, close: 6, reopen: 0.11 },
  { uk_id: 6, name: 'УК «ГородЖилСервис»', ratio: 1.19, close: 7, reopen: 0.14 },
  { uk_id: 7, name: 'УК «Привокзальная»', ratio: 1.44, close: 9, reopen: 0.22 },
  { uk_id: 8, name: 'УК «Жилстандарт»', ratio: 1.92, close: 2, reopen: 0.38 },
];

// --- город ---------------------------------------------------------------

export interface Defect {
  topic: string;
  chain: string | null;
  onset: number;
  ramp: number;
  peak: number;
  quiet: boolean;
  lag: number;
  late: number;
  fixedAt: number | null;
  level: 'house' | 'entrance';
}
export interface MHouse {
  id: number;
  address: string;
  district: string;
  di: number;
  x: number;
  y: number;
  w: number;
  h: number;
  year: number;
  series: string;
  floors: number;
  entrances: number;
  apartments: number;
  roof: string;
  elevator: boolean;
  gas: boolean;
  node: string;
  section: string;
  uk: number;
  base: number;
  zero: boolean;
  defect: Defect | null;
  burst: number | null;
  burstTopic: string;
  serial: boolean;
  bgTopic: string;
}
export interface MNet {
  net_id: number;
  kind: string;
  node: string;
  topic: string;
  start: number;
  len: number;
  houses: number[];
}

export const MAP_W = 1200;
export const MAP_H = 780;
const BW = 370;
const BH = 355;
export const districtRects = DISTRICT_DEFS.map((d, i) => ({
  name: d.name,
  x: 20 + (i % 3) * (BW + 25),
  y: 20 + Math.floor(i / 3) * (BH + 30),
  w: BW,
  h: BH,
}));
export const streets: { name: string; x1: number; y1: number; x2: number; y2: number }[] = [];
export const houses: MHouse[] = [];

const DEFECT_TOPICS = ['roof', 'sewer', 'heating', 'elevator', 'electric', 'cold_water', 'facade', 'hot_water', 'pests', 'roof', 'sewer'];
const CHAIN: Record<string, string | null> = { roof: 'electric', sewer: 'pests', cold_water: 'sewer', facade: null };
const BG_TOPICS = ['entrance', 'yard', 'elevator', 'hot_water', 'cold_water', 'heating', 'pests', 'electric', 'sewer', 'roof'];

function seriesOf(year: number, floors: number): string {
  if (year < 1965) return floors <= 5 ? '1-447' : 'индивидуальный проект';
  if (year < 1980) return floors <= 5 ? '1-464' : '1-468';
  if (year < 1995) return floors <= 9 ? '121' : '137';
  if (year < 2008) return 'П-44Т';
  return 'монолит-кирпич';
}

let HERO_ID = 0;

(function buildCity() {
  let id = 0;
  DISTRICT_DEFS.forEach((dd, di) => {
    const r = districtRects[di];
    const ys = [r.y + 62, r.y + 180, r.y + 298];
    dd.streets.forEach((s, si) => {
      streets.push({ name: `ул. ${s}`, x1: r.x + 6, y1: ys[si], x2: r.x + r.w - 6, y2: ys[si] });
    });
    [r.x + 10 + 3 * 36 + 6.5, r.x + 10 + 6 * 36 + 19.5].forEach((vx, vi) => {
      streets.push({
        name: vi === 0 ? `пер. ${dd.streets[0].replace(/ая$/, 'ый')}` : `пр-д ${di + 1}-й`,
        x1: vx,
        y1: r.y + 8,
        x2: vx,
        y2: r.y + r.h - 8,
      });
    });
    for (let si = 0; si < 3; si++) {
      for (let row = 0; row < 2; row++) {
        for (let slot = 0; slot < 9; slot++) {
          const key = di * 1000 + si * 100 + row * 10 + slot;
          const isHero = di === 0 && si === 1 && row === 1 && slot === 4;
          if (!isHero && h01(key, 5) < 0.075) continue;
          id += 1;
          const floors = pick([5, 5, 5, 9, 9, 9, 12, 16], h01(key, 11));
          const entrances = floors === 5 ? 2 + Math.floor(h01(key, 12) * 4) : 1 + Math.floor(h01(key, 12) * 5);
          const year =
            floors === 5
              ? 1958 + Math.floor(h01(key, 13) * 28)
              : floors === 9
                ? 1972 + Math.floor(h01(key, 13) * 30)
                : 1988 + Math.floor(h01(key, 13) * 32);
          const w = 20 + Math.min(entrances, 5) * 2.4;
          const h = floors >= 12 ? 14 : floors === 9 ? 12 : 10;
          const gapX = slot >= 6 ? 26 : slot >= 3 ? 13 : 0;
          const x = r.x + 10 + slot * 36 + gapX + (32 - w) / 2;
          const y = row === 0 ? ys[si] - 9 - h : ys[si] + 9;
          const num = slot * 2 + 1 + row + si * 0;
          const corp = h01(key, 14) < 0.1 ? `, к. ${1 + Math.floor(h01(key, 15) * 2)}` : '';
          houses.push({
            id,
            address: `ул. ${dd.streets[si]}, д. ${num + Math.floor(h01(di, si, 3) * 3) * 20}${corp}`,
            district: dd.name,
            di,
            x,
            y,
            w,
            h,
            year,
            series: seriesOf(year, floors),
            floors,
            entrances,
            apartments: floors * entrances * (floors >= 12 ? 5 : 4),
            roof: year < 1975 ? pick(['скатная шиферная', 'скатная металлическая'], h01(key, 16)) : 'плоская рулонная',
            elevator: floors > 5,
            gas: year < 1996,
            node: `ТП-${di * 6 + si * 2 + (slot >= 5 ? 1 : 0) + 1}`,
            section: `ВУ-${di * 2 + (si >= 2 ? 1 : 0) + 1}`,
            uk: 0,
            base: Math.pow(h01(key, 21), 2.2) * 15,
            zero: h01(key, 22) < 0.13,
            defect: null,
            burst: null,
            burstTopic: pick(['hot_water', 'cold_water', 'electric', 'heating', 'elevator'], h01(key, 31)),
            serial: false,
            bgTopic: pick(BG_TOPICS, h01(key, 23)),
          });
          const hs = houses[houses.length - 1];
          // УК привязана к району с примесью; «Жилстандарт» и «Привокзальная» — слабые.
          const ukPool = [
            [0, 1, 2, 5],
            [3, 3, 1, 5],
            [2, 5, 0, 7],
            [6, 6, 6, 2],
            [7, 7, 1, 4],
            [4, 4, 0, 7],
          ][di];
          hs.uk = pick(ukPool, h01(key, 24));
          if (isHero) {
            HERO_ID = id;
            Object.assign(hs, { floors: 5, entrances: 4, apartments: 80, year: 1968, series: '1-464', roof: 'плоская рулонная', elevator: false, gas: true, zero: false, uk: 7, w: 29.6, h: 10, base: 4 });
            hs.x = r.x + 10 + slot * 36 + gapX + (32 - hs.w) / 2;
            hs.defect = { topic: 'roof', chain: 'electric', onset: 52, ramp: 46, peak: 88, quiet: true, lag: 118, late: 26, fixedAt: null, level: 'house' };
            continue;
          }
          const weakUk = hs.uk >= 6;
          if (!hs.zero && h01(key, 41) < (weakUk ? 0.2 : 0.085)) {
            const topic = pick(DEFECT_TOPICS, h01(key, 42));
            const quiet = h01(key, 43) < 0.6;
            const onset = 12 + Math.floor(Math.pow(h01(key, 44), 1.5) * 470);
            hs.defect = {
              topic: topic === 'elevator' && !hs.elevator ? 'roof' : topic,
              chain: CHAIN[topic] ?? null,
              onset,
              ramp: 28 + Math.floor(h01(key, 45) * 55),
              peak: 56 + h01(key, 46) * 40,
              quiet,
              lag: quiet ? 70 + Math.floor(h01(key, 47) * 90) : 25 + Math.floor(h01(key, 47) * 40),
              late: quiet ? 3 + h01(key, 48) * 6 : 9 + h01(key, 48) * 12,
              fixedAt: h01(key, 49) < 0.22 ? onset + 90 + Math.floor(h01(key, 50) * 80) : null,
              level: h01(key, 51) < 0.3 ? 'entrance' : 'house',
            };
          } else if (!hs.zero && h01(key, 61) < 0.05) {
            hs.burst = 30 + Math.floor(h01(key, 62) * 480);
          } else if (!hs.zero && h01(key, 71) < 0.022) {
            hs.serial = true;
          }
        }
      }
    }
  });
  // магистрали между районами
  streets.push({ name: 'пр. Победы', x1: 402.5, y1: 8, x2: 402.5, y2: MAP_H - 8 });
  streets.push({ name: 'пр. Строителей', x1: 797.5, y1: 8, x2: 797.5, y2: MAP_H - 8 });
  streets.push({ name: 'наб. реки Новой', x1: 8, y1: 390, x2: MAP_W - 8, y2: 390 });
})();

export const heroId = HERO_ID;
export const houseById = new Map<number, MHouse>(houses.map((h) => [h.id, h]));

// --- сетевые аварии ------------------------------------------------------

const NET_DEFS: { node: string; topic: string; start: number; len: number }[] = [
  { node: 'ТП-9', topic: 'heating', start: 172, len: 4 },
  { node: 'ТП-22', topic: 'hot_water', start: 205, len: 3 },
  { node: 'ТП-4', topic: 'heating', start: 262, len: 5 },
  { node: 'ТП-27', topic: 'cold_water', start: 331, len: 3 },
  { node: 'ТП-16', topic: 'hot_water', start: 421, len: 4 },
  { node: 'ТП-33', topic: 'heating', start: 498, len: 4 },
  { node: 'ТП-3', topic: 'heating', start: 531, len: 6 },
];
export const nets: MNet[] = NET_DEFS.map((n, i) => ({
  net_id: i + 1,
  kind: n.topic === 'cold_water' ? 'water' : 'heat',
  node: n.node,
  topic: n.topic,
  start: n.start,
  len: n.len,
  houses: houses.filter((h) => h.node === n.node && !h.zero).map((h) => h.id),
})).filter((n) => n.houses.length >= 3);
const netsOfHouse = new Map<number, MNet[]>();
for (const n of nets) for (const id of n.houses) netsOfHouse.set(id, [...(netsOfHouse.get(id) ?? []), n]);
export const NET_VISIBLE_DAYS = 21;
export function activeNet(h: MHouse, t: number): MNet | null {
  for (const n of netsOfHouse.get(h.id) ?? []) {
    // дома подключаются к сетевому инциденту по мере поступления обращений
    if (t >= n.start && t <= n.start + n.len + NET_VISIBLE_DAYS) return n;
  }
  return null;
}

// --- риск и подсчёт жалоб ------------------------------------------------

function defectVal(d: Defect, t: number): number {
  if (t < d.onset) return 0;
  const prog = Math.min(1, (t - d.onset) / d.ramp);
  let v = d.peak * (1 - Math.pow(1 - prog, 2.2));
  if (d.fixedAt !== null && t > d.fixedAt) v *= Math.exp(-(t - d.fixedAt) / 22);
  return v;
}
function smoothNoise(a: number, t: number, period: number): number {
  const k = Math.floor(t / period);
  const f = (t % period) / period;
  const u = f * f * (3 - 2 * f);
  return h01(a, k) * (1 - u) + h01(a, k + 1) * u - 0.5;
}

export function riskAt(h: MHouse, t: number, fixed: boolean): number {
  if (h.zero) return 0;
  let v = h.base + smoothNoise(h.id * 7 + 1, t, 9) * 5;
  if (h.defect) v += defectVal(h.defect, t) * (fixed ? 0.84 + h01(h.id, 91) * 0.1 : 1);
  if (h.burst !== null && t >= h.burst) v += (fixed ? 44 : 13) * Math.exp(-(t - h.burst) / (fixed ? 12 : 7));
  if (h.serial) v += fixed ? 16 : 5;
  const n = activeNet(h, t);
  if (n) v += (fixed ? 14 : 6) * Math.exp(-Math.max(0, t - n.start - n.len) / 8);
  if (fixed) v += smoothNoise(h.id * 13 + 5, t, 6) * 7;
  return Math.round(clamp(v, 0, 99) * 10) / 10;
}

function seasonal(t: number): number {
  const m = new Date(START + t * 86400000).getUTCMonth();
  return m === 9 || m === 10 ? 1.7 : m === 11 || m <= 1 ? 1.3 : m === 3 ? 1.25 : 1;
}
export function countAt(h: MHouse, t: number): number {
  if (h.zero) return 0;
  let c = (h.apartments / 100) * (1.3 + h01(h.id, 33) * 2.3) * seasonal(t);
  c += smoothNoise(h.id * 3 + 2, t, 11) * 2.4;
  const d = h.defect;
  if (d && t >= d.onset) {
    const live = d.fixedAt !== null && t > d.fixedAt ? Math.exp(-(t - d.fixedAt) / 25) : 1;
    c += (d.quiet ? 1.6 : 3) * Math.min(1, (t - d.onset) / d.ramp) * live;
    if (t >= d.onset + d.lag) c += d.late * Math.min(1, (t - d.onset - d.lag) / 14) * live;
  }
  if (h.burst !== null && t >= h.burst && t < h.burst + 30) c += 24 + h01(h.id, 34) * 16;
  if (h.serial) c += 9 + smoothNoise(h.id, t, 15) * 3;
  const n = activeNet(h, t);
  if (n && t < n.start + 30) c += 5 + h01(h.id, n.net_id) * 5;
  return Math.max(0, Math.round(c));
}

export function statusOf(risk: number): Status {
  const p = risk / 100;
  return p < 0.2 ? 'норма' : p < 0.45 ? 'наблюдение' : p < 0.7 ? 'риск' : 'системная';
}

export interface DaySnap {
  risk: Float32Array;
  count: Int16Array;
  rank: Int16Array;
  brank: Int16Array;
  order: number[];
}
const snapCache = new Map<string, DaySnap>();
export function snap(t: number, fixed: boolean): DaySnap {
  const key = `${t}|${fixed ? 1 : 0}`;
  const hit = snapCache.get(key);
  if (hit) return hit;
  const n = houses.length;
  const risk = new Float32Array(n);
  const count = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    risk[i] = riskAt(houses[i], t, fixed);
    count[i] = countAt(houses[i], t);
  }
  const order = Array.from({ length: n }, (_, i) => i).sort((a, b) => risk[b] - risk[a] || a - b);
  const border = Array.from({ length: n }, (_, i) => i).sort((a, b) => count[b] - count[a] || a - b);
  const rank = new Int16Array(n);
  const brank = new Int16Array(n);
  order.forEach((hi, r) => (rank[hi] = r + 1));
  border.forEach((hi, r) => (brank[hi] = r + 1));
  const s = { risk, count, rank, brank, order };
  if (snapCache.size > 1300) snapCache.clear();
  snapCache.set(key, s);
  return s;
}

export const K = 20;
export const THRESHOLD = 10;
let flagged: { dom: Int16Array; top: Int16Array; thr: Int16Array } | null = null;
/** Первый день, когда дом «замечен» каждым подходом (−1 — никогда). */
export function firstFlagged() {
  if (flagged) return flagged;
  const n = houses.length;
  const dom = new Int16Array(n).fill(-1);
  const top = new Int16Array(n).fill(-1);
  const thr = new Int16Array(n).fill(-1);
  for (let t = 0; t < DAYS; t++) {
    const s = snap(t, false);
    for (let i = 0; i < n; i++) {
      if (dom[i] < 0 && s.rank[i] <= K && s.risk[i] >= 45) dom[i] = t;
      if (top[i] < 0 && s.brank[i] <= K && s.count[i] > 0) top[i] = t;
      if (thr[i] < 0 && s.count[i] >= THRESHOLD) thr[i] = t;
    }
  }
  flagged = { dom, top, thr };
  return flagged;
}

// --- инциденты -----------------------------------------------------------

export interface MIncident {
  incident_id: number;
  house_id: number;
  topic: string;
  start: number;
  end: number;
  appeals: number;
  voices: number;
  apartments: number;
  entrances: number[];
  scope: Scope;
  reopened: boolean;
  closed: number | null;
  net: number | null;
}
const incCache = new Map<number, MIncident[]>();
function entrSubset(h: MHouse, k: number, seed: number): number[] {
  const all = Array.from({ length: h.entrances }, (_, i) => i + 1);
  const out: number[] = [];
  let i = 0;
  while (out.length < Math.min(k, all.length) && i < 40) {
    const e = pick(all, h01(h.id, seed, i++));
    if (!out.includes(e)) out.push(e);
  }
  return out.sort((a, b) => a - b);
}
export function incidentsOf(h: MHouse): MIncident[] {
  const hit = incCache.get(h.id);
  if (hit) return hit;
  const out: MIncident[] = [];
  const add = (p: Omit<MIncident, 'incident_id' | 'house_id'>) =>
    out.push({ ...p, incident_id: h.id * 100 + out.length + 1, house_id: h.id });
  if (!h.zero) {
    const d = h.defect;
    if (d) {
      let t = d.onset;
      let i = 0;
      const stop = d.fixedAt ?? DAYS;
      while (t < stop && i < 40) {
        const prog = Math.min(1, (t - d.onset) / d.ramp);
        const len = 2 + Math.floor(h01(h.id, 201, i) * 9);
        const loud = !d.quiet || t > d.onset + d.lag;
        const appeals = loud ? 3 + Math.floor(h01(h.id, 202, i) * 7) : 1 + Math.floor(h01(h.id, 202, i) * 2.6);
        const ent = d.level === 'entrance' ? 1 : Math.max(1, Math.round(prog * h.entrances * (0.5 + h01(h.id, 203, i) * 0.5)));
        const reopened = i > 0 && h01(h.id, 204, i) < 0.42;
        const topic = d.chain && t > d.onset + 64 && h01(h.id, 205, i) < 0.4 ? d.chain : d.topic;
        add({
          topic,
          start: t,
          end: t + len,
          appeals,
          voices: Math.max(1, appeals - Math.floor(h01(h.id, 206, i) * 2)),
          apartments: Math.max(1, Math.min(appeals, 1 + Math.round(prog * appeals))),
          entrances: entrSubset(h, ent, 300 + i),
          scope: i === 0 && d.quiet ? 'apartment' : d.level,
          reopened,
          closed: t + len + 1 + Math.floor(h01(h.id, 207, i) * 5),
          net: null,
        });
        t += len + Math.round((26 - 14 * prog) * (0.6 + h01(h.id, 208, i) * 0.9));
        i++;
      }
    }
    const nBg = Math.floor(h01(h.id, 210) * 4.2);
    for (let i = 0; i < nBg; i++) {
      const start = Math.floor(h01(h.id, 211, i) * (DAYS - 10));
      const appeals = 1 + Math.floor(h01(h.id, 212, i) * 2.2);
      add({
        topic: i === 0 ? h.bgTopic : pick(BG_TOPICS, h01(h.id, 213, i)),
        start,
        end: start + Math.floor(h01(h.id, 214, i) * 4),
        appeals,
        voices: 1,
        apartments: 1,
        entrances: entrSubset(h, 1, 320 + i),
        scope: h01(h.id, 215, i) < 0.6 ? 'apartment' : 'entrance',
        reopened: false,
        closed: start + 3 + Math.floor(h01(h.id, 216, i) * 6),
        net: null,
      });
    }
    if (h.burst !== null) {
      const appeals = 24 + Math.floor(h01(h.id, 34) * 16);
      add({
        topic: h.burstTopic === 'elevator' && !h.elevator ? 'electric' : h.burstTopic,
        start: h.burst,
        end: h.burst + 2,
        appeals,
        voices: appeals - 4,
        apartments: appeals - 6,
        entrances: entrSubset(h, h.entrances, 330),
        scope: 'house',
        reopened: false,
        closed: h.burst + 3,
        net: null,
      });
    }
    if (h.serial) {
      for (let t = 8 + Math.floor(h01(h.id, 220) * 20), i = 0; t < DAYS; t += 24 + Math.floor(h01(h.id, 221, i) * 14), i++) {
        add({
          topic: i % 3 === 2 ? 'entrance' : h.bgTopic,
          start: t,
          end: t + 6,
          appeals: 5 + Math.floor(h01(h.id, 222, i) * 5),
          voices: 1,
          apartments: 1,
          entrances: [1],
          scope: 'apartment',
          reopened: false,
          closed: t + 9,
          net: null,
        });
      }
    }
    for (const n of netsOfHouse.get(h.id) ?? []) {
      const lagIn = Math.floor(h01(h.id, n.net_id, 230) * 2);
      const appeals = 3 + Math.floor(h01(h.id, n.net_id) * 6);
      add({
        topic: n.topic,
        start: n.start + lagIn,
        end: n.start + n.len,
        appeals,
        voices: appeals,
        apartments: appeals,
        entrances: entrSubset(h, h.entrances, 340),
        scope: 'network',
        reopened: false,
        closed: n.start + n.len + 1,
        net: n.net_id,
      });
    }
  }
  out.sort((a, b) => a.start - b.start);
  incCache.set(h.id, out);
  return out;
}

/** Сводка по паре «дом × тема» на день t — из тех же инцидентов, что видны в ленте. */
export function pairStats(h: MHouse, topic: string, t: number) {
  const list = incidentsOf(h).filter((i) => i.topic === topic && i.start <= t);
  const in90 = list.filter((i) => i.start > t - 90);
  const in365 = list.filter((i) => i.start > t - 365);
  const ents = new Set<number>();
  in90.forEach((i) => i.entrances.forEach((e) => ents.add(e)));
  const open = [...list].reverse().find((i) => i.closed === null || i.closed > t);
  return {
    n90: in90.length,
    n365: in365.length,
    reopens: in90.filter((i) => i.reopened).length,
    entrances: ents.size,
    apartments: in90.reduce((a, i) => a + i.apartments, 0),
    appeals: in90.reduce((a, i) => a + i.appeals, 0),
    openDays: open ? t - open.start : 0,
    expected: Math.max(0.2, Math.round((h.apartments / 100) * 0.45 * 10) / 10),
    lastScope: (list[list.length - 1]?.scope ?? 'house') as Scope,
  };
}

function plural(n: number, one: string, few: string, many: string): string {
  const a = Math.abs(n) % 100;
  const b = a % 10;
  if (a > 10 && a < 20) return many;
  if (b > 1 && b < 5) return few;
  if (b === 1) return one;
  return many;
}
const ru = (v: number) => String(v).replace('.', ',');

export function topTopicOf(h: MHouse, t: number): string | null {
  if (h.zero) return null;
  const d = h.defect;
  if (d && t >= d.onset) return d.topic;
  const n = activeNet(h, t);
  if (n) return n.topic;
  if (h.burst !== null && t >= h.burst && t < h.burst + 40) return h.burstTopic === 'elevator' && !h.elevator ? 'electric' : h.burstTopic;
  const last = [...incidentsOf(h)].reverse().find((i) => i.start <= t);
  return last ? last.topic : null;
}
export function scopeOf(h: MHouse, t: number): Scope {
  const d = h.defect;
  if (d && t >= d.onset + 10) return d.level;
  if (activeNet(h, t)) return 'network';
  if (h.serial) return 'apartment';
  if (h.burst !== null && t >= h.burst && t < h.burst + 40) return 'house';
  const last = [...incidentsOf(h)].reverse().find((i) => i.start <= t);
  return last ? last.scope : 'apartment';
}
export function reasonsOf(h: MHouse, t: number): string[] {
  if (h.zero) return ['Обращений по дому не поступало'];
  const d = h.defect;
  const out: string[] = [];
  if (d && t >= d.onset) {
    const s = pairStats(h, d.topic, t);
    const tn = TOPIC_NAME[d.topic].toLowerCase();
    if (d.fixedAt !== null && t > d.fixedAt + 20) out.push(`После ремонта новых инцидентов по теме «${tn}» нет ${t - d.fixedAt} дн. — риск снижается`);
    if (s.n90 > 0) out.push(`${s.n90} ${plural(s.n90, 'отдельный инцидент', 'отдельных инцидента', 'отдельных инцидентов')} за 90 дней при норме ${ru(s.expected)}`);
    if (s.reopens > 0) out.push(`${s.reopens} ${plural(s.reopens, 'возврат', 'возврата', 'возвратов')} после закрытия заявки управляющей компанией`);
    if (s.entrances > 1) out.push(`Жалуются из ${s.entrances} ${plural(s.entrances, 'подъезда', 'подъездов', 'подъездов')} из ${h.entrances}`);
    if (d.chain && t > d.onset + 40) out.push(`Предвестник: после темы «${tn}» в городе в 3,4 раза чаще следует «${TOPIC_NAME[d.chain].toLowerCase()}»`);
    if (s.openDays > 6) out.push(`Проблема не решается ${s.openDays} ${plural(s.openDays, 'день', 'дня', 'дней')}`);
    if (out.length < 2) out.push('Частота растёт последние недели, хотя обращений пока мало');
    return out.slice(0, 3);
  }
  const n = activeNet(h, t);
  if (n) {
    return [
      `Сетевая авария на узле ${n.node}: одновременно ${n.houses.length} ${plural(n.houses.length, 'дом', 'дома', 'домов')} — причина не в доме`,
      'Риск дома не завышается: инцидент адресуется ресурсоснабжающей организации',
    ];
  }
  if (h.burst !== null && t >= h.burst && t < h.burst + 40) {
    const inc = incidentsOf(h).find((i) => i.start === h.burst && i.appeals > 20);
    return [
      `Разовая авария: ${inc?.appeals ?? 30} обращений за два дня — это один инцидент, устранён`,
      'Повторов и возвратов нет',
    ];
  }
  if (h.serial) return ['Все обращения поступают из одной квартиры — один заявитель', 'Охват дома не подтверждается'];
  return ['Частота обращений в пределах нормы для дома такого размера и возраста'];
}

// --- тексты обращений ----------------------------------------------------

type Phrase = [string, string[]];
const BANK: Record<string, Phrase[]> = {
  heating: [
    ['батареи совсем холодные, в квартире 16 градусов', ['батаре', 'холодн']],
    ['нет отопления, стояк не греет', ['отоплен', 'стояк', 'греет']],
    ['радиаторы еле тёплые, дома мёрзнем', ['радиатор', 'мёрзн', 'тёпл']],
    ['отопление так и не дали, хотя сезон уже начался', ['отоплен']],
  ],
  hot_water: [
    ['нет горячей воды', ['горяч', 'вод']],
    ['из горячего крана течёт еле тёплая вода', ['горяч', 'кран', 'тёпл']],
    ['горячая вода ржавая и с запахом', ['горяч', 'ржав']],
    ['кипятка нет, сливаем по десять минут', ['кипятк', 'слива']],
  ],
  cold_water: [
    ['нет холодной воды', ['холодн', 'вод']],
    ['напор воды очень слабый, до верхних этажей не доходит', ['напор', 'вод']],
    ['из крана идёт мутная вода с запахом', ['кран', 'мутн', 'вод']],
    ['течёт труба водоснабжения, на полу лужа', ['труб', 'течёт', 'водоснабжен']],
  ],
  sewer: [
    ['в подвале стоит канализация, запах на весь подъезд', ['канализац', 'подвал', 'запах']],
    ['засор стояка, стоки поднимаются в ванной', ['засор', 'стояк', 'сток']],
    ['подвал затоплен нечистотами', ['затопл', 'нечистот', 'подвал']],
    ['воняет канализацией, прочистку обещают и не делают', ['канализац', 'воня', 'прочистк']],
  ],
  roof: [
    ['течёт крыша, на потолке мокрое пятно', ['течёт', 'крыш', 'потолк']],
    ['после дождя с потолка капает, кровля дырявая', ['капает', 'кровл', 'потолк']],
    ['протечка с чердака, заливает верхний этаж', ['протечк', 'чердак', 'залива']],
    ['на потолке плесень, крышу латали, а она снова протекает', ['плесен', 'крыш', 'протека']],
  ],
  elevator: [
    ['лифт не работает', ['лифт']],
    ['лифт застрял с людьми между этажами', ['лифт', 'застр']],
    ['лифт дёргается и гремит, страшно заходить', ['лифт', 'дёрга', 'грем']],
    ['двери лифта не закрываются', ['лифт', 'двер']],
  ],
  electric: [
    ['в щитке искрит и пахнет горелой проводкой', ['щитк', 'искр', 'проводк']],
    ['постоянно выбивает автоматы, свет моргает', ['выбива', 'автомат', 'свет']],
    ['нет света в квартирах по всему стояку', ['свет', 'стояк']],
    ['замыкание в этажном щите, оплавились провода', ['замыкан', 'щит', 'провод']],
  ],
  gas: [
    ['в подъезде пахнет газом', ['газ', 'пахн']],
    ['газовая колонка гаснет, тяги нет', ['газов', 'колонк', 'тяг']],
  ],
  entrance: [
    ['в подъезде не горит свет, лампочки не меняют', ['подъезд', 'лампочк', 'свет']],
    ['подъезд не убирают, грязь на лестнице', ['подъезд', 'убира', 'гряз']],
    ['разбито окно на лестничной клетке', ['окн', 'лестничн']],
    ['входная дверь не закрывается, доводчик сломан', ['двер', 'доводчик']],
  ],
  yard: [
    ['мусор не вывозят, контейнеры переполнены', ['мусор', 'контейнер', 'вывоз']],
    ['двор не чистят, сплошной лёд', ['двор', 'лёд', 'чист']],
    ['во дворе не работает освещение', ['двор', 'освещен']],
  ],
  facade: [
    ['от балконной плиты откалываются куски бетона', ['балкон', 'плит', 'бетон']],
    ['по стене дома пошла трещина', ['трещин', 'стен']],
    ['штукатурка с фасада падает на тротуар', ['штукатурк', 'фасад', 'пада']],
    ['козырёк над подъездом провис и крошится', ['козырёк', 'крош']],
  ],
  pests: [
    ['в подвале крысы, бегают по подъезду', ['крыс', 'подвал']],
    ['тараканы лезут из мусоропровода', ['таракан', 'мусоропровод']],
    ['в подвале блохи и комары', ['блох', 'комар', 'подвал']],
  ],
  neighbors: [
    ['соседи сверху шумят по ночам, музыка до утра', ['сосед', 'шум', 'музык']],
    ['сосед делает ремонт в выходные, сверлит с утра', ['сосед', 'ремонт', 'сверл']],
  ],
  billing: [
    ['в квитанции начислили лишнее за отопление, прошу перерасчёт', ['квитанц', 'начисл', 'перерасчёт']],
    ['почему вырос тариф на содержание жилья', ['тариф']],
  ],
  other: [
    ['спасибо мастеру, всё сделали быстро', ['спасибо']],
    ['подскажите часы приёма паспортного стола', ['подскаж']],
  ],
};
const DANGER: Record<string, string> = {
  roof: 'Вода идёт прямо на проводку, боимся замыкания.',
  electric: 'Может начаться пожар.',
  gas: 'Боимся взрыва.',
  facade: 'Кусок может упасть на людей.',
  elevator: 'Кто-нибудь покалечится.',
  sewer: 'Это антисанитария, дышать нечем.',
  heating: 'На улице мороз, трубы перемёрзнут.',
};
const PLACES: [string, string][] = [
  ['в подвале', 'подвал'],
  ['на чердаке', 'чердак'],
  ['на пятом этаже', 'этаж'],
  ['во втором подъезде', 'подъезд'],
  ['в первом подъезде', 'подъезд'],
  ['на лестничной клетке', 'подъезд'],
];
const FIO = ['Иванова Н. П.', 'Кузнецов А. В.', 'Смирнова Т. И.', 'Петров С. Н.', 'Соколова Е. А.', 'Морозов Д. К.', 'Волкова О. Г.', 'Лебедев И. М.'];
export const CHANNELS = ['portal', 'dispatch', 'email', 'social', 'uk_journal'];

export interface MAppeal {
  day: number;
  minute: number;
  channel: string;
  text: string;
  raw_address: string | null;
  house_id: number | null;
  addr_conf: number;
  topics: { topic: string; conf: number }[];
  terms: { term: string; topic: string }[];
  facts: { duration_days: number | null; place: string | null; repeat: boolean; danger: boolean; vulnerable: boolean; escalation: boolean; blames_uk: boolean };
  incident_id: number | null;
  dupIdx: number | null;
  relevant: boolean;
  key: number;
}

function cap(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}
function rawAddress(h: MHouse, r: number): string {
  const m = /^ул\. (\S+), д\. (\d+)(?:, к\. (\d+))?$/.exec(h.address);
  if (!m) return h.address;
  const [, st, num, k] = m;
  const v = Math.floor(r * 5);
  if (v === 0) return h.address;
  if (v === 1) return `${st} ${num}${k ? `/${k}` : ''}`;
  if (v === 2) return `ул ${st} д${num}${k ? ` корп ${k}` : ''}`;
  if (v === 3) return `${st.toLowerCase()}, дом ${num}${k ? `, корпус ${k}` : ''}`;
  return `г. ${CITY}, улица ${st}, ${num}${k ? `к${k}` : ''}`;
}

function buildAppeal(h: MHouse, inc: MIncident, j: number): MAppeal {
  const s = inc.incident_id * 37 + j;
  const channel = pick(['portal', 'portal', 'dispatch', 'dispatch', 'email', 'social', 'uk_journal'], h01(s, 1));
  const bank = BANK[inc.topic] ?? BANK.other;
  const [ph, terms] = pick(bank, h01(s, 2));
  const day = Math.min(DAYS - 1, inc.start + Math.floor(h01(s, 3) * (inc.end - inc.start + 1)));
  const facts: MAppeal['facts'] = { duration_days: null, place: null, repeat: false, danger: false, vulnerable: false, escalation: false, blames_uk: false };
  const parts: string[] = [];
  let main = ph;
  if (h01(s, 4) < 0.45) {
    const [pt, pcode] = pick(PLACES, h01(s, 5));
    if (!main.includes('подвал') && !main.includes('чердак') && !main.includes('подъезд')) {
      main = `${main} ${pt}`;
      facts.place = pcode;
    }
  }
  if (h01(s, 6) < 0.5) {
    const dd = 2 + Math.floor(h01(s, 7) * 12);
    facts.duration_days = dd;
    main = `уже ${dd} ${plural(dd, 'день', 'дня', 'дней')} ${main}`;
  }
  parts.push(`${cap(main)}.`);
  if (inc.reopened && h01(s, 8) < 0.75) {
    facts.repeat = true;
    parts.push(pick(['Уже писали, заявку закрыли, а ничего не сделано.', 'Обращаюсь повторно, в прошлый раз просто отписались.', 'Это третье обращение за месяц.'], h01(s, 9)));
  }
  if (DANGER[inc.topic] && h01(s, 10) < 0.3) {
    facts.danger = true;
    parts.push(DANGER[inc.topic]);
  }
  if (h01(s, 11) < 0.16) {
    facts.vulnerable = true;
    parts.push(pick(['В квартире маленькие дети.', 'Здесь живут пожилые люди, им тяжело.', 'У нас в семье инвалид.'], h01(s, 12)));
  }
  if (h01(s, 13) < (inc.reopened ? 0.4 : 0.12)) {
    facts.blames_uk = true;
    parts.push(pick(['Управляющая компания бездействует.', 'УК на звонки не отвечает.', 'В управляющей компании только обещают.'], h01(s, 14)));
  }
  if (h01(s, 15) < (inc.reopened ? 0.3 : 0.07)) {
    facts.escalation = true;
    parts.push(pick(['Если не примете меры, буду писать в прокуратуру.', 'Будем жаловаться губернатору и в СМИ.', 'Дальше только суд.'], h01(s, 16)));
  }
  let text = parts.join(' ');
  const raw = rawAddress(h, h01(s, 17));
  if (channel === 'portal') text = `Здравствуйте. ${text} Прошу принять меры.`;
  else if (channel === 'dispatch') text = `Заявка от жильца: ${text.charAt(0).toLowerCase()}${text.slice(1)}`;
  else if (channel === 'email') text = `Добрый день! Пишу вам по адресу ${raw}. ${text} Прошу разобраться и дать письменный ответ.\n\nС уважением, ${pick(FIO, h01(s, 18))}`;
  else if (channel === 'social') text = `${text.toLowerCase().replace(/\.$/, '')}!!! ${pick(['сколько можно', 'когда это кончится', 'кто-нибудь вообще работает?', 'ну и дела'], h01(s, 19))}`;
  else text = `Кв. ${1 + Math.floor(h01(s, 20) * h.apartments)}: ${text}`;
  const conf = Math.round((0.62 + h01(s, 21) * 0.36) * 100) / 100;
  const topics = [{ topic: inc.topic, conf: h01(s, 22) < 0.07 ? Math.round((0.3 + h01(s, 23) * 0.14) * 100) / 100 : conf }];
  if (h01(s, 24) < 0.1) {
    const extra = pick(['entrance', 'yard', 'billing'], h01(s, 25));
    if (extra !== inc.topic) topics.push({ topic: extra, conf: Math.round((0.36 + h01(s, 26) * 0.2) * 100) / 100 });
  }
  const social = channel === 'social';
  const lowAddr = social && h01(s, 27) < 0.5;
  return {
    day,
    minute: Math.floor(h01(s, 28) * 1440),
    channel,
    text,
    raw_address: social && h01(s, 29) < 0.35 ? pick(['наш дом', 'двор на ' + raw.split(',')[0]], h01(s, 30)) : raw,
    house_id: h.id,
    addr_conf: lowAddr ? Math.round((0.5 + h01(s, 31) * 0.24) * 100) / 100 : Math.round((0.86 + h01(s, 31) * 0.14) * 100) / 100,
    topics,
    terms: terms.map((t) => ({ term: t, topic: inc.topic })),
    facts,
    incident_id: inc.incident_id,
    dupIdx: null,
    relevant: true,
    key: s,
  };
}

const LOOSE: { text: string; topic: string; conf: number; terms: string[]; raw: string | null; relevant: boolean }[] = [
  { text: '!!!', topic: 'other', conf: 0.08, terms: [], raw: null, relevant: false },
  { text: 'аааа сколько можно уже', topic: 'other', conf: 0.12, terms: [], raw: null, relevant: false },
  { text: 'Соседи сверху шумят по ночам, музыка до утра, участковый не приезжает.', topic: 'neighbors', conf: 0.88, terms: ['сосед', 'шум', 'музык'], raw: 'Лесная 14', relevant: false },
  { text: 'В квитанции начислили лишнее за отопление, прошу сделать перерасчёт.', topic: 'billing', conf: 0.81, terms: ['квитанц', 'начисл', 'перерасчёт'], raw: 'ул. Южная, д. 6', relevant: false },
  { text: 'Спасибо слесарю Николаю, всё починил за час!', topic: 'other', conf: 0.52, terms: ['спасибо'], raw: 'Садовая 3', relevant: false },
  { text: 'у нас во дворе опять всё перекопали и бросили, пройти нельзя', topic: 'yard', conf: 0.41, terms: ['двор'], raw: 'где-то на Мостовой', relevant: true },
  { text: 'Течёт крыша, заливает квартиру. Адрес: Комсомольская, 12.', topic: 'roof', conf: 0.9, terms: ['течёт', 'крыш', 'залива'], raw: 'Комсомольская, 12', relevant: true },
  { text: 'https://vk.example/wall-88123_4410', topic: 'other', conf: 0.05, terms: [], raw: null, relevant: false },
  { text: 'Новый домофон не открывает дверь по ключу, приложение пишет «устройство не в сети».', topic: 'other', conf: 0.31, terms: ['домофон'], raw: 'ул. Виноградная, д. 5', relevant: true },
  { text: 'Умный домофон завис, трубка в квартире молчит, курьеры не могут попасть в подъезд.', topic: 'entrance', conf: 0.38, terms: ['домофон', 'подъезд'], raw: 'Солнечная 9', relevant: true },
  { text: 'В подъезде заряжают электросамокаты от общей розетки, провода через всю площадку.', topic: 'other', conf: 0.29, terms: ['электросамокат', 'розетк'], raw: 'Каштановая 11', relevant: true },
  { text: 'холодно в квартире и ещё лифт гремит и вообще всё плохо', topic: 'heating', conf: 0.43, terms: ['холодн', 'лифт'], raw: 'нагорная', relevant: true },
];

let allAppeals: MAppeal[] | null = null;
const byHouse = new Map<number, number[]>();
export function appealsAll(): MAppeal[] {
  if (allAppeals) return allAppeals;
  const out: MAppeal[] = [];
  for (const h of houses) {
    for (const inc of incidentsOf(h)) {
      for (let j = 0; j < inc.appeals; j++) out.push(buildAppeal(h, inc, j));
    }
  }
  // обращения без уверенного адреса, не-ЖКХ и мусор
  for (let i = 0; i < 260; i++) {
    const l = pick(LOOSE, h01(i, 401));
    const withHouse = l.raw !== null && h01(i, 402) < 0.3;
    const hs = pick(houses, h01(i, 403));
    out.push({
      day: Math.floor(h01(i, 404) * DAYS),
      minute: Math.floor(h01(i, 405) * 1440),
      channel: pick(['social', 'social', 'email', 'portal', 'dispatch'], h01(i, 406)),
      text: l.text,
      raw_address: withHouse ? rawAddress(hs, h01(i, 407)) : l.raw,
      house_id: withHouse ? hs.id : null,
      addr_conf: withHouse ? Math.round((0.8 + h01(i, 408) * 0.2) * 100) / 100 : l.raw ? Math.round((0.2 + h01(i, 408) * 0.4) * 100) / 100 : 0,
      topics: [{ topic: l.topic, conf: l.conf }],
      terms: l.terms.map((t) => ({ term: t, topic: l.topic })),
      facts: { duration_days: null, place: null, repeat: false, danger: false, vulnerable: false, escalation: false, blames_uk: false },
      incident_id: null,
      dupIdx: null,
      relevant: l.relevant,
      key: 900000 + i,
    });
  }
  out.sort((a, b) => a.day - b.day || a.minute - b.minute || a.key - b.key);
  // дубликаты: один человек пишет в несколько каналов
  const lastOfInc = new Map<number, number>();
  out.forEach((a, i) => {
    if (a.incident_id !== null) {
      const prev = lastOfInc.get(a.incident_id);
      if (prev !== undefined && h01(a.key, 409) < 0.12 && out[prev].channel !== a.channel) a.dupIdx = prev;
      lastOfInc.set(a.incident_id, i);
    }
    if (a.house_id !== null) {
      const l = byHouse.get(a.house_id);
      if (l) l.push(i);
      else byHouse.set(a.house_id, [i]);
    }
  });
  allAppeals = out;
  return out;
}
export function appealIdxOfHouse(id: number): number[] {
  appealsAll();
  return byHouse.get(id) ?? [];
}
