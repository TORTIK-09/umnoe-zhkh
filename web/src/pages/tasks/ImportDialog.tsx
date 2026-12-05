// Спека 5, пункт 9б: кнопка «Загрузить заявки» — файл Excel или JSON → проверка колонок → заявки.
import { useRef, useState } from 'react';
import { errorText } from './api';
import { BigButton, Dialog, LoadingLine, Notice } from './kit';
import { fileToBase64, spec5Api } from './spec5Api';
import type { ImportMapping, ImportPreview, ImportResult } from './spec5Api';

const MAX_SIZE = 5 * 1024 * 1024;

export function ImportDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<{ name: string; b64: string } | null>(null);
  const [mapping, setMapping] = useState<ImportMapping>({});
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const look = async (f: { name: string; b64: string }, m: ImportMapping) => {
    setBusy(true);
    setError(null);
    try {
      setPreview(await spec5Api.importPreview(f.name, f.b64, Object.keys(m).length ? m : undefined));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const pick = async (f: File | undefined) => {
    if (!f) return;
    setPreview(null);
    setResult(null);
    setMapping({});
    if (f.size > MAX_SIZE) {
      setError('Файл больше 5 МБ — разделите его на части');
      return;
    }
    try {
      const next = { name: f.name, b64: await fileToBase64(f) };
      setFile(next);
      await look(next, {});
    } catch (e) {
      setError(errorText(e));
    }
  };

  const remap = (column: string, field: string) => {
    if (!file) return;
    const next = { ...mapping, [column]: field || null };
    setMapping(next);
    void look(file, next);
  };

  const run = async () => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await spec5Api.importRun(file.name, file.b64, Object.keys(mapping).length ? mapping : undefined));
      onDone();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const p = preview;
  return (
    <Dialog
      title="Загрузить заявки из файла"
      onClose={onClose}
      wide
      footer={
        result ? (
          <BigButton variant="primary" onClick={onClose}>Готово</BigButton>
        ) : (
          <>
            <BigButton variant="primary" disabled={busy || !p?.can_import} onClick={() => void run()}>
              {p?.can_import ? `Загрузить — ${p.ok}` : 'Загрузить'}
            </BigButton>
            <BigButton onClick={onClose}>Отмена</BigButton>
          </>
        )
      }
    >
      {result ? (
        <>
          <Notice kind="ok" lead="Файл загружен. ">
            Создано заявок: <b>{result.created}</b>. Пропущено как повтор: <b>{result.duplicates}</b>. С ошибкой: <b>{result.errors}</b>.
          </Notice>
          {result.created > 0 && <p className="tk-line">Новые заявки — во вкладке «На рассмотрении», письма по ним подготовлены.</p>}
          <Problems items={result.problems} />
        </>
      ) : (
        <>
          <p className="tk-line">
            Подойдёт файл Excel (.xlsx) или JSON (.json), до 5 МБ и 5000 строк. Обязательны текст обращения и адрес. Колонки, которым не нашлось
            поля, в систему не попадают.
          </p>
          <input ref={input} type="file" accept=".xlsx,.json" hidden onChange={(e) => void pick(e.target.files?.[0])} />
          <div className="tk-select-bar">
            <BigButton variant={file ? 'secondary' : 'primary'} disabled={busy} onClick={() => input.current?.click()} data-autofocus>
              {file ? 'Выбрать другой файл' : 'Выбрать файл'}
            </BigButton>
            {file && <span className="tk-soft">{file.name}</span>}
          </div>
          {error && <Notice kind="error">{error}</Notice>}
          {busy && !p && <LoadingLine>Читаем файл…</LoadingLine>}
          {p && (
            <>
              <p className="tk-summary">
                Строк в файле — <b>{p.total}</b>. Годится — <b>{p.ok}</b>, не годится — <b>{p.bad}</b>.
                {p.missing.length > 0 && <> Не найдены обязательные колонки: <b>{p.missing.join(', ').toLowerCase()}</b> — укажите их ниже.</>}
              </p>
              <h3 className="tk-line">Колонки файла</h3>
              <div className="tk-table-wrap">
                <table className="tk-table">
                  <thead>
                    <tr>
                      <th>Колонка в файле</th>
                      <th>Что это у нас</th>
                      <th>Пример</th>
                    </tr>
                  </thead>
                  <tbody>
                    {p.columns.map((c) => (
                      <tr key={c.name}>
                        <td>{c.name}</td>
                        <td>
                          <select value={c.field ?? ''} disabled={busy} aria-label={`Поле для колонки «${c.name}»`} onChange={(e) => remap(c.name, e.target.value)}>
                            <option value="">не загружать</option>
                            {p.fields.map((f) => (
                              <option key={f.key} value={f.key}>
                                {f.title}
                                {f.required ? ' (обязательно)' : ''}
                              </option>
                            ))}
                          </select>
                          {c.how && <div className="tk-field-note">Определено {c.how}</div>}
                        </td>
                        <td className="tk-soft">{c.field ? c.sample || '—' : 'не сохраняется'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Problems items={p.problems} />
            </>
          )}
        </>
      )}
    </Dialog>
  );
}

function Problems({ items }: { items: { row: number; error: string }[] }) {
  if (!items.length) return null;
  return (
    <>
      <h3 className="tk-line">Строки, которые не загрузятся</h3>
      <ul className="tk-import-problems">
        {items.map((x) => (
          <li key={x.row}>
            Строка {x.row}: {x.error}
          </li>
        ))}
      </ul>
    </>
  );
}
