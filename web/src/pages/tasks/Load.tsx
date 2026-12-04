// Спека 4, ЧАСТЬ 4 «Нагрузка» (владелец части — Миша).
// Вкладка администратора: загрузка инспекторов, сигналы, переброс, отсутствие, выезд к 4-му дню.
import { useEffect, useState } from 'react';
import { BigButton, ConfirmDialog, Hint, Notice, dayWords } from './kit';
import type { TaskTabProps } from './kit';
import { loadApi, errorText, type InspectorLoad, type Signal, type RebalanceCandidate } from './loadApi';

const SEVERITY_LABEL: Record<number, string> = {
  5: 'авария',
  4: 'угроза людям',
  3: 'серьёзно',
  2: 'обычная',
  1: 'мелочь',
};

const SIGNAL_LABEL: Record<string, string> = {
  cant: 'Не успеваю',
  overload: 'Перегруз',
  overdue: 'Просрочено',
  burning: 'Срок горит',
  visit_late: 'Выезд просрочен',
};

export default function Load({ today, onChanged }: TaskTabProps) {
  const [inspectors, setInspectors] = useState<InspectorLoad[]>([]);
  const [signals, setSignals] = useState<Signal[]>([]);
  const [visitStats, setVisitStats] = useState<any>(null);
  const [candidates, setCandidates] = useState<RebalanceCandidate[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showSignals, setShowSignals] = useState(true);
  const [rebalanceOpen, setRebalanceOpen] = useState(false);
  const [rebalanceSourceId, setRebalanceSourceId] = useState<number | null>(null);
  const [rebalanceTargetId, setRebalanceTargetId] = useState<number | null>(null);
  const [rebalanceIds, setRebalanceIds] = useState<number[]>([]);
  const [selectedCandidateIds, setSelectedCandidateIds] = useState<Set<number>>(new Set());
  const [absentOpen, setAbsentOpen] = useState(false);
  const [absentTarget, setAbsentTarget] = useState<number | null>(null);
  const [absentTargetValue, setAbsentTargetValue] = useState<boolean | null>(null);
  const [demoOpen, setDemoOpen] = useState(false);
  const [notice, setNotice] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null);

  useEffect(() => {
    let alive = true;
    Promise.all([loadApi.inspectors(), loadApi.signals(), loadApi.visitStats(), loadApi.rebalanceCandidates()])
      .then(([ins, sig, vs, rc]) => {
        if (!alive) return;
        setInspectors(ins.inspectors);
        setSignals(sig.signals);
        setVisitStats(vs);
        setCandidates(rc.candidates);
        setLoading(false);
      })
      .catch((e) => {
        if (!alive) return;
        setError(errorText(e));
        setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [today, onChanged]);

  const totalPoints = inspectors.reduce((s, i) => s + i.points_open, 0);
  const totalCapacity = inspectors.reduce((s, i) => s + i.capacity, 0);

  const showNotice = (kind: 'ok' | 'error', text: string) => {
    setNotice({ kind, text });
    setTimeout(() => setNotice(null), 5000);
  };

  const handleRebalance = async (text: string) => {
    if (rebalanceSourceId === null || rebalanceTargetId === null || rebalanceIds.length === 0) return;
    try {
      const res = await loadApi.rebalance(rebalanceIds, rebalanceTargetId, text);
      setRebalanceOpen(false);
      setRebalanceSourceId(null);
      setRebalanceTargetId(null);
      setRebalanceIds([]);
      setSelectedCandidateIds(new Set());
      showNotice('ok', `Перенесено заявок: ${res.moved}`);
      onChanged();
    } catch (e) {
      setNotice({ kind: 'error', text: errorText(e) });
    }
  };

  const toggleCandidate = (id: number) => {
    setSelectedCandidateIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleAbsent = async (text: string) => {
    if (absentTarget === null || absentTargetValue === null) return;
    try {
      await loadApi.absent(absentTarget, absentTargetValue, text);
      setAbsentOpen(false);
      setAbsentTarget(null);
      setAbsentTargetValue(null);
      showNotice('ok', `Отсутствие ${absentTargetValue ? 'включено' : 'выключено'}`);
      onChanged();
    } catch (e) {
      setNotice({ kind: 'error', text: errorText(e) });
    }
  };

  const handleDemo = async () => {
    try {
      const res = await loadApi.demo5000();
      setDemoOpen(false);
      showNotice('ok', `Создано заявок: ${res.created}, всего: ${res.total}`);
      onChanged();
    } catch (e) {
      setNotice({ kind: 'error', text: errorText(e) });
    }
  };

  if (loading) return <div className="page tk tk-page">Загружаем загрузку инспекторов…</div>;
  if (error) return <div className="page tk tk-page">{error}</div>;

  const burningInspectors = inspectors.filter((i) => i.points_open > i.capacity);
  const inspectorCandidates = candidates.filter((c) => c.assignee_id === rebalanceSourceId);

  return (
    <div className="page tk tk-page">
      {notice && (
        <Notice kind={notice.kind} onClose={() => setNotice(null)}>
          {notice.text}
        </Notice>
      )}
      <header className="tk-head">
        <h1>Нагрузка инспекторов</h1>
        <div className="tk-today">Сегодня: {dayWords(today)}</div>
      </header>

      <Hint id="load-hint" lines={[
        'Каждый инспектор имеет норму 8 баллов в день; четверть дня оставляют под срочное.',
        'Сигналы красным: «просрочено» — срок истёк, «горит» — осталось 2 дня и меньше, «перегруз» — заявка тяжелее нормы.',
        'Кнопка «Выровнять» переносит выбранные заявки другому инспектору (только свежие, не начатые, не закреплённые).',
        '«Отсутствует» перераспределяет все заявки инспектора другим.',
      ]} />

      <section className="tk-card">
        <h2>Таблица загрузки</h2>
        <div className="tk-kpi-row">
          <div className="tk-kpi">
            <span className="tk-kpi-value">{inspectors.length}</span>
            <span className="tk-kpi-label">инспекторов</span>
          </div>
          <div className="tk-kpi">
            <span className="tk-kpi-value">{totalPoints}</span>
            <span className="tk-kpi-label">баллов открыто</span>
          </div>
          <div className="tk-kpi">
            <span className="tk-kpi-value">{totalCapacity}</span>
            <span className="tk-kpi-label">дневная норма</span>
          </div>
          <div className="tk-kpi">
            <span className="tk-kpi-value">{signals.length}</span>
            <span className="tk-kpi-label">сигналов</span>
          </div>
        </div>
        <table className="tk-table">
          <thead>
            <tr>
              <th>Инспектор</th>
              <th>Норма</th>
              <th>Открыто баллов</th>
              <th>Дней загрузки</th>
              <th>По видам</th>
              <th>Закреплено</th>
              <th>За 7 дней</th>
              <th>За 30 дней</th>
              <th>Отсутствует</th>
              <th>Срок горит</th>
              <th>Действие</th>
            </tr>
          </thead>
          <tbody>
            {inspectors.map((i) => (
              <tr key={i.user_id}>
                <td>{i.name}</td>
                <td className="tk-num">{i.capacity}</td>
                <td className="tk-num">{i.points_open}</td>
                <td className="tk-num">{i.days_open}</td>
                <td>
                  {Object.entries(i.by_class).map(([k, v]) => (
                    <span key={k} className="tk-badge tk-badge-plain">{v} {k}</span>
                  ))}
                </td>
                <td className="tk-num">{i.pinned_points}</td>
                <td className="tk-num">{i.done_week_count} / {i.done_week_points}</td>
                <td className="tk-num">{i.done_month_count} / {i.done_month_points}</td>
                <td>
                  {i.absent ? (
                    <BigButton variant="danger" onClick={() => { setAbsentTarget(i.user_id); setAbsentTargetValue(false); setAbsentOpen(true); }}>
                      Да — вернуть
                    </BigButton>
                  ) : (
                    <BigButton variant="danger" onClick={() => { setAbsentTarget(i.user_id); setAbsentTargetValue(true); setAbsentOpen(true); }}>
                      Отметить отсутствует
                    </BigButton>
                  )}
                </td>
                <td>
                  {burningInspectors.some((b) => b.user_id === i.user_id) ? (
                    <span className="tk-badge tk-mark tk-mark-alert">горит</span>
                  ) : (
                    <span className="tk-badge tk-mark tk-mark-info">норма</span>
                  )}
                </td>
                <td>
                  <BigButton variant="secondary" onClick={() => { setRebalanceSourceId(i.user_id); setRebalanceOpen(true); }}>
                    Выровнять
                  </BigButton>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="tk-card">
        <h2>Сигналы</h2>
        <label>
          <input type="checkbox" checked={showSignals} onChange={(e) => setShowSignals(e.target.checked)} />
          Показывать сигналы
        </label>
        {showSignals && signals.length > 0 ? (
          <table className="tk-table">
            <thead>
              <tr>
                <th>Заявка</th>
                <th>Адрес</th>
                <th>Серьёзность</th>
                <th>Объём</th>
                <th>Дней до срока</th>
                <th>Инспектор</th>
                <th>Сигналы</th>
              </tr>
            </thead>
            <tbody>
              {signals.map((s) => (
                <tr key={s.task_id}>
                  <td>№{s.task_id}</td>
                  <td>{s.address}</td>
                  <td>{SEVERITY_LABEL[s.severity]}</td>
                  <td>{s.class_name}</td>
                  <td className="tk-num">{s.days_left ?? '—'}</td>
                  <td>{s.assignee ?? '—'}</td>
                  <td>
                    {s.signals.map((sig, idx) => (
                      <span key={idx} className={`tk-badge tk-mark tk-mark-alert`} title={sig.text}>
                        {SIGNAL_LABEL[sig.kind]}
                      </span>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : showSignals && signals.length === 0 && (
          <p className="tk-empty-text">Сигналов нет. Всё в норме.</p>
        )}
      </section>

      <section className="tk-card">
        <h2>Выезд к 4-му дню</h2>
        {visitStats ? (
          <div className="tk-kpi-row">
            <div className="tk-kpi">
              <span className="tk-kpi-value">{visitStats.total}</span>
              <span className="tk-kpi-label">заявок с выездом</span>
            </div>
            <div className="tk-kpi">
              <span className="tk-kpi-value">{visitStats.on_time}</span>
              <span className="tk-kpi-label">в срок</span>
            </div>
            <div className="tk-kpi">
              <span className="tk-kpi-value">{visitStats.share_pct} %</span>
              <span className="tk-kpi-label">доля в срок</span>
            </div>
            <div className="tk-kpi">
              <span className="tk-kpi-value">{visitStats.avg_delay_days}</span>
              <span className="tk-kpi-label">среднее ожидание, дн.</span>
            </div>
          </div>
        ) : (
          <p className="tk-empty-text">Нет данных о выездах.</p>
        )}
      </section>

      {rebalanceOpen && rebalanceSourceId !== null && (
        <ConfirmDialog
          title="Перенести заявки другому инспектору"
          children={(
            <>
              <p>Источник: инспектор №{rebalanceSourceId}. Выберите заявки и целевого инспектора.</p>
              <div style={{ marginTop: 12 }}>
                <label style={{ display: 'block', marginBottom: 6, fontWeight: 600 }}>Заявки для переноса</label>
                {inspectorCandidates.length === 0 ? (
                  <p style={{ color: '#666', fontSize: 14 }}>Нет подходящих заявок (только свежие, не начатые, не закреплённые).</p>
                ) : (
                  inspectorCandidates.map((c) => (
                    <label key={c.task_id} style={{ display: 'block', marginBottom: 4 }}>
                      <input
                        type="checkbox"
                        checked={selectedCandidateIds.has(c.task_id)}
                        onChange={() => toggleCandidate(c.task_id)}
                      />
                      №{c.task_id} — {c.address} ({SEVERITY_LABEL[c.severity]}, {c.points} баллов)
                    </label>
                  ))
                )}
                <label style={{ display: 'block', marginTop: 12, marginBottom: 6, fontWeight: 600 }}>Целевой инспектор</label>
                {inspectors
                  .filter((x) => x.user_id !== rebalanceSourceId && !x.absent)
                  .map((x) => (
                    <label key={x.user_id} style={{ display: 'block', marginBottom: 4 }}>
                      <input
                        type="radio"
                        name="rebalance-target"
                        checked={rebalanceTargetId === x.user_id}
                        onChange={() => setRebalanceTargetId(x.user_id)}
                      />
                      {x.name} ({x.points_open} баллов открыто)
                    </label>
                  ))}
              </div>
            </>
          )}
          confirmLabel="Перенести"
          cancelLabel="Отмена"
          textLabel="Причина переноса"
          textRequired
          textMinLength={3}
          canConfirm={rebalanceTargetId !== null && selectedCandidateIds.size > 0}
          wide
          onCancel={() => { setRebalanceOpen(false); setRebalanceSourceId(null); setRebalanceTargetId(null); setSelectedCandidateIds(new Set()); }}
          onConfirm={handleRebalance}
        />
      )}

      {absentOpen && absentTarget !== null && absentTargetValue !== null && (
        <ConfirmDialog
          title={absentTargetValue ? 'Отметить инспектора отсутствующим' : 'Вернуть инспектора на работу'}
          children={<p>Укажите причину.</p>}
          confirmLabel={absentTargetValue ? 'Отметить' : 'Вернуть'}
          cancelLabel="Отмена"
          textLabel="Причина"
          textRequired
          textMinLength={3}
          canConfirm={true}
          wide
          onCancel={() => { setAbsentOpen(false); setAbsentTarget(null); setAbsentTargetValue(null); }}
          onConfirm={handleAbsent}
        />
      )}

      <div style={{ marginTop: 20 }}>
        <BigButton variant="danger" onClick={() => setDemoOpen(true)}>
          Пришло 5 000 заявок
        </BigButton>
      </div>

      {demoOpen && (
        <ConfirmDialog
          title="Пришло 5 000 заявок"
          children={<p>Создать 5 000 демо-заявок и равномерно распределить по инспекторам? Только в режиме показа.</p>}
          confirmLabel="Создать"
          cancelLabel="Отмена"
          canConfirm={true}
          wide
          onCancel={() => setDemoOpen(false)}
          onConfirm={handleDemo}
        />
      )}
    </div>
  );
}
