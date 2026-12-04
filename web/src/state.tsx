// Общее состояние: справочники, «машина времени», режим весов, тема.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { api } from './api';
import type { Meta, Mode } from './api';
import { addDays, clampDate, type Theme } from './lib';

export interface AppState {
  meta: Meta;
  /** Дата, по которой экраны запрашивают данные (после задержки ползунка). */
  date: string;
  /** Дата, которую сейчас показывает ползунок. */
  liveDate: string;
  setDate: (d: string, immediate?: boolean) => void;
  shift: (days: number) => void;
  mode: Mode;
  setMode: (m: Mode) => void;
  playing: boolean;
  setPlaying: (p: boolean) => void;
  speed: number;
  setSpeed: (s: number) => void;
  theme: Theme;
  toggleTheme: () => void;
  topicName: (code: string | null | undefined) => string;
}

const Ctx = createContext<AppState | null>(null);
export function useApp(): AppState {
  const v = useContext(Ctx);
  if (!v) throw new Error('AppState не инициализирован');
  return v;
}

function initialTheme(): Theme {
  const t = document.documentElement.dataset.theme;
  return t === 'dark' ? 'dark' : 'light';
}
function stored(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}
function store(key: string, value: string) {
  try {
    window.sessionStorage.setItem(key, value);
  } catch {
    /* хранилище недоступно — не критично */
  }
}

export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(initialTheme);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  useEffect(() => {
    // следуем за системной темой, пока пользователь не выбрал сам
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const onChange = (e: MediaQueryListEvent) => {
      let chosen: string | null = null;
      try {
        chosen = window.localStorage.getItem('domovoy-theme');
      } catch {
        chosen = null;
      }
      if (chosen !== 'light' && chosen !== 'dark') setTheme(e.matches ? 'dark' : 'light');
    };
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);
  const toggle = useCallback(() => {
    setTheme((t) => {
      const n: Theme = t === 'dark' ? 'light' : 'dark';
      try {
        window.localStorage.setItem('domovoy-theme', n);
      } catch {
        /* не критично */
      }
      return n;
    });
  }, []);
  return [theme, toggle];
}

const DEBOUNCE_MS = 220;
const TICK_MS = 650;

export function AppProvider({ meta, theme, toggleTheme, children }: { meta: Meta; theme: Theme; toggleTheme: () => void; children: ReactNode }) {
  const min = meta.date_min;
  const max = meta.date_max;
  const [liveDate, setLive] = useState<string>(() => {
    const s = stored('domovoy-date');
    return s && /^\d{4}-\d{2}-\d{2}$/.test(s) ? clampDate(s, min, max) : max;
  });
  const [date, setCommitted] = useState<string>(liveDate);
  const [mode, setModeRaw] = useState<Mode>(() => (stored('domovoy-mode') === 'fixed' ? 'fixed' : 'learned'));
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(7);
  const timer = useRef<number | null>(null);
  const liveRef = useRef(liveDate);
  liveRef.current = liveDate;

  const setDate = useCallback(
    (d: string, immediate = false) => {
      const v = clampDate(d, min, max);
      setLive(v);
      if (timer.current !== null) window.clearTimeout(timer.current);
      if (immediate) {
        timer.current = null;
        setCommitted(v);
      } else {
        timer.current = window.setTimeout(() => {
          timer.current = null;
          setCommitted(v);
        }, DEBOUNCE_MS);
      }
    },
    [min, max],
  );
  const shift = useCallback((days: number) => setDate(addDays(liveRef.current, days), true), [setDate]);

  useEffect(() => store('domovoy-date', date), [date]);
  useEffect(
    () => () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
    },
    [],
  );

  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(() => {
      const cur = liveRef.current;
      if (cur >= max) {
        setPlaying(false);
        return;
      }
      setDate(addDays(cur, speed), true);
    }, TICK_MS);
    return () => window.clearInterval(id);
  }, [playing, speed, max, setDate]);

  const setMode = useCallback((m: Mode) => {
    setModeRaw(m);
    store('domovoy-mode', m);
  }, []);

  const topicName = useCallback(
    (code: string | null | undefined) => {
      if (!code) return '—';
      const t = (meta.topics ?? []).find((x) => x.code === code);
      return t?.name ?? code;
    },
    [meta],
  );

  const value = useMemo<AppState>(
    () => ({ meta, date, liveDate, setDate, shift, mode, setMode, playing, setPlaying, speed, setSpeed, theme, toggleTheme, topicName }),
    [meta, date, liveDate, setDate, shift, mode, setMode, playing, speed, theme, toggleTheme, topicName],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

// --- запросы -------------------------------------------------------------

export interface Query<T> {
  data: T | undefined;
  error: string | null;
  loading: boolean;
  reload: () => void;
}

/**
 * Запрос с сохранением прошлого ответа на время загрузки (экран не мигает).
 * `resetKey` меняется, когда прошлые данные показывать уже нельзя (другой дом).
 */
export function useApi<T>(fn: () => Promise<T>, deps: unknown[], resetKey: string | number = ''): Query<T> {
  const [state, setState] = useState<{ data: T | undefined; error: string | null; loading: boolean; key: string | number }>({
    data: undefined,
    error: null,
    loading: true,
    key: resetKey,
  });
  const [nonce, setNonce] = useState(0);
  const seq = useRef(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;

  useEffect(() => {
    const my = ++seq.current;
    setState((s) => (s.key === resetKey ? { ...s, loading: true } : { data: undefined, error: null, loading: true, key: resetKey }));
    let promise: Promise<T>;
    try {
      promise = fnRef.current();
    } catch (e) {
      promise = Promise.reject(e);
    }
    promise.then(
      (data) => {
        if (seq.current === my) setState({ data, error: null, loading: false, key: resetKey });
      },
      (e: unknown) => {
        if (seq.current !== my) return;
        const msg = e instanceof Error && e.message ? e.message : 'Не удалось получить данные.';
        setState((s) => ({ ...s, error: msg, loading: false }));
      },
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce, resetKey]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const fresh = state.key === resetKey;
  return { data: fresh ? state.data : undefined, error: fresh ? state.error : null, loading: fresh ? state.loading : true, reload };
}

export function useMetaLoader(): Query<Meta> {
  return useApi(() => api.meta(), []);
}

/** Размер элемента в пикселях — графики рисуются под точную ширину. */
export function useSize<E extends HTMLElement>(): [(el: E | null) => void, number, number] {
  const [el, setEl] = useState<E | null>(null);
  const [size, setSize] = useState<[number, number]>([0, 0]);
  useEffect(() => {
    if (!el) return;
    const apply = () => {
      const r = el.getBoundingClientRect();
      setSize((s) => (Math.abs(s[0] - r.width) < 0.5 && Math.abs(s[1] - r.height) < 0.5 ? s : [r.width, r.height]));
    };
    apply();
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', apply);
      return () => window.removeEventListener('resize', apply);
    }
    const ro = new ResizeObserver(apply);
    ro.observe(el);
    return () => ro.disconnect();
  }, [el]);
  return [setEl, size[0], size[1]];
}
