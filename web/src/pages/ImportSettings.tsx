// Настройка папки загрузки заявок (спека 5, пункт 9б). Только для главного админа.
import { useEffect, useRef, useState } from 'react';
import { call, errorText } from './tasks/api';
import { importApi } from './tasks/importApi';
import { BigButton, Hint, LoadingLine, Mark, Notice } from './tasks/kit';

interface InboxStatus {
  path: string;
  enabled: boolean;
  watch_since: string | null;
  pending_files: number;
  last_error: string | null;
}

interface StatusResponse {
  ok: boolean;
  path: string;
  enabled: boolean;
  watch_since: string | null;
  pending_files: number;
  last_error: string | null;
}

interface SetPathResponse {
  ok: boolean;
  path: string;
  enabled: boolean;
  watch_since: string | null;
  pending_files: number;
  last_error: string | null;
}

const CARD = { padding: 18, marginTop: 14, borderRadius: 12, border: '1px solid var(--border, #c9c9c9)', fontSize: 16 } as const;

export default function ImportSettings({ embedded = false }: { embedded?: boolean }) {
  const wrap = embedded ? 'tk-page-narrow tk-embedded' : 'page tk tk-page tk-page-narrow';
  const [status, setStatus] = useState<InboxStatus | null>(null);
  const [path, setPath] = useState('');
  const [enabled, setEnabled] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const stepsBox = useRef<HTMLElement>(null);

  useEffect(() => {
    loadStatus();
  }, []);

  const loadStatus = async () => {
    try {
      const res = await importApi.folderStatus();
      setStatus(res);
      setPath(res.path);
      setEnabled(res.enabled);
    } catch (e) {
      setError(errorText(e));
    }
  };

  const handleSetPath = async () => {
    if (!path.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await importApi.folderSetPath(path.trim());
      setStatus(res);
      setSaved(`Папка изменена на: ${res.path}`);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const handleToggle = async (nextEnabled: boolean) => {
    setBusy(true);
    setError(null);
    try {
      const res = await importApi.folderToggle(nextEnabled);
      setStatus(res);
      setEnabled(res.enabled);
      setSaved(res.enabled ? 'Слежение за папкой включено.' : 'Слежение за папкой выключено.');
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  if (!status && !error) {
    return (
      <div className={wrap}>
        {!embedded && <h1>Загрузка заявок</h1>}
        <LoadingLine>Загружаем настройки…</LoadingLine>
      </div>
    );
  }

  return (
    <div className={wrap}>
      {!embedded && <h1>Загрузка заявок</h1>}
      <Hint
        id="import-settings"
        lines={[
          'Здесь настраивается автоматическая загрузка заявок из папки «входящие».',
          'Система следит за появлением файлов .xlsx и .json, читает их и создаёт заявки.',
          'Файлы, которые уже были в папке до включения, не трогаются — берутся только новые.',
          'Непонятные файлы переносятся в подпапку _errors/ с описанием причины.',
          'Журнал всех загрузок — на вкладке «История загрузок» (кнопка ниже).',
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

      {status && (
        <>
          <section style={CARD}>
            <h2 style={{ marginTop: 0 }}>Папка входящих</h2>
            <p style={{ fontSize: 17 }}>
              Текущая папка: <b>{status.path || 'не задана'}</b>.
            </p>
            {status.watch_since && (
              <p>
                Слежение активно с: <b>{status.watch_since}</b> (файлы, появившиеся раньше, не читаются).
              </p>
            )}
            {status.last_error && (
              <p role="alert" style={{ color: 'var(--alert, #c00)' }}>
                Последняя ошибка: {status.last_error}
              </p>
            )}

            <div style={{ marginTop: 14 }}>
              <label htmlFor="import-path" style={{ display: 'block', fontWeight: 600, marginBottom: 6 }}>
                Путь к папке
              </label>
              <input
                id="import-path"
                type="text"
                value={path}
                onChange={(e) => setPath(e.target.value)}
                placeholder="/data/kaliningrad/inbox"
                style={{ width: '100%', fontSize: 17, padding: '10px 12px', minHeight: 44 }}
              />
              <span style={{ display: 'block', marginTop: 6, fontSize: 15, color: 'var(--ink-2)' }}>
                Абсолютный путь к папке. Корень диска, домашнюю папку и папку проекта выбрать нельзя.
                По умолчанию: <code>data/&lt;город&gt;/inbox</code>.
              </span>
            </div>

            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 16 }}>
              <BigButton variant="primary" onClick={handleSetPath} disabled={busy || !path.trim() || path === status.path}>
                Сохранить папку
              </BigButton>
              {path && path !== status.path && <span style={{ alignSelf: 'center' }}>Папка изменится после сохранения.</span>}
            </div>
          </section>

          <section style={{ ...CARD, scrollMarginTop: 80 }} ref={stepsBox}>
            <h2 style={{ marginTop: 0 }}>Слежение за папкой (watchdog)</h2>
            <p>Библиотека <code>watchdog</code> получает события файловой системы (inotify в Linux). Для сетевых папок, где событий нет, — страховочный просмотр раз в минуту.</p>

            <div style={{ display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap', marginTop: 12 }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer', fontSize: 17 }}>
                <input
                  type="checkbox"
                  checked={status.enabled}
                  onChange={(e) => handleToggle(e.target.checked)}
                  disabled={busy}
                />
                <span style={{ fontWeight: 600 }}>{status.enabled ? 'Включено' : 'Выключено'}</span>
              </label>
              {status.pending_files > 0 && (
                <Mark tone="warn">
                  В очереди на обработку: {status.pending_files} файл(ов)
                </Mark>
              )}
            </div>

            {status.last_error && (
              <p role="alert" style={{ marginTop: 12, color: 'var(--alert, #c00)' }}>
                Последняя ошибка watchdog: {status.last_error}
              </p>
            )}
          </section>

          <section style={CARD}>
            <h2 style={{ marginTop: 0 }}>История загрузок</h2>
            <p>Журнал всех загрузок (кнопка, папка, API) с деталями: файл, когда, источник, создано, пропущено, ошибки.</p>
            <div style={{ marginTop: 12 }}>
              <BigButton onClick={() => window.open('/admin/import-log', '_blank')}>
                Открыть журнал загрузок
              </BigButton>
            </div>
          </section>
        </>
      )}
    </div>
  );
}