// Настройка подключения к нейросети. Только для главного админа.
// Нейросеть — отдельная служба: на этом компьютере (если он достаточно мощный) или на другом.
import { useEffect, useRef, useState } from 'react';
import { call, errorText } from './tasks/api';
import { BigButton, LoadingLine, Mark, Notice } from './tasks/kit';
import './ai-settings.css';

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

const OPTIONS: { value: Mode; title: string; text?: string }[] = [
  { value: 'off', title: 'Выключено', text: 'Использовать словари и правила.' },
  { value: 'local', title: 'На этом компьютере' },
  { value: 'remote', title: 'На другом компьютере' },
];

export default function AiSettings({ embedded = false }: { embedded?: boolean } = {}) {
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
        return 'Настройка сохранена.';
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
        const r = await call<{ ok: boolean; text: string }>('POST', '/admin/ai/probe', undefined, { step: list[i].key, text: sample });
        put(i, { state: r.ok ? 'ok' : 'fail', text: r.text });
        failed = !r.ok;
      } catch (e) {
        put(i, { state: 'fail', text: errorText(e) });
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
      <div className="page tk ai-settings">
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
    <div className="page tk ai-settings">
      {!embedded && <header className="ai-header">
        <h1>Нейросеть</h1>
      </header>}

      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      {saved && <Notice kind="ok" onClose={() => setSaved(null)}>{saved}</Notice>}

      {data && (
        <div className="ai-grid">
          <section className="ai-sheet ai-config" aria-labelledby="ai-config-heading">
            <h2 id="ai-config-heading">Режим работы</h2>
            <div className="ai-options" role="radiogroup" aria-labelledby="ai-config-heading">
              {OPTIONS.map((option) => (
                <label key={option.value} className="ai-option">
                  <input type="radio" name="ai-mode" checked={mode === option.value} onChange={() => setMode(option.value)} />
                  <span>
                    <b>{option.title}</b>
                    {option.text && <span>{option.text}</span>}
                  </span>
                </label>
              ))}
            </div>

            {mode === 'local' && (
              <div className="ai-field">
                <label htmlFor="ai-local-url">Адрес службы на этом компьютере</label>
                <input
                  id="ai-local-url"
                  type="url"
                  inputMode="url"
                  value={localUrl}
                  onChange={(e) => setLocalUrl(e.target.value)}
                />
              </div>
            )}

            {mode === 'remote' && (
              <div className="ai-field">
                <label htmlFor="ai-url">Адрес компьютера с нейросетью</label>
                <input
                  id="ai-url"
                  type="url"
                  inputMode="url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  aria-describedby="ai-remote-hint"
                />
                <p id="ai-remote-hint">На этот адрес будут отправляться тексты обращений.</p>
              </div>
            )}

            {mode === 'local' && m && (
              <details className="ai-detail">
                <summary>Возможности этого компьютера</summary>
                <p>
                  <Mark tone={m.enough ? 'ok' : 'warn'}>{m.enough ? 'Подходит для запуска' : 'Мощности может не хватить'}</Mark>
                </p>
                <p>
                  {m.ram_gb !== null && <>Память — {m.ram_gb} ГБ. </>}
                  Ядер — {m.cores}.{m.gpu && ' Есть видеокарта для вычислений.'} {m.why}
                </p>
              </details>
            )}

            <div className="ai-actions">
              <BigButton
                variant="primary"
                onClick={save}
                disabled={busy || !changed || (mode === 'remote' && !url.trim()) || (mode === 'local' && !localUrl.trim())}
              >
                Сохранить настройки
              </BigButton>
            </div>
            <details className="ai-detail">
              <summary>Где хранится настройка</summary>
              <p>Главный администратор может изменить режим. Настройка хранится в файле <code>{data.env_file}</code> и действует после перезапуска.</p>
            </details>
          </section>

          <section className="ai-sheet ai-connection" ref={stepsBox} aria-labelledby="ai-connection-heading">
            <h2 id="ai-connection-heading">Подключение</h2>
            <div className="ai-current">
              <span>Сохранённый режим</span>
              <strong>{data.mode_name}</strong>
              {data.mode !== 'off' && (
                <>
                  <span>Адрес службы</span>
                  <strong>{data.active_url || 'Не указан'}</strong>
                </>
              )}
              <span>Связь</span>
              <div>
                {data.mode === 'off' ? (
                  <Mark tone="info">Нейросеть выключена</Mark>
                ) : link === 'ok' ? (
                  <Mark tone="ok">Связь есть</Mark>
                ) : link === 'fail' ? (
                  <Mark tone="alert">Связи нет</Mark>
                ) : link === 'run' ? (
                  <Mark tone="info">Проверяем связь…</Mark>
                ) : (
                  <Mark tone="info">Связь не проверялась</Mark>
                )}
              </div>
            </div>

            {data.mode !== 'off' && failedStep && (
              <p className="ai-error-note" role="alert">{failedStep.text}</p>
            )}

            <details className="ai-detail">
              <summary>Пробный текст обращения</summary>
              <div className="ai-field">
                <textarea
                  aria-label="Пробный текст обращения"
                  value={sample}
                  onChange={(e) => setSample(e.target.value)}
                  rows={3}
                />
              </div>
            </details>
            <div className="ai-actions">
              <BigButton onClick={() => check()} disabled={busy || data.mode === 'off'}>
                {busy ? 'Проверяем…' : 'Проверить подключение'}
              </BigButton>
            </div>

            {steps && (
              <ol className="ai-steps" aria-live="polite">
                {steps.map((step) => (
                  <li key={step.key} className={`ai-step ai-step-${step.state}`}>
                    <span className="ai-step-mark" aria-hidden="true">{STEP_MARK[step.state]}</span>
                    <div>
                      <b>{step.title}</b>
                      <span className="ai-step-word">{STEP_WORD[step.state]}</span>
                      {step.text && <p>{step.text}</p>}
                    </div>
                  </li>
                ))}
              </ol>
            )}
            {steps && !busy && (
              <p className="ai-check-result" role="status">
                {steps.every((step) => step.state === 'ok')
                  ? 'Подключение работает.'
                  : 'Подключиться не удалось. Система продолжает работу по словарям и правилам.'}
              </p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
