import { useCallback, useEffect, useState } from 'react';
import { call, errorText } from './tasks/api';
import { BigButton, ConfirmDialog, LoadingLine, Mark, Notice, dayWords } from './tasks/kit';
import './integrations.css';

interface Source {
  code: string;
  name: string;
  full: string;
  has_key: boolean;
  key_issued_at: string | null;
  enabled: boolean;
  received: number;
  last_at: string | null;
}

interface Overview {
  sources: Source[];
  batch_max: number;
  fields: { key: string; title: string; required: boolean; also_accepted: string[] }[];
}

function example(code: string): string {
  return [
    `curl -X POST ${window.location.origin}/api/integrations/${code}/appeals \\`,
    '  -H "X-Api-Key: ВАШ_КЛЮЧ" -H "Content-Type: application/json" \\',
    '  -d \'{"external_id": "123", "text": "Нет отопления", "address": "ул. Мира, д. 5"}\'',
  ].join('\n');
}

export default function Integrations() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [copied, setCopied] = useState<string | null>(null);
  const [ask, setAsk] = useState<Source | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await call<Overview>('GET', '/admin/integrations'));
      setError(null);
    } catch (e) {
      setError(errorText(e));
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  function updateSource(code: string, patch: Partial<Source>) {
    setData((current) => current && ({ ...current, sources: current.sources.map((s) => s.code === code ? { ...s, ...patch } : s) }));
  }

  async function issue(source: Source) {
    setError(null);
    setBusy(source.code);
    try {
      const { key } = await call<{ key: string }>('POST', `/admin/integrations/${source.code}/key`);
      setKeys((current) => ({ ...current, [source.code]: key }));
      setCopied(null);
      updateSource(source.code, { has_key: true, enabled: true });
      setAsk(null);
      await load();
    } finally {
      setBusy(null);
    }
  }

  async function toggle(source: Source) {
    setBusy(source.code);
    setError(null);
    try {
      const { enabled } = await call<{ enabled: boolean }>('POST', `/admin/integrations/${source.code}/enabled`, undefined, { on: !source.enabled });
      updateSource(source.code, { enabled });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  async function copy(code: string) {
    try {
      await navigator.clipboard.writeText(keys[code]);
      setCopied(code);
    } catch {
      setError('Не удалось скопировать ключ. Его можно выделить в поле и скопировать вручную.');
      setCopied(null);
    }
  }

  function hide(code: string) {
    setKeys(({ [code]: _removed, ...remaining }) => remaining);
    if (copied === code) setCopied(null);
  }

  return (
    <div className="integration-desk">
      {error && (
        <Notice kind="error" onClose={data ? () => setError(null) : undefined}
          action={!data && <BigButton onClick={() => void load()}>Повторить</BigButton>}>
          {error}
        </Notice>
      )}
      {!data && !error && <LoadingLine>Загружаем источники…</LoadingLine>}
      {data && (
        <>
          <div className="integration-grid">
            {data.sources.map((source) => (
              <section key={source.code} className="integration-sheet" aria-label={source.name}>
                <header className="integration-heading">
                  <h2>{source.name}</h2>
                  {source.enabled ? <Mark tone="ok">Принимаем</Mark> : source.has_key ? <Mark tone="warn">Выключен</Mark> : <Mark>Не подключён</Mark>}
                </header>
                {source.full !== source.name && <p className="integration-muted">{source.full}</p>}
                <dl className="integration-facts">
                  <div><dt>Принято обращений</dt><dd>{source.received}</dd></div>
                  {source.last_at && <div><dt>Последнее обращение</dt><dd>{dayWords(source.last_at.slice(0, 10), true)}</dd></div>}
                  <div><dt>Ключ</dt><dd>{source.key_issued_at ? dayWords(source.key_issued_at.slice(0, 10), true) : 'Не выпущен'}</dd></div>
                </dl>

                {keys[source.code] && (
                  <div className="integration-key">
                    <label htmlFor={`key-${source.code}`}>Ключ для «{source.name}»</label>
                    <p>Сохраните ключ. После закрытия он больше не откроется.</p>
                    <input id={`key-${source.code}`} readOnly value={keys[source.code]} onFocus={(event) => event.currentTarget.select()} />
                    <div className="integration-actions">
                      <BigButton variant="primary" onClick={() => void copy(source.code)}>Скопировать ключ</BigButton>
                      <BigButton onClick={() => hide(source.code)}>Скрыть ключ</BigButton>
                      {copied === source.code && <span role="status">Ключ скопирован</span>}
                    </div>
                  </div>
                )}

                <div className="integration-actions">
                  <BigButton variant={source.has_key ? 'secondary' : 'primary'} disabled={busy !== null}
                    onClick={() => {
                      if (source.has_key) setAsk(source);
                      else void issue(source).catch((e) => setError(errorText(e)));
                    }}>
                    {source.has_key ? 'Выпустить новый ключ' : 'Выпустить ключ и включить'}
                  </BigButton>
                  {source.has_key && (
                    <BigButton disabled={busy !== null} onClick={() => void toggle(source)}>
                      {source.enabled ? 'Выключить приём' : 'Включить приём'}
                    </BigButton>
                  )}
                </div>
                <details className="integration-docs">
                  <summary>Пример запроса</summary>
                  <pre>{example(source.code)}</pre>
                  <p>До {data.batch_max} обращений в одном запросе через <code>{'{"items": [...]}'}</code>.</p>
                  <p>Статус обращения можно проверить по <code>GET /api/integrations/{source.code}/appeals/номер</code>.</p>
                </details>
              </section>
            ))}
          </div>
          <details className="integration-sheet integration-schema">
            <summary>Какие поля принимаем</summary>
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Поле</th><th>Название в запросе</th><th>Другие названия</th></tr></thead>
                <tbody>
                  {data.fields.map((field) => (
                    <tr key={field.key}>
                      <td>{field.title}{field.required && <Mark tone="warn">Обязательно</Mark>}</td>
                      <td><code>{field.key}</code></td>
                      <td>{field.also_accepted.filter((name) => name !== field.key).slice(0, 8).join(', ') || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p>Полная схема доступна по <code>GET /api/integrations/schema</code>.</p>
          </details>
        </>
      )}
      {ask && (
        <ConfirmDialog title={`Выпустить новый ключ для «${ask.name}»?`} confirmLabel="Выпустить новый ключ" danger onConfirm={() => issue(ask)} onCancel={() => setAsk(null)}>
          <p>Старый ключ сразу перестанет работать. Источник будет включён, а для отправки обращений понадобится новый ключ.</p>
        </ConfirmDialog>
      )}
    </div>
  );
}
