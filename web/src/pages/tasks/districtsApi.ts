// Спека 4: справочник «улица → район» (вкладка администратора «Районы»). Сервер — api/real_districts.py.
import { call } from './api';

export interface StreetRow {
  municipality: string;
  /** ключ улицы для сервера; человеку не показываем */
  street_key: string;
  street_name: string;
  /** null — район не указан */
  district: string | null;
  /** в каких ещё районах встречается улица */
  also: string[];
  /** район поставил человек, а не открытая карта */
  manual: boolean;
  updated_at: string | null;
}

/** Какие районы есть в каких муниципалитетах. */
export type DistrictNames = Record<string, string[]>;

export interface DistrictsResponse {
  total: number;
  items: StreetRow[];
  municipalities: string[];
  districts: DistrictNames;
  /** всего улиц в справочнике */
  all: number;
  without_district: number;
}

export interface DistrictsQuery {
  municipality?: string;
  /** «-» — улицы без района */
  district?: string;
  q?: string;
  limit?: number;
  offset?: number;
}

interface Saved {
  ok: boolean;
  /** у скольких открытых заявок поменялся район */
  tasks_updated: number;
}

export const districtsApi = {
  list: (q: DistrictsQuery = {}) => call<DistrictsResponse>('GET', '/real/districts', { ...q }),
  names: () => call<{ districts: DistrictNames }>('GET', '/real/districts/names'),
  /** Добавить улицу или изменить её район. `district: null` — без района. */
  save: (municipality: string, streetName: string, district: string | null) =>
    call<Saved>('POST', '/real/districts', undefined, { municipality, street_name: streetName, district }),
  remove: (municipality: string, streetKey: string) =>
    call<Saved>('POST', '/real/districts/delete', undefined, { municipality, street_key: streetKey }),
};
