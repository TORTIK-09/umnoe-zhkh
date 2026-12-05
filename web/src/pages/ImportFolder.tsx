// Спека 5, пункт 9б: «Настройки системы → Загрузка заявок» — папка входящих файлов и журнал загрузок.
import { useEffect, useState } from 'react';
import { useApi } from '../state';
import { errorText } from './tasks/api';
import { BigButton, LoadingLine, Notice } from './tasks/kit';
import { spec5Api } from './tasks/spec5Api';

function when(at: string): string {
  const d = new Date(at);
  return Number.isNaN(d.getTime()) ? at : d.toLocaleString('ru-RU', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' });
}

export default function ImportFolder() {
  const folder = useApi(() => spec5Api.folder(), []);
  const log = useApi(() => spec5Api.importLog(), []);
  const [path, setPath] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null);
  const f = folder.data;
  useEffect(() => {
    if (f) setPath(f.path);
  }, [f?.path]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (enabled: boolean) => {
    setBusy(true);
    setMsg(null);
    try {
      await spec5Api.setFolder(path, enabled);
      setMsg({ kind: 'ok', text: enabled ? 'Слежение включено. Файлы, которые уже лежали в папке, не тронуты — загружаются только новые.' : 'Слежение выключено.' });
      folder.reload();
    } catch (e) {
      setMsg({ kind: 'error', text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <section className="tk-section">
        <h2 className="tk-section-title">Папка входящих файлов</h2>
        <p className="tk-line">
          Положите в папку файл Excel (.xlsx) или JSON (.json) — система сама загрузит из него заявки. Загруженный файл удаляется; файл, который не удалось разобрать,
          переносится в подпапку <b>_errors</b> вместе с описанием причины.
        </p>
        {!f ? (
          folder.error ? <Notice kind="error" action={<BigButton onClick={folder.reload}>Повторить</BigButton>}>{folder.error}</Notice> : <LoadingLine>Загружаем настройку…</LoadingLine>
        ) : (
          <>
            <div className="tk-field">
              <label htmlFor="import-folder">Путь к папке на сервере</label>
              <input id="import-folder" type="text" value={path} maxLength={500} onChange={(e) => setPath(e.target.value)} />
              <div className="tk-field-note">
                Обычно это <b className="tk-path">{f.default_path}</b>. Корень диска, папку программы и системные папки выбрать нельзя: из папки удаляются обработанные файлы.
              </div>
            </div>
            <p className="tk-line">
              Сейчас слежение <b>{f.enabled ? 'включено' : 'выключено'}</b>
              {f.enabled && f.watch_since ? ` с ${when(f.watch_since)}` : ''}.{f.enabled && f.waiting > 0 ? ` Ждут загрузки: ${f.waiting}.` : ''}
              {f.enabled && !f.exists ? ' Папки сейчас нет на диске — проверьте путь.' : ''}
            </p>
            {f.last_error && <Notice kind="error" lead="Последний файл не разобран. ">{f.last_error}</Notice>}
            {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
            <div className="tk-select-bar">
              <BigButton variant="primary" disabled={busy || !path.trim()} onClick={() => void save(true)}>
                {f.enabled ? 'Сохранить папку' : 'Включить слежение'}
              </BigButton>
              {f.enabled && <BigButton disabled={busy} onClick={() => void save(false)}>Выключить слежение</BigButton>}
            </div>
          </>
        )}
      </section>

      <section className="tk-section">
        <h2 className="tk-section-title">Журнал загрузок</h2>
        <p className="tk-line">Загрузки кнопкой «Загрузить заявки из файла» (вкладка «На рассмотрении») и из папки.</p>
        {!log.data ? (
          log.error ? <Notice kind="error" action={<BigButton onClick={log.reload}>Повторить</BigButton>}>{log.error}</Notice> : <LoadingLine>Загружаем журнал…</LoadingLine>
        ) : log.data.items.length ? (
          <div className="tk-table-wrap">
            <table className="tk-table">
              <thead>
                <tr>
                  <th>Когда</th>
                  <th>Файл</th>
                  <th>Откуда</th>
                  <th>Создано</th>
                  <th>Повторы</th>
                  <th>С ошибкой</th>
                </tr>
              </thead>
              <tbody>
                {log.data.items.map((x) => (
                  <tr key={x.import_id}>
                    <td>{when(x.at)}</td>
                    <td>{x.file_name}</td>
                    <td>
                      {x.origin_name}
                      {x.actor ? `, ${x.actor}` : ''}
                    </td>
                    <td>{x.created}</td>
                    <td>{x.duplicates}</td>
                    <td title={x.note ?? undefined}>{x.errors}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="tk-line">Загрузок пока не было.</p>
        )}
      </section>
    </>
  );
}
