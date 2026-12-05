// Спека 4, часть 4 «Нагрузка»: запросы вкладки администратора. Сервер — api/real_load.py.
import { call } from './api';
import type { Task, TaskClass } from './api';

/** Строка инспектора в обзоре загрузки. */
export interface InspectorLoad {
  user_id: number;
  name: string;
  /** норма: сколько условных единиц работы в день */
  capacity: number;
  absent: boolean;
  /** отсутствие со сроком; active — идёт ли оно сегодня (может быть назначено на будущее) */
  away: { kind: AbsenceKind; kind_name: string; from: string; until: string; reason: string; active: boolean } | null;
  /** вся открытая работа в условных единицах */
  points: number;
  /** на сколько рабочих дней этой работы */
  days: number;
  tasks: number;
  by_class: Record<TaskClass, number>;
  in_work: number;
  /** заявок «Неизвестно»: день выезда прошёл без отметки итога */
  unknown: number;
  pinned: number;
  burning: number;
  overdue: number;
  cant: number;
  today_points: number;
  overloaded: boolean;
  /** сколько заявок система может перенести сама */
  movable: number;
  done_week: number;
  done_week_points: number;
  done_month: number;
  done_month_points: number;
  /** районы большого города, за которыми закреплён инспектор (необязательно) */
  districts: string[];
  /** закреплённые муниципалитеты; пусто — вся область */
  territories: string[];
}

/** Заявка с именем инспектора и пометкой, может ли система перенести её сама. */
export interface LoadTask extends Task {
  assignee: string | null;
  assignee_id: number | null;
  movable: boolean;
  pinned: boolean;
}

export interface Visits {
  on_time: number;
  late: number;
  waiting: number;
  /** доля выездов в срок, от 0 до 1; null — судить пока не по чему */
  share: number | null;
  avg_wait_days: number | null;
  target_days: number;
  period_days: number;
}

export interface HistoryDay {
  date: string;
  points_open: number;
  points_done: number;
}

export type SignalKind = 'unknown' | 'cant' | 'burning' | 'overdue';

export interface LoadResponse {
  today: string;
  demo: boolean;
  inspectors: InspectorLoad[];
  signals: Record<SignalKind, LoadTask[]>;
  signal_counts: Record<SignalKind, number>;
  visits: Visits;
  history: HistoryDay[];
  /** выравниваем, когда разница загрузки больше этого числа дней */
  gap_limit: number;
}

export interface RebalanceMove {
  task_id: number;
  from_name: string;
  to_name: string;
  points: number;
}
export interface RebalanceResult {
  moved: number;
  moves: RebalanceMove[];
  gap_before: number;
  gap_after: number;
}

export type AbsenceKind = 'valid' | 'sick';

export interface AbsenceResult {
  kind: AbsenceKind;
  kind_name: string;
  from: string;
  until: string;
  active: boolean;
  /** отменённые выезды, пришедшиеся на дни отсутствия */
  cancelled: { task_id: number; address: string | null; date: string; repeat: boolean }[];
  /** сколько открытых заявок остаётся за инспектором */
  left: number;
  /** сколько других инспекторов на месте */
  others: number;
}

export interface InspectorChange {
  capacity: number;
  absent: boolean;
  /** сколько заявок разошлось по другим инспекторам */
  moved: number;
  /** номера заявок, которые остались у инспектора */
  left: number[];
  districts: string[];
}

const BASE = '/real/tasks';

export const loadApi = {
  load: () => call<LoadResponse>('GET', `${BASE}/load`, { history_days: 30 }),
  inspectorTasks: (userId: number) => call<{ items: LoadTask[] }>('GET', `${BASE}/load/inspector/${userId}`),
  /** `to: null` — «пусть система выберет сама». Причина обязательна. */
  reassign: (ids: number[], to: number | null, reason: string) =>
    call<{ moved: number; skipped: number; limit: number; full: { task_id: number; address: string | null; date: string; name: string }[] }>('POST', `${BASE}/reassign`, undefined, { ids, to, reason }),
  rebalance: (dryRun: boolean) => call<RebalanceResult>('POST', `${BASE}/rebalance`, undefined, { dry_run: dryRun }),
  inspector: (userId: number, body: { capacity?: number; absent?: boolean; districts?: string[] }) =>
    call<InspectorChange>('POST', `/real/inspectors/${userId}`, undefined, body),
  absence: (userId: number, body: { kind: AbsenceKind; date_from: string; date_until: string; reason: string; dry_run?: boolean }) =>
    call<AbsenceResult>('POST', `/real/inspectors/${userId}/absence`, undefined, body),
  /** Только главный администратор и только в режиме показа. */
  flood: (n: number) => call<{ created: number; in_scope: number }>('POST', `${BASE}/demo/flood`, undefined, { n }),
};
