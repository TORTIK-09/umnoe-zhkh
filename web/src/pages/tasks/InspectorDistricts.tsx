// Спека 4: район инспектора большого города — необязательное поле, нужно только для отбора «Только мой район».
// Окно для вкладки «Нагрузка» и поля для страницы «Пользователи».
import { useEffect, useState } from 'react';
import { districtsApi } from './districtsApi';
import type { DistrictNames } from './districtsApi';
import { ConfirmDialog } from './kit';
import { loadApi } from './loadApi';

export interface DistrictGroup {
  municipality: string;
  districts: string[];
}

/**
 * Какие районы можно предложить инспектору: районы его муниципалитетов.
 * Пустой список территорий значит «вся область» — тогда подходят районы всех муниципалитетов.
 * `saved` — уже сохранённые районы: если какого-то больше нет в справочнике, он всё равно показан, чтобы его можно было снять.
 */
export function districtGroups(names: DistrictNames, territories: string[], saved: string[] = []): DistrictGroup[] {
  const groups = Object.keys(names)
    .filter((m) => names[m].length > 0 && territories.includes(m)) // район есть только у инспектора большого города
    .sort((a, b) => a.localeCompare(b, 'ru'))
    .map((m) => ({ municipality: m, districts: names[m] }));
  const known = new Set(groups.flatMap((g) => g.districts));
  const lost = saved.filter((d) => !known.has(d));
  if (lost.length) groups.push({ municipality: 'Сохранены раньше', districts: lost });
  return groups;
}

/** Галочки районов. `className` — оформление списка: у страницы «Пользователи» оно своё. */
export function DistrictChecks({ groups, value, onChange, className = 'tk-checks' }: { groups: DistrictGroup[]; value: string[]; onChange: (v: string[]) => void; className?: string }) {
  const toggle = (d: string) => onChange(value.includes(d) ? value.filter((x) => x !== d) : [...value, d]);
  return (
    <>
      {groups.map((g) => (
        <div key={g.municipality} className={className}>
          {groups.length > 1 && <div className={`${className}-title`}>{g.municipality}</div>}
          {g.districts.map((d) => (
            <label key={d}>
              <input type="checkbox" checked={value.includes(d)} onChange={() => toggle(d)} /> {d}
            </label>
          ))}
        </div>
      ))}
    </>
  );
}

/** Окно «Районы инспектора» на вкладке «Нагрузка». */
export function InspectorDistrictsDialog({
  userId,
  name,
  saved,
  groups,
  onDone,
  onCancel,
}: {
  userId: number;
  name: string;
  saved: string[];
  groups: DistrictGroup[];
  onDone: (text: string) => void;
  onCancel: () => void;
}) {
  const [picked, setPicked] = useState<string[]>(saved);
  const same = picked.length === saved.length && picked.every((d) => saved.includes(d));
  return (
    <ConfirmDialog
      title={`Районы инспектора: ${name}`}
      confirmLabel="Сохранить районы"
      canConfirm={!same}
      onCancel={onCancel}
      onConfirm={async () => {
        const res = await loadApi.inspector(userId, { districts: picked });
        onDone(res.districts.length ? `Районы инспектора ${name}: ${res.districts.join(', ')}.` : `У инспектора ${name} район больше не указан.`);
      }}
    >
      <p className="tk-line">Отметьте районы города, в которых работает инспектор. Можно не отмечать ни одного.</p>
      <DistrictChecks groups={groups} value={picked} onChange={setPicked} />
      <p className="tk-line">
        <b>Что произойдёт:</b> у инспектора в списке заявок появится кнопка «Только мой район». Заявки, которые уже у него, никуда не денутся; на
        то, кому система отдаёт новые заявки, район не влияет.
      </p>
    </ConfirmDialog>
  );
}

/**
 * Для страницы «Пользователи»: справочник районов и сохранённые районы инспекторов.
 * Если сервер не ответил, поле района просто не показывается — остальная страница работает.
 */
export function useInspectorDistricts(): { names: DistrictNames; saved: Record<number, string[]>; remember: (userId: number, districts: string[]) => void } {
  const [names, setNames] = useState<DistrictNames>({});
  const [saved, setSaved] = useState<Record<number, string[]>>({});
  useEffect(() => {
    let alive = true;
    districtsApi
      .names()
      .then((res) => alive && setNames(res.districts))
      .catch(() => {});
    loadApi
      .load()
      .then((res) => alive && setSaved(Object.fromEntries(res.inspectors.map((i) => [i.user_id, i.districts ?? []]))))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);
  return { names, saved, remember: (userId, districts) => setSaved((s) => ({ ...s, [userId]: districts })) };
}

/** Сворачиваемое поле «Район» в таблице пользователей — в том же виде, что и «Территории» рядом. */
export function UserDistrictEditor({ userId, saved, groups, onSaved }: { userId: number; saved: string[]; groups: DistrictGroup[]; onSaved: (districts: string[]) => void }) {
  const [picked, setPicked] = useState<string[]>(saved);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      onSaved((await loadApi.inspector(userId, { districts: picked })).districts);
    } catch (e) {
      setErr(e instanceof Error && e.message ? e.message : 'Не удалось сохранить район.');
    } finally {
      setBusy(false);
    }
  };
  return (
    <details className="territory-editor">
      <summary>Район (необязательно): {saved.length ? saved.join(', ') : 'не указан'}</summary>
      <DistrictChecks groups={groups} value={picked} onChange={setPicked} className="territory-list" />
      {err && <div className="auth-error">{err}</div>}
      <button type="button" className="btn btn-small" disabled={busy} onClick={save}>
        {busy ? 'Сохраняем…' : picked.length ? 'Сохранить район' : 'Сохранить без района'}
      </button>
    </details>
  );
}
