// Спека 4: вкладка администратора «Районы» — справочник «улица → район» для большого города.
// По нему у заявки появляется район. Сервер — api/real_districts.py.
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { plural } from '../../lib';
import { errorText } from './api';
import { districtsApi } from './districtsApi';
import type { DistrictNames, DistrictsResponse, StreetRow } from './districtsApi';
import { BigButton, ConfirmDialog, EmptyState, Hint, LoadingLine, Mark, Notice } from './kit';
import type { TaskTabProps } from './kit';

const PAGE = 50;
const NONE = '-';
const OTHER = '__other';

type Act = { kind: 'edit' | 'remove'; row: StreetRow };

/** «Сохранено. Район обновлён у 3 заявок». */
function savedWords(n: number): string {
  return n > 0 ? `Район обновлён у ${n} ${plural(n, 'заявки', 'заявок', 'заявок')}.` : 'Открытых заявок на этой улице нет — в заявках ничего не изменилось.';
}

/**
 * Выбор района: районы муниципалитета, «Без района» или своё название.
 * Значение: название района, '' — без района, null — название ещё не введено.
 */
function DistrictPick({ label, options, value, onChange }: { label: string; options: string[]; value: string | null; onChange: (v: string | null) => void }) {
  const known = value !== null && (value === '' || options.includes(value));
  const [other, setOther] = useState(!known);
  const [text, setText] = useState(known ? '' : (value ?? ''));
  const id = useId();
  return (
    <>
      <label className="tk-select tk-select-block">
        <span>{label}</span>
        <select
          value={other ? OTHER : value === '' ? NONE : (value ?? NONE)}
          onChange={(e) => {
            const v = e.target.value;
            setOther(v === OTHER);
            if (v === OTHER) onChange(text.trim() || null);
            else onChange(v === NONE ? '' : v);
          }}
        >
          <option value={NONE}>Без района</option>
          {options.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
          <option value={OTHER}>Другой район — ввести название</option>
        </select>
      </label>
      {other && (
        <label className="tk-select tk-select-block" htmlFor={id}>
          <span>Название нового района</span>
          <input
            id={id}
            maxLength={120}
            value={text}
            placeholder="например: Октябрьский район"
            onChange={(e) => {
              setText(e.target.value);
              onChange(e.target.value.trim() || null);
            }}
          />
        </label>
      )}
    </>
  );
}

function EditDialog({ row, names, onDone, onCancel }: { row: StreetRow; names: DistrictNames; onDone: (text: string) => void; onCancel: () => void }) {
  const [district, setDistrict] = useState<string | null>(row.district ?? '');
  const same = district === (row.district ?? '');
  return (
    <ConfirmDialog
      title="Изменить район"
      confirmLabel="Сохранить район"
      canConfirm={district !== null && !same}
      onCancel={onCancel}
      onConfirm={async () => {
        const res = await districtsApi.save(row.municipality, row.street_name, district || null);
        onDone(`Сохранено. ${savedWords(res.tasks_updated)}`);
      }}
    >
      <p className="tk-dialog-address">{row.street_name}</p>
      <p className="tk-line">
        {row.municipality}. Сейчас район: <b>{row.district || 'не указан'}</b>.
      </p>
      <DistrictPick label="Район улицы" options={names[row.municipality] ?? []} value={district} onChange={setDistrict} />
      <p className="tk-line">
        <b>Что произойдёт:</b> у всех открытых заявок на этой улице район сразу поменяется на выбранный. Улица будет помечена «изменено вручную».
      </p>
    </ConfirmDialog>
  );
}

/** Форма «Добавить улицу». */
function AddStreet({ data, onDone }: { data: DistrictsResponse; onDone: (text: string) => void }) {
  const first = data.municipalities[0] ?? OTHER;
  const [mun, setMun] = useState(first);
  const [munText, setMunText] = useState('');
  const [street, setStreet] = useState('');
  const [district, setDistrict] = useState<string | null>('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [round, setRound] = useState(0);
  const municipality = mun === OTHER ? munText.trim() : mun;
  const ready = municipality !== '' && street.trim().length >= 2 && district !== null && !busy;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setError(null);
    try {
      const res = await districtsApi.save(municipality, street.trim(), district || null);
      const name = street.trim();
      setStreet('');
      setDistrict('');
      setRound((n) => n + 1);
      onDone(`Сохранено: ${name}. ${savedWords(res.tasks_updated)}`);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="tk-section" aria-labelledby="tk-districts-add">
      <h2 id="tk-districts-add" className="tk-section-title">
        Добавить улицу
      </h2>
      <p className="tk-line">Если такая улица в справочнике уже есть, у неё просто поменяется район.</p>
      <form onSubmit={submit}>
        <label className="tk-select tk-select-block">
          <span>Муниципалитет</span>
          <select value={mun} onChange={(e) => setMun(e.target.value)}>
            {data.municipalities.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
            <option value={OTHER}>Другой — ввести название</option>
          </select>
        </label>
        {mun === OTHER && (
          <label className="tk-select tk-select-block">
            <span>Название муниципалитета</span>
            <input maxLength={160} value={munText} onChange={(e) => setMunText(e.target.value)} />
          </label>
        )}
        <label className="tk-select tk-select-block">
          <span>Название улицы</span>
          <input maxLength={200} value={street} placeholder="например: улица Горького" onChange={(e) => setStreet(e.target.value)} />
        </label>
        <DistrictPick key={`${mun}:${round}`} label="Район" options={data.districts[municipality] ?? []} value={district} onChange={setDistrict} />
        {error && <Notice kind="error">{error}</Notice>}
        <div className="tk-select-bar">
          <BigButton type="submit" variant="primary" disabled={!ready}>
            {busy ? 'Сохраняем…' : 'Добавить улицу'}
          </BigButton>
          {!ready && !busy && <span className="tk-foot-note">Укажите муниципалитет и название улицы{district === null ? ', введите название района' : ''}.</span>}
        </div>
      </form>
    </section>
  );
}

export default function Districts(_: TaskTabProps) {
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [mun, setMun] = useState('');
  const [dis, setDis] = useState('');
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<DistrictsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);
  const [act, setAct] = useState<Act | null>(null);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const my = ++seq.current;
    setLoading(true);
    try {
      const res = await districtsApi.list({ q, municipality: mun, district: dis, limit: PAGE, offset });
      if (seq.current !== my) return;
      const last = Math.max(0, (Math.ceil(res.total / PAGE) - 1) * PAGE);
      if (offset > last) {
        setOffset(last);
        return;
      }
      setData(res);
      setError(null);
    } catch (e) {
      if (seq.current === my) setError(errorText(e));
    } finally {
      if (seq.current === my) setLoading(false);
    }
  }, [q, mun, dis, offset]);

  useEffect(() => {
    void load();
  }, [load]);

  const after = (text: string) => {
    setAct(null);
    setMsg(text);
    void load();
  };

  const reset = () => {
    setSearch('');
    setQ('');
    setMun('');
    setDis('');
    setOffset(0);
  };

  if (!data) {
    if (error) {
      return (
        <Notice kind="error" action={<BigButton onClick={() => void load()}>Повторить</BigButton>}>
          {error}
        </Notice>
      );
    }
    return <LoadingLine>Загружаем справочник районов…</LoadingLine>;
  }

  const filtered = q !== '' || mun !== '' || dis !== '';
  // районы для отбора: выбранного муниципалитета или все сразу
  const districtOptions = mun ? (data.districts[mun] ?? []) : [...new Set(Object.values(data.districts).flat())].sort((a, b) => a.localeCompare(b, 'ru'));

  return (
    <div className="tk-tab">
      <Hint
        id="districts"
        title="Зачем этот справочник"
        lines={[
          'Справочник нужен, чтобы у заявки был район. Собран по открытой карте; улицы, которые идут через несколько районов, остались без района — укажите его сами.',
          'Чтобы найти такие улицы, выберите в отборе «Район» строку «Без района».',
          'Район инспектора задаётся на вкладке «Нагрузка» — кнопка «Районы инспектора».',
        ]}
      />

      <p className="tk-summary">
        Улиц: <b>{data.all}</b>, без района: <b>{data.without_district}</b>.
      </p>

      <form
        className="tk-filters"
        onSubmit={(e) => {
          e.preventDefault();
          setQ(search.trim());
          setOffset(0);
        }}
      >
        <label className="tk-select tk-select-wide">
          <span>Поиск по названию улицы</span>
          <input type="search" maxLength={200} value={search} onChange={(e) => setSearch(e.target.value)} />
        </label>
        <BigButton type="submit">Найти</BigButton>
        <label className="tk-select">
          <span>Муниципалитет</span>
          <select
            value={mun}
            onChange={(e) => {
              setMun(e.target.value);
              setDis((d) => (d === NONE ? d : ''));
              setOffset(0);
            }}
          >
            <option value="">все муниципалитеты</option>
            {data.municipalities.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </label>
        <label className="tk-select">
          <span>Район</span>
          <select
            value={dis}
            onChange={(e) => {
              setDis(e.target.value);
              setOffset(0);
            }}
          >
            <option value="">все районы</option>
            <option value={NONE}>Без района</option>
            {districtOptions.map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </label>
        {filtered && (
          <>
            <span className="tk-filters-count">Найдено улиц: {data.total}</span>
            <BigButton onClick={reset}>Сбросить отбор</BigButton>
          </>
        )}
        {loading && <span className="tk-filters-count">Обновляем список…</span>}
      </form>

      {msg && (
        <Notice kind="ok" lead="" onClose={() => setMsg(null)}>
          {msg}
        </Notice>
      )}
      {error && (
        <Notice kind="error" action={<BigButton onClick={() => void load()}>Повторить</BigButton>}>
          Список не обновился: {error} Показаны прежние улицы.
        </Notice>
      )}

      {data.items.length === 0 ? (
        <EmptyState title={filtered ? 'По такому отбору улиц нет' : 'Справочник пуст'} action={filtered ? <BigButton onClick={reset}>Сбросить отбор</BigButton> : undefined}>
          {filtered ? 'Измените поиск или отбор. Если улицы нет в справочнике, добавьте её в форме ниже.' : 'Добавьте улицы в форме ниже.'}
        </EmptyState>
      ) : (
        <>
          <ul className="tk-list">
            {data.items.map((r) => (
              <li key={`${r.municipality}|${r.street_key}`} className="tk-task">
                <div className="tk-task-main">
                  <div className="tk-task-address">{r.street_name}</div>
                  <div className="tk-task-sub">{r.municipality}</div>
                  <div className="tk-badges">
                    {r.district ? <Mark>Район: {r.district}</Mark> : <Mark tone="warn">Район не указан</Mark>}
                    {r.manual && <Mark>Изменено вручную</Mark>}
                  </div>
                  {r.also.length > 0 && <p className="tk-line">Встречается в: {r.also.join(', ')}</p>}
                </div>
                <div className="tk-task-actions">
                  <BigButton variant={r.district ? 'secondary' : 'primary'} onClick={() => setAct({ kind: 'edit', row: r })}>
                    {r.district ? 'Изменить район' : 'Указать район'}
                  </BigButton>
                  <BigButton variant="quiet" onClick={() => setAct({ kind: 'remove', row: r })}>
                    Убрать улицу
                  </BigButton>
                </div>
              </li>
            ))}
          </ul>
          {data.total > PAGE && (
            <nav className="tk-pager" aria-label="Страницы списка">
              <BigButton disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
                Назад
              </BigButton>
              <span>
                Страница {offset / PAGE + 1} из {Math.ceil(data.total / PAGE)}
              </span>
              <BigButton disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>
                Дальше
              </BigButton>
            </nav>
          )}
        </>
      )}

      <AddStreet data={data} onDone={after} />

      {act?.kind === 'edit' && <EditDialog row={act.row} names={data.districts} onCancel={() => setAct(null)} onDone={after} />}

      {act?.kind === 'remove' && (
        <ConfirmDialog
          title="Убрать улицу из справочника"
          confirmLabel="Убрать улицу"
          danger
          onCancel={() => setAct(null)}
          onConfirm={async () => {
            const res = await districtsApi.remove(act.row.municipality, act.row.street_key);
            after(
              `Улица «${act.row.street_name}» убрана из справочника. ` +
                (res.tasks_updated > 0 ? `Район снят у ${res.tasks_updated} ${plural(res.tasks_updated, 'заявки', 'заявок', 'заявок')}.` : 'В заявках ничего не изменилось.'),
            );
          }}
        >
          <p className="tk-dialog-address">{act.row.street_name}</p>
          <p className="tk-line">
            {act.row.municipality}. Район: <b>{act.row.district || 'не указан'}</b>.
          </p>
          <p className="tk-line">
            <b>Что произойдёт:</b> улица пропадёт из справочника. У открытых заявок на этой улице района больше не будет. Вернуть улицу можно только
            заново — формой «Добавить улицу».
          </p>
        </ConfirmDialog>
      )}
    </div>
  );
}
