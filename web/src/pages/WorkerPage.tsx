import { useEffect, useRef, useState } from 'react';
import { SlidersHorizontal } from 'lucide-react';
import { api } from '../api';
import type { PortalComplaint, PortalEmail, PortalUser } from '../api';
import { Card, Segmented } from '../ui';
import './worker-desk.css';

const RESOLUTION_PRESETS: Record<string, string> = {
  heating: 'Выполнен выезд аварийной бригады, проведена развоздушка стояка отопления, параметры теплоносителя восстановлены в полном объёме. Обращение выполнено.',
  roof: 'Выполнено обследование кровли, повреждённый участок герметизирован, водосток очищен, протечка полностью устранена. Обращение выполнено.',
  sewer: 'Проведена прочистка канализационного лежака, выполнена откачка и санитарная обработка подвального помещения. Обращение выполнено.',
  elevator: 'Специалистами лифтовой службы выполнена замена датчика привода дверей и перезапуск станции управления. Лифт в работе. Обращение выполнено.',
  hot_water: 'Отрегулирован циркуляционный насос ГВС на ИТП дома, температура горячей воды соответствует нормативу (62 °C). Обращение выполнено.',
  cold_water: 'Устранён свищ на трубопроводе ХВС, давление холодной воды на вводе в дом и по стоякам восстановлено. Обращение выполнено.',
  electric: 'Выполнена ревизия этажного электрощитка, протяжка контактных соединений и замена неисправного автомата. Обращение выполнено.',
  default: 'Выполнен выезд специалиста ЖКХ на адрес, неисправность полностью устранена, работоспособность проверена. Обращение выполнено.',
};

