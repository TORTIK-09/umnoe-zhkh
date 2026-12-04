// Настройка подключения к нейросети. Только для главного админа.
// Нейросеть — отдельная служба: на этом компьютере (если он достаточно мощный) или на другом.
import { useEffect, useRef, useState } from 'react';
import { call, errorText } from './tasks/api';
import { BigButton, Hint, LoadingLine, Mark, Notice } from './tasks/kit';

type Mode = 'off' | 'local' | 'remote';

interface AiState {
  mode: Mode;
  mode_name: string;
  url: string;
  local_url: string;
  local_example: string;
  active_url: string;
  ok: boolean | null;
  model: string | null;
  device: string | null;
  error: string | null;
  env_file: string;
  machine: { cores: number; ram_gb: number | null; gpu: boolean; enough: boolean; why: string; min_ram_gb: number; min_cores: number };
  sample?: { label: string; score: number | null } | null;
}

interface Step {
  key: string;
  title: string;
  state: 'wait' | 'run' | 'ok' | 'fail' | 'skip';
  text?: string;
  advice?: string;
}

const STEPS: { key: string; title: string }[] = [
  { key: 'config', title: 'Настройка задана' },
  { key: 'host', title: 'Компьютер с нейросетью найден' },
  { key: 'port', title: 'Служба принимает подключения' },
  { key: 'health', title: 'Служба отвечает и модель загружена' },
  { key: 'classify', title: 'Пробный разбор обращения' },
];

const STEP_MARK: Record<Step['state'], string> = { wait: '○', run: '…', ok: '✓', fail: '✕', skip: '–' };
const STEP_WORD: Record<Step['state'], string> = { wait: 'ждёт очереди', run: 'проверяем…', ok: 'готово', fail: 'ошибка', skip: 'не проверялось' };

const CARD = { padding: 18, marginTop: 14, borderRadius: 12, border: '1px solid var(--border, #c9c9c9)', fontSize: 16 } as const;

const OPTIONS: { value: Mode; title: string; text: string }[] = [
  { value: 'off', title: 'Выключено', text: 'Система работает без нейросети — на словарях и правилах.' },
  { value: 'local', title: 'На этом компьютере', text: 'Служба нейросети запущена здесь же. Нужен мощный компьютер.' },
  { value: 'remote', title: 'На другом компьютере', text: 'Нейросеть стоит на мощном компьютере, этот только обращается к ней по сети.' },
];

