// «Настройки системы → Интеграции»: внешние системы, которые отдают нам обращения (ПОС, ГИС ЖКХ, ОНФ, СЭД «Дело»).
// Здесь главный админ включает источник и выпускает для него ключ. Сам приём — api/real_intake.py.
import { useEffect, useState } from 'react';
import { call, errorText } from './tasks/api';
import { BigButton, ConfirmDialog, Hint, LoadingLine, Mark, Notice, dayWords } from './tasks/kit';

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
interface Field {
  key: string;
  title: string;
  required: boolean;
  also_accepted: string[];
}
interface Overview {
  sources: Source[];
  batch_max: number;
  fields: Field[];
}

const CARD = { padding: 18, marginTop: 14, borderRadius: 12, border: '1px solid var(--border, #c9c9c9)', fontSize: 16 } as const;
const CODE = { margin: '8px 0 0', padding: 12, borderRadius: 8, border: '1px solid var(--border, #c9c9c9)', overflowX: 'auto', fontSize: 14, whiteSpace: 'pre' } as const;

function example(code: string): string {
  return [
    `curl -X POST ${window.location.origin}/api/integrations/${code}/appeals \\`,
    `  -H "X-Api-Key: ВАШ_КЛЮЧ" -H "Content-Type: application/json" \\`,
    `  -d '{"external_id": "123", "text": "Третий день нет отопления", "address": "ул. Мира, д. 5", "registered_at": "2026-12-04"}'`,
  ].join('\n');
}

export default function Integrations() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [fresh, setFresh] = useState<{ code: string; key: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [ask, setAsk] = useState<Source | null>(null);

  const load = () =>
    call<Overview>('GET', '/admin/integrations')
      .then(setData)
      .catch((e) => setError(errorText(e)));
  useEffect(() => {
    void load();
  }, []);

  async function issue(s: Source) {
    const r = await call<{ key: string }>('POST', `/admin/integrations/${s.code}/key`);
    setFresh({ code: s.code, key: r.key });
    setCopied(false);
    setAsk(null);
    await load();
  }

  async function toggle(s: Source) {
    setBusy(true);
    setError(null);
    try {
      await call('POST', `/admin/integrations/${s.code}/enabled`, undefined, { on: !s.enabled });
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div>
      <Hint
        id="integrations"
        title="Как это работает"
        lines={[
          'Внешняя система отправляет обращение на наш адрес и подписывает запрос ключом. Обращение сразу становится заявкой «На рассмотрении».',
          'Ключ показывается один раз — сразу передайте его тем, кто настраивает подключение. Новый ключ отменяет прежний.',
          'Одно и то же обращение, присланное дважды, заявку не дублирует.',
        ]}
      />
      {error && (
        <Notice kind="error" onClose={() => setError(null)}>
          {error}
        </Notice>
      )}
      {!data && !error && <LoadingLine>Загружаем источники…</LoadingLine>}

      {data?.sources.map((s) => (
        <section key={s.code} style={CARD}>
          <h2 style={{ marginTop: 0, display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
            {s.name}
            {s.enabled ? <Mark tone="ok">принимаем</Mark> : s.has_key ? <Mark tone="warn">выключен</Mark> : <Mark tone="info">не подключён</Mark>}
          </h2>
          <p style={{ marginTop: 0 }}>{s.full}</p>
          <p>
            Принято обращений: <b>{s.received}</b>
            {s.last_at ? `, последнее — ${dayWords(s.last_at.slice(0, 10), true)}` : ''}.
            {s.key_issued_at ? ` Ключ выпущен ${dayWords(s.key_issued_at.slice(0, 10), true)}.` : ' Ключ не выпускался.'}
          </p>

          {fresh?.code === s.code && (
            <div role="status" style={{ ...CARD, marginTop: 0 }}>
              <label htmlFor={`key-${s.code}`} style={{ display: 'block', fontWeight: 600, marginBottom: 6 }}>
                Ключ для «{s.name}». Сохраните его сейчас — второй раз он не показывается
              </label>
              <input id={`key-${s.code}`} readOnly value={fresh.key} onFocus={(e) => e.currentTarget.select()} style={{ width: '100%', fontSize: 16, padding: '10px 12px', minHeight: 44 }} />
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', marginTop: 10 }}>
                <BigButton onClick={() => copy(fresh.key)}>Скопировать ключ</BigButton>
                <BigButton onClick={() => setFresh(null)}>Я сохранил, скрыть</BigButton>
                {copied && <Mark tone="ok">скопировано</Mark>}
              </div>
            </div>
          )}

          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 12 }}>
            <BigButton variant={s.has_key ? 'secondary' : 'primary'} disabled={busy} onClick={() => (s.has_key ? setAsk(s) : void issue(s).catch((e) => setError(errorText(e))))}>
              {s.has_key ? 'Выпустить новый ключ' : 'Выпустить ключ и включить'}
            </BigButton>
            {s.has_key && (
              <BigButton disabled={busy} onClick={() => toggle(s)}>
                {s.enabled ? 'Выключить приём' : 'Включить приём'}
              </BigButton>
            )}
          </div>

          <details style={{ marginTop: 14 }}>
            <summary style={{ cursor: 'pointer', fontWeight: 600, minHeight: 32 }}>Пример запроса</summary>
            <pre style={CODE}>{example(s.code)}</pre>
            <p>
              Пачкой — до {data.batch_max} обращений: {'{"items": [ … ]}'}. Узнать, что стало с обращением: GET /api/integrations/{s.code}/appeals/номер.
            </p>
          </details>
        </section>
      ))}

      {data && (
        <section style={CARD}>
          <h2 style={{ marginTop: 0 }}>Какие поля принимаем</h2>
          <p>Поле можно назвать по-своему — система узнаёт привычные названия. Лишние поля отбрасываются и не сохраняются.</p>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 15 }}>
              <thead>
                <tr>
                  <th style={{ textAlign: 'left', padding: '6px 10px 6px 0' }}>Поле</th>
                  <th style={{ textAlign: 'left', padding: '6px 10px 6px 0' }}>Название в запросе</th>
                  <th style={{ textAlign: 'left', padding: '6px 0' }}>Также узнаём</th>
                </tr>
              </thead>
              <tbody>
                {data.fields.map((f) => (
                  <tr key={f.key} style={{ borderTop: '1px solid var(--border, #c9c9c9)', verticalAlign: 'top' }}>
                    <td style={{ padding: '8px 10px 8px 0', minWidth: 150 }}>
                      {f.title}
                      {f.required && (
                        <>
                          {' '}
                          <Mark tone="warn">обязательно</Mark>
                        </>
                      )}
                    </td>
                    <td style={{ padding: '8px 10px 8px 0' }}>{f.key}</td>
                    <td style={{ padding: '8px 0', minWidth: 220 }}>{f.also_accepted.filter((n) => n !== f.key).slice(0, 8).join(', ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p>Полное описание для подключающихся: GET /api/integrations/schema.</p>
        </section>
      )}

      {ask && (
        <ConfirmDialog title={`Выпустить новый ключ для «${ask.name}»?`} confirmLabel="Выпустить новый ключ" danger onConfirm={() => issue(ask)} onCancel={() => setAsk(null)}>
          Прежний ключ сразу перестанет работать. Пока новый не передадут в «{ask.name}», обращения оттуда приходить не будут.
        </ConfirmDialog>
      )}
    </div>
  );
}