export function WorkerPage({ user }: { user: PortalUser }) {
  const [statusFilter, setStatusFilter] = useState<'all' | 'new' | 'in_progress' | 'resolved'>('all');
  const [search, setSearch] = useState('');
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [items, setItems] = useState<PortalComplaint[]>([]);
  const [counts, setCounts] = useState({ total: 0, new: 0, in_progress: 0, resolved: 0 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [resolvingId, setResolvingId] = useState<number | null>(null);
  const [noteText, setNoteText] = useState('');
  const [busyId, setBusyId] = useState<number | null>(null);
  const [lastSentMail, setLastSentMail] = useState<PortalEmail | null>(null);
  const [newArrivalToast, setNewArrivalToast] = useState<string | null>(null);
  const collapseFilters = user.role === 'admin';
  const kpiStyle = collapseFilters ? undefined : { cursor: 'pointer' };

  // переназначение жалобы админом: модальное окно с выбором сотрудника и причиной
  const [reassignId, setReassignId] = useState<number | null>(null);
  const [reassignWorkerId, setReassignWorkerId] = useState<number | null>(null);
  const [reassignReason, setReassignReason] = useState('');
  const [reassignBusy, setReassignBusy] = useState(false);
  const [inspectors, setInspectors] = useState<PortalUser[]>([]);

  const maxKnownIdRef = useRef<number | null>(null);
  const searchRef = useRef(search);
  searchRef.current = search;
  const filterRef = useRef(statusFilter);
  filterRef.current = statusFilter;

  const loadComplaints = async (silent = false) => {
    if (!silent) {
      setLoading(true);
      setError(null);
    }
    try {
      const res = await api.workerComplaints({
        status: filterRef.current === 'all' ? '' : filterRef.current,
        search: searchRef.current,
      });
      const maxId = res.items.reduce((acc, x) => Math.max(acc, x.complaint_id), 0);
      if (maxKnownIdRef.current !== null && maxId > maxKnownIdRef.current) {
        const newest = res.items.find((x) => x.complaint_id === maxId);
        if (newest) {
          setNewArrivalToast(
            `Поступила новая жалоба №${newest.complaint_id} (${newest.address || newest.raw_address} — ${newest.topic_name})`,
          );
        }
      }
      if (res.items.length > 0 || maxKnownIdRef.current === null) {
        maxKnownIdRef.current = Math.max(maxKnownIdRef.current ?? 0, maxId);
      }
      setItems(res.items);
      setCounts(res.counts);
    } catch (err) {
      if (!silent) {
        setError(err instanceof Error ? err.message : 'Не удалось загрузить список жалоб');
      }
    } finally {
      if (!silent) setLoading(false);
    }
  };

  useEffect(() => {
    loadComplaints(false);
  }, [statusFilter]);

  useEffect(() => {
    // админ и выше видят список сотрудников для переназначения жалоб
    if (user.role === 'admin' || user.role === 'administrator') {
      api.adminUsers('').then((res) => {
        setInspectors(
          res.items
            .filter((u) => u.active !== false && (u.role === 'worker' || u.role === 'administrator'))
            .sort((a, b) => a.full_name.localeCompare(b.full_name)),
        );
      });
    }
  }, [user.role]);

  // Автообновление списка жалоб в реальном времени каждые 3 секунды
  useEffect(() => {
    const id = window.setInterval(() => {
      loadComplaints(true);
    }, 3000);
    return () => window.clearInterval(id);
  }, []);

  // Автозакрытие отбивки об отправке письма после выполнения задачи (через 4.5 секунды)
  useEffect(() => {
    if (!lastSentMail) return;
    const timer = window.setTimeout(() => {
      setLastSentMail(null);
    }, 4500);
    return () => window.clearTimeout(timer);
  }, [lastSentMail]);

  useEffect(() => {
    if (!newArrivalToast) return;
    const timer = window.setTimeout(() => {
      setNewArrivalToast(null);
    }, 4500);
    return () => window.clearTimeout(timer);
  }, [newArrivalToast]);

  const handleTake = async (c: PortalComplaint) => {
    setBusyId(c.complaint_id);
    setError(null);
    try {
      const res = await api.workerTakeComplaint(c.complaint_id);
      if (res.email_notification) {
        setLastSentMail(res.email_notification);
      }
      await loadComplaints(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка принятия жалобы в работу');
    } finally {
      setBusyId(null);
    }
  };

  const handleQuickComplete = async (c: PortalComplaint) => {
    const defaultNote = RESOLUTION_PRESETS[c.topic] || RESOLUTION_PRESETS.default;
    setBusyId(c.complaint_id);
    setError(null);
    try {
      const res = await api.workerResolveComplaint(c.complaint_id, defaultNote);
      setResolvingId(null);
      setNoteText('');
      if (res.email_notification) {
        setLastSentMail(res.email_notification);
      }
      await loadComplaints(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка при завершении обращения');
    } finally {
      setBusyId(null);
    }
  };

  const openResolve = (c: PortalComplaint) => {
    setResolvingId(c.complaint_id);
    setNoteText(RESOLUTION_PRESETS[c.topic] || RESOLUTION_PRESETS.default);
  };

  const handleResolveSubmit = async (c: PortalComplaint) => {
    if (!noteText.trim()) return;
    setBusyId(c.complaint_id);
    setError(null);
    try {
      const res = await api.workerResolveComplaint(c.complaint_id, noteText.trim());
      setResolvingId(null);
      setNoteText('');
      if (res.email_notification) {
        setLastSentMail(res.email_notification);
      }
      await loadComplaints(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка при завершении жалобы');
    } finally {
      setBusyId(null);
    }
  };

  const filters = (
    <div className="worker-controls">
      <input
        type="text"
        className="worker-search"
        aria-label="Поиск жалоб"
        placeholder="Поиск по адресу, тексту, заявителю..."
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') loadComplaints(false);
        }}
      />
      <button type="button" className="btn btn-small" onClick={() => loadComplaints(false)}>
        Найти
      </button>
      <Segmented
        label="Статус жалобы"
        value={statusFilter}
        onChange={setStatusFilter}
        options={[
          { value: 'all', label: `Все (${counts.total})` },
          { value: 'new', label: `Новые (${counts.new})` },
          { value: 'in_progress', label: `В работе (${counts.in_progress})` },
          { value: 'resolved', label: `Выполнено (${counts.resolved})` },
        ]}
      />
    </div>
  );

  const openReassign = (c: PortalComplaint) => {
    setReassignId(c.complaint_id);
    setReassignWorkerId(null);
    setReassignReason('');
  };

  const handleReassignSubmit = async () => {
    if (!reassignId || !reassignWorkerId) return;
    setReassignBusy(true);
    setError(null);
    try {
      await api.workerReassignComplaint(reassignId, { worker_id: reassignWorkerId, reason: reassignReason.trim() });
      setReassignId(null);
      setReassignWorkerId(null);
      setReassignReason('');
      await loadComplaints(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка переназначения жалобы');
    } finally {
      setReassignBusy(false);
    }
  };

  return (
    <div className="worker-page">
      <header className="staff-profile-heading"><h1>Обработка жалоб</h1></header>
      <div className="worker-kpi-row">
        <div className="worker-kpi card" onClick={collapseFilters ? undefined : () => setStatusFilter('new')} style={kpiStyle}>
          <div className="worker-kpi-label">1. Новые жалобы (ожидают принятия)</div>
          <div className="worker-kpi-num num" style={{ color: 'var(--risk)' }}>
            {counts.new}
          </div>
        </div>
        <div className="worker-kpi card" onClick={collapseFilters ? undefined : () => setStatusFilter('in_progress')} style={kpiStyle}>
          <div className="worker-kpi-label">2. Приняты и взяты в работу</div>
          <div className="worker-kpi-num num" style={{ color: 'var(--accent)' }}>
            {counts.in_progress}
          </div>
        </div>
        <div className="worker-kpi card" onClick={collapseFilters ? undefined : () => setStatusFilter('resolved')} style={kpiStyle}>
          <div className="worker-kpi-label">3. Сделано (Обращение выполнено)</div>
          <div className="worker-kpi-num num" style={{ color: 'var(--ok)' }}>
            {counts.resolved}
          </div>
        </div>
        <div className="worker-kpi card" onClick={collapseFilters ? undefined : () => setStatusFilter('all')} style={kpiStyle}>
          <div className="worker-kpi-label">Всего обращений в списке</div>
          <div className="worker-kpi-num num">{counts.total}</div>
        </div>
      </div>

      {newArrivalToast && (
        <div className="mail-banner card" style={{ borderLeftColor: 'var(--risk)' }}>
          <div className="mail-banner-head" style={{ marginBottom: 0 }}>
            <div>
              <span className="chip chip-status" style={{ '--c': 'var(--risk)' } as React.CSSProperties}>
                <i /> Новая заявка в реальном времени
              </span>
              <b style={{ marginLeft: '0.6rem' }}>{newArrivalToast}</b>
            </div>
            <button type="button" className="btn btn-small" onClick={() => setNewArrivalToast(null)}>
              Закрыть
            </button>
          </div>
        </div>
      )}

      {lastSentMail && (
        <div className="mail-banner card">
          <div className="mail-banner-head">
            <div>
              <span className="chip chip-status" style={{ '--c': 'var(--ok)' } as React.CSSProperties}>
                <i /> Уведомление жителю отправлено
              </span>
              <b style={{ marginLeft: '0.6rem' }}>{lastSentMail.subject}</b>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
              <span className="hint">Автозакрытие…</span>
              <button type="button" className="btn btn-small" onClick={() => setLastSentMail(null)}>
                Закрыть
              </button>
            </div>
          </div>
          <div className="mail-banner-meta num">
            <span>
              От: <b>{lastSentMail.from_email}</b>
            </span>
            <span>
              Получатель (житель): <b>{lastSentMail.to_email}</b>
            </span>
            <span className="muted">{lastSentMail.smtp_info}</span>
          </div>
          <pre className="mail-preview-text">{lastSentMail.body_text}</pre>
        </div>
      )}

      <Card
        title={
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.65rem', flexWrap: 'wrap' }}>
            <span>Журнал жалоб работника ЖКХ · {user.full_name}</span>
            <span className="live-pill" title="Новые жалобы жителей поступают автоматически без перезагрузки страницы">
              <i className="live-dot" /> В реальном времени
            </span>
          </span>
        }
        aside={collapseFilters ? (
          <button type="button" className="btn btn-small" aria-expanded={filtersOpen}
            aria-controls="worker-filters" onClick={() => setFiltersOpen(!filtersOpen)}>
            <SlidersHorizontal size={16} aria-hidden="true" />
            Фильтр
          </button>
        ) : filters}
      >
        {collapseFilters && (
          <div id="worker-filters" className="worker-filter-panel" hidden={!filtersOpen}>
            {filters}
          </div>
        )}
        {error && (
          <div className="auth-error" role="alert">
            {error}
          </div>
        )}

        {loading ? (
          <div className="muted">Загрузка списка жалоб…</div>
        ) : items.length === 0 ? (
          <div className="muted">По выбранному фильтру жалоб нет.</div>
        ) : (
          <div className="complaints-list">
            {items.map((c) => {
              const isOpenResolve = resolvingId === c.complaint_id;
              const isBusy = busyId === c.complaint_id;
              return (
                <div key={c.complaint_id} className={`complaint-card status-${c.status}`}>
                  <div className="complaint-head">
                    <div className="complaint-ids">
                      <span className="num strong">Жалоба №{c.complaint_id}</span>
                      <span className="num muted">Обращение Домового #{c.appeal_id}</span>
                      <span className="chip chip-plain small">{c.topic_name}</span>
                      {c.district && c.district !== '—' && <span className="chip chip-plain small">{c.district}</span>}
                      {c.uk_name && c.uk_name !== '—' && <span className="muted">{c.uk_name}</span>}
                    </div>
                    <span
                      className="chip chip-status"
                      style={
                        {
                          '--c':
                            c.status === 'resolved' ? 'var(--ok)' : c.status === 'in_progress' ? 'var(--accent)' : 'var(--risk)',
                        } as React.CSSProperties
                      }
                    >
                      <i />
                      {c.status === 'new'
                        ? 'Новое обращение'
                        : c.status === 'in_progress'
                          ? 'Принято · В работе'
                          : 'Обращение выполнено'}
                    </span>
                  </div>

                  <div className="complaint-addr">
                    <b>{c.address || c.raw_address}</b>
                    {c.entrance ? ` · подъезд ${c.entrance}` : ''}
                    {c.apartment ? ` · кв. ${c.apartment}` : ''}
                    <span className="num muted" style={{ marginLeft: '1rem' }}>
                      Заявитель: <b>{c.user_name}</b> ({c.user_email}
                      {c.user_phone ? `, ${c.user_phone}` : ''})
                    </span>
                  </div>

                  <div className="complaint-text">{c.text}</div>

                  {c.checklist && c.checklist.length > 0 && c.status !== 'resolved' && (
                    <div className="worker-checklist">
                      <span className="hint">
                        <b>Регламент работ на месте:</b> {c.checklist.join(' · ')}
                      </span>
                    </div>
                  )}

                  {c.status !== 'resolved' && (
                    <div className="worker-action-bar">
                      {user.role === 'admin' || user.role === 'administrator' ? (
                        <>
                          {c.status === 'new' && (
                            <button
                              type="button"
                              className="btn btn-primary btn-small"
                              disabled={isBusy}
                              onClick={() => openReassign(c)}
                            >
                              {isBusy ? 'Переназначаем…' : 'Назначить сотруднику'}
                            </button>
                          )}
                          {c.status === 'in_progress' && (
                            <button
                              type="button"
                              className="btn btn-primary btn-small"
                              disabled={isBusy}
                              onClick={() => openReassign(c)}
                            >
                              {isBusy ? 'Переназначаем…' : 'Назначить другому сотруднику'}
                            </button>
                          )}
                        </>
                      ) : (
                        <>
                          {c.status === 'new' && (
                            <button
                              type="button"
                              className="btn btn-primary btn-small"
                              disabled={isBusy}
                              onClick={() => handleTake(c)}
                            >
                              {isBusy ? 'Принятие…' : '1. Принять и взять в работу'}
                            </button>
                          )}

                          {c.status === 'in_progress' && (
                            <button
                              type="button"
                              className="btn btn-primary btn-small"
                              disabled={isBusy}
                              onClick={() => handleQuickComplete(c)}
                            >
                              {isBusy ? 'Сохранение…' : '2. Сделано — Обращение выполнено'}
                            </button>
                          )}

                          {!isOpenResolve ? (
                            <button
                              type="button"
                              className="btn btn-small"
                              disabled={isBusy}
                              onClick={() => openResolve(c)}
                            >
                              {c.status === 'in_progress' ? 'Выполнено (со своим комментарием)…' : 'Сразу отметить выполненным…'}
                            </button>
                          ) : (
                            <button
                              type="button"
                              className="btn btn-small"
                              onClick={() => setResolvingId(null)}
                            >
                              Отмена
                            </button>
                          )}
                        </>
                      )}

                      {c.worker_name && (
                        <span className="hint" style={{ marginLeft: 'auto' }}>
                          {user.role === 'admin' || user.role === 'administrator' ? 'Исполняет: ' : 'Принял в работе: '}<b>{c.worker_name}</b>
                        </span>
                      )}
                    </div>
                  )}

                  {isOpenResolve && (
                    <div className="worker-resolve-box">
                      <label className="strong">
                        Отчёт о выполненной работе (житель получит письмо с anisim@anisim-site.ru на {c.user_email}):
                      </label>
                      <textarea
                        rows={3}
                        value={noteText}
                        onChange={(e) => setNoteText(e.target.value)}
                        placeholder="Опишите, какие работы были проведены для устранения проблемы..."
                      />
                      <div className="worker-resolve-actions">
                        <button
                          type="button"
                          className="btn btn-primary"
                          disabled={isBusy || noteText.trim().length < 3}
                          onClick={() => handleResolveSubmit(c)}
                        >
                          {isBusy
                            ? 'Завершение и отправка письма…'
                            : 'Поставить статус «Обращение выполнено» и отправить письмо жителю'}
                        </button>
                      </div>
                    </div>
                  )}

                  {c.status === 'resolved' && (
                    <div className="complaint-resolution">
                      <div className="complaint-resolution-title">
                        Обращение выполнено ({c.resolved_at?.replace('T', ' ')}) · Исполнитель: {c.worker_name || 'Работник ЖКХ'} ·
                        Письмо с anisim@anisim-site.ru отправлено на {c.user_email}
                      </div>
                      <div>{c.resolution_note}</div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Card>

      {/* Модальное окно переназначения жалобы (только админ и выше) */}
      {reassignId && (
        <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="Переназначение жалобы">
          <div className="modal">
            <div className="modal-head">
              <h2>Переназначение жалобы №{reassignId}</h2>
              <button type="button" className="btn btn-small" onClick={() => setReassignId(null)}>
                Закрыть
              </button>
            </div>
            <div className="modal-body">
              <form onSubmit={(e) => { e.preventDefault(); handleReassignSubmit(); }}>
                <div className="field">
                  <label>Инспектор <span className="muted">(обязательно)</span></label>
                  <select
                    value={reassignWorkerId ?? ''}
                    onChange={(e) => setReassignWorkerId(e.target.value ? Number(e.target.value) : null)}
                    required
                  >
                    <option value="">Выберите сотрудника</option>
                    {inspectors.map((u) => (
                      <option key={u.user_id} value={u.user_id}>
                        {u.full_name} ({u.email})
                      </option>
                    ))}
                  </select>
                  <span className="hint">Текущий исполнитель: {items.find((c) => c.complaint_id === reassignId)?.worker_name || 'не назначен'}</span>
                </div>
                <div className="field">
                  <label>Причина переназначения <span className="muted">(необязательно)</span></label>
                  <textarea
                    rows={3}
                    value={reassignReason}
                    onChange={(e) => setReassignReason(e.target.value)}
                    placeholder="Укажите, почему жалобу передаёте другому сотруднику..."
                  />
                </div>
                <div className="form-actions">
                  <button type="button" className="btn btn-small" onClick={() => setReassignId(null)} disabled={reassignBusy}>
                    Отмена
                  </button>
                  <button type="submit" className="btn btn-primary" disabled={reassignBusy || !reassignWorkerId}>
                    {reassignBusy ? 'Переназначаем…' : 'Переназначить'}
                  </button>
                </div>
              </form>
            </div>
          </div>
        </div>
      )}

    </div>
  );
}