export default function AiSettings({ embedded = false }: { embedded?: boolean }) {
  const wrap = embedded ? 'tk-page-narrow tk-embedded' : 'page tk tk-page tk-page-narrow';
  const [data, setData] = useState<AiState | null>(null);
  const [mode, setMode] = useState<Mode>('off');
  const [url, setUrl] = useState('');
  const [localUrl, setLocalUrl] = useState('');
  const [sample, setSample] = useState('Течёт крыша над пятым этажом, заливает квартиру');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [steps, setSteps] = useState<Step[] | null>(null);
  const stepsBox = useRef<HTMLElement>(null);
  const [auto, setAuto] = useState(false);

  const apply = (d: AiState) => {
    setData(d);
    setMode(d.mode);
    setUrl(d.url || '');
    setLocalUrl(d.local_url || '');
  };

  useEffect(() => {
    call<AiState>('GET', '/admin/ai')
      .then((d) => {
        apply(d);
        if (d.mode !== 'off') setAuto(true); // при открытии страницы сразу проверяем связь, без прокрутки
      })
      .catch((e) => setError(errorText(e)));
  }, []);

  const run = async (fn: () => Promise<AiState>, done?: (d: AiState) => string) => {
    setBusy(true);
    setError(null);
    setSaved(null);
    try {
      const d = await fn();
      apply({ ...d, sample: d.sample });
      if (done) setSaved(done(d));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    setSteps(null);
    if (mode !== 'off') toSteps(); // сразу подводим к разделу проверки: на небольшом экране он ниже края
    let nextMode: Mode = 'off';
    await run(
      () => call<AiState>('POST', '/admin/ai', undefined, { mode, url: url.trim(), local_url: localUrl.trim() }),
      (d) => {
        nextMode = d.mode;
        return `Настройка сохранена и записана в файл ${d.env_file}: она останется после перезапуска.`;
      },
    );
    if (nextMode !== 'off') await check(); // сразу показываем, удалось ли подключиться
  };

  // Проверка идёт по шагам, каждый шаг — отдельный запрос: человек видит, на чём именно остановилось.
  const toSteps = () => setTimeout(() => stepsBox.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50);

  const check = async (scroll = true) => {
    setBusy(true);
    setError(null);
    let list: Step[] = STEPS.map((x) => ({ ...x, state: 'wait' }));
    const put = (i: number, patch: Partial<Step>) => {
      list = list.map((x, j) => (j === i ? { ...x, ...patch } : x));
      setSteps(list);
    };
    setSteps(list);
    if (scroll) toSteps();
    let failed = false;
    for (let i = 0; i < list.length; i++) {
      if (failed) {
        put(i, { state: 'skip' });
        continue;
      }
      put(i, { state: 'run' });
      try {
        const r = await call<{ ok: boolean; text: string; advice: string }>('POST', '/admin/ai/probe', undefined, { step: list[i].key, text: sample });
        put(i, { state: r.ok ? 'ok' : 'fail', text: r.text, advice: r.advice });
        failed = !r.ok;
      } catch (e) {
        put(i, { state: 'fail', text: errorText(e), advice: 'Проверьте, что сама система «Домовой» работает, и повторите.' });
        failed = true;
      }
    }
    setBusy(false);
  };

  useEffect(() => {
    if (auto) {
      setAuto(false);
      void check(false);
    }
  }, [auto]);

  if (!data && !error) {
    return (
      <div className={wrap}>
        {!embedded && <h1>Нейросеть</h1>}
        <LoadingLine>Загружаем настройки…</LoadingLine>
      </div>
    );
  }

  const failedStep = steps?.find((x) => x.state === 'fail');
  const link = !steps ? 'none' : failedStep ? 'fail' : steps.every((x) => x.state === 'ok') ? 'ok' : 'run';
  const m = data?.machine;
  const changed = !!data && (mode !== data.mode || url.trim() !== (data.url || '') || localUrl.trim() !== (data.local_url || ''));

  return (
    <div className={wrap}>
      {!embedded && <h1>Нейросеть</h1>}
      <Hint
        id="ai-settings"
        lines={[
          'Нейросеть — отдельная служба. Она нужна не обязательно: без неё система работает на словарях и правилах.',
          'Если этот компьютер мощный, службу можно запустить прямо на нём. Если нет — укажите адрес компьютера, где она стоит.',
          'Настройку может менять только главный админ. Она записывается в файл настроек и переживает перезапуск.',
        ]}
      />

      {error && (
        <Notice kind="error" onClose={() => setError(null)}>
          {error}
        </Notice>
      )}
      {saved && (
        <Notice kind="ok" onClose={() => setSaved(null)}>
          {saved}
        </Notice>
      )}

      {data && (
        <>
          <section style={CARD}>
            <h2 style={{ marginTop: 0 }}>Сейчас</h2>
            <p style={{ fontSize: 17 }}>
              Режим: <b>{data.mode_name}</b>.{' '}
              {data.mode === 'off' ? (
                <Mark tone="info">нейросеть не используется</Mark>
              ) : link === 'ok' ? (
                <Mark tone="ok">связь есть</Mark>
              ) : link === 'fail' ? (
                <Mark tone="alert">связи нет</Mark>
              ) : link === 'run' ? (
                <Mark tone="info">проверяем связь…</Mark>
              ) : (
                <Mark tone="info">связь не проверялась</Mark>
              )}
            </p>
            {data.mode !== 'off' && (
              <p>
                Адрес службы: <b>{data.active_url || 'не указан'}</b>
              </p>
            )}
            {data.mode !== 'off' && failedStep && (
              <p role="alert">
                {failedStep.text} Система продолжает работать без нейросети. Подробности — ниже, в разделе «Проверить подключение».
              </p>
            )}
          </section>

          <section style={CARD}>
            <h2 style={{ marginTop: 0 }}>Где работает нейросеть</h2>
            <div role="radiogroup" aria-label="Где работает нейросеть" style={{ display: 'grid', gap: 10 }}>
              {OPTIONS.map((o) => (
                <label key={o.value} className={mode === o.value ? 'tk-radio-card on' : 'tk-radio-card'}>
                  <input type="radio" name="ai-mode" checked={mode === o.value} onChange={() => setMode(o.value)} />
                  <span>
                    <b>{o.title}</b>
                    <br />
                    {o.text}
                    {o.value === 'local' && m && (
                      <>
                        <br />
                        <Mark tone={m.enough ? 'ok' : 'warn'}>{m.enough ? 'этот компьютер подходит' : 'этот компьютер слабоват'}</Mark>{' '}
                        {m.ram_gb !== null ? `Память: ${m.ram_gb} ГБ, ядер: ${m.cores}` : `Ядер: ${m.cores}`}
                        {m.gpu ? ', есть видеокарта для вычислений' : ''} — {m.why}.
                      </>
                    )}
                  </span>
                </label>
              ))}
            </div>

            {mode === 'local' && (
              <p style={{ marginTop: 14 }}>
                <label htmlFor="ai-local-url" style={{ display: 'block', fontWeight: 600, marginBottom: 6 }}>
                  Адрес службы нейросети на этом компьютере
                </label>
                <input
                  id="ai-local-url"
                  type="url"
                  inputMode="url"
                  value={localUrl}
                  onChange={(e) => setLocalUrl(e.target.value)}
                  placeholder={data.local_example}
                  style={{ width: '100%', fontSize: 17, padding: '10px 12px', minHeight: 44 }}
                />
                <span style={{ display: 'block', marginTop: 6 }}>
                  Адрес и порт, на которых вы запустили службу, например {data.local_example}. Сам он не подставляется: сохранённый адрес записывается в файл настроек и действует, пока вы его не поменяете.
                </span>
              </p>
            )}

            {mode === 'remote' && (
              <p style={{ marginTop: 14 }}>
                <label htmlFor="ai-url" style={{ display: 'block', fontWeight: 600, marginBottom: 6 }}>
                  Адрес компьютера с нейросетью
                </label>
                <input
                  id="ai-url"
                  type="url"
                  inputMode="url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  placeholder="http://192.168.1.20:8100"
                  style={{ width: '100%', fontSize: 17, padding: '10px 12px', minHeight: 44 }}
                />
                <span style={{ display: 'block', marginTop: 6 }}>
                  Начинается с http:// или https://, затем имя или IP компьютера и порт. На этот адрес система будет отправлять тексты обращений — указывайте только свой компьютер.
                </span>
              </p>
            )}

            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 16 }}>
              <BigButton variant="primary" onClick={save} disabled={busy || !changed || (mode === 'remote' && !url.trim()) || (mode === 'local' && !localUrl.trim())}>
                Сохранить настройку
              </BigButton>
              {!changed && <span style={{ alignSelf: 'center' }}>Изменений нет.</span>}
            </div>
          </section>

          <section style={{ ...CARD, scrollMarginTop: 80 }} ref={stepsBox}>
            <h2 style={{ marginTop: 0 }}>Проверить подключение</h2>
            <p>Проверяется сохранённая настройка, по шагам: видно, на каком шаге остановилось и что сделать. Можно дать нейросети пробный текст обращения.</p>
            <label htmlFor="ai-sample" style={{ display: 'block', fontWeight: 600, marginBottom: 6 }}>
              Пробный текст
            </label>
            <textarea id="ai-sample" value={sample} onChange={(e) => setSample(e.target.value)} rows={3} style={{ width: '100%', fontSize: 16, padding: 10 }} />
            <div style={{ marginTop: 12 }}>
              <BigButton onClick={() => check()} disabled={busy || data.mode === 'off'}>
                {busy ? 'Проверяем…' : 'Проверить'}
              </BigButton>
              {data.mode === 'off' && <span style={{ marginLeft: 12 }}>Подключение выключено — проверять нечего.</span>}
            </div>
            {steps && (
              <ol className="tk-steps" aria-live="polite">
                {steps.map((x, i) => (
                  <li key={x.key} className={`tk-step tk-step-${x.state}`}>
                    <span className="tk-step-mark" aria-hidden="true">
                      {STEP_MARK[x.state]}
                    </span>
                    <div>
                      <b>
                        Шаг {i + 1}. {x.title}
                      </b>{' '}
                      <span className="tk-step-word">— {STEP_WORD[x.state]}</span>
                      {x.text && <div>{x.text}</div>}
                      {x.advice && (
                        <div className="tk-step-advice">
                          <b>Что сделать:</b> {x.advice}
                        </div>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
            )}
            {steps && !busy && (
              <p style={{ fontSize: 17, marginBottom: 0 }} role="status">
                {steps.every((x) => x.state === 'ok')
                  ? 'Подключение работает.'
                  : 'Подключиться не удалось. Система продолжает работать без нейросети — заявки и расчёты не пострадали.'}
              </p>
            )}
          </section>
        </>
      )}
    </div>
  );
}
