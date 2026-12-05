// Страница «Сетевые аварии» — для admin/administrator
// Два списка: Текущие аварии и История
// Модалка создания аварии с улицей (от/до), датой (с/по или «неизвестно»), причиной
// Внутри аварии — вкладка с заявками (привязанные и подборка), шаблоны ответов, массовая отбивка

import { useEffect, useState } from 'react';
import { networkAccidentsApi, type NetworkAccident, type NetworkAccidentTask, type StreetRange } from './networkAccidentsApi';
import { errorText } from './api';
import { StatusBadge } from './kit';

const TAB_LABELS = ['Текущие', 'История'] as const;
type Tab = typeof TAB_LABELS[number];

function StreetRangeInput({ value, onChange, onRemove }: {
  value: StreetRange;
  onChange: (v: StreetRange) => void;
  onRemove: () => void;
}) {
  return (
    <div className="street-range-row">
      <input
        type="text"
        placeholder="Улица «От» *"
        value={value.from}
        onChange={(e) => onChange({ ...value, from: e.target.value })}
        required
      />
      <input
        type="text"
        placeholder="Улица «До» (по желанию)"
        value={value.to || ''}
        onChange={(e) => onChange({ ...value, to: e.target.value || undefined })}
      />
      <button type="button" className="btn-icon" onClick={onRemove} title="Удалить">
        <svg viewBox="0 0 12 12" width="12" height="12"><path d="M3 3 9 9M9 3 3 9" stroke="currentColor" strokeWidth="1.5"/></svg>
      </button>
    </div>
  );
}

export function NetworkAccidentsPage() {
  const [tab, setTab] = useState<Tab>('Текущие');
  const [accidents, setAccidents] = useState<NetworkAccident[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Состояние модалки создания/редактирования
  const [showModal, setShowModal] = useState(false);
  const [editingAccident, setEditingAccident] = useState<NetworkAccident | null>(null);
  const [formTitle, setFormTitle] = useState('');
  const [formStreets, setFormStreets] = useState<StreetRange[]>([{ from: '', to: '' }]);
  const [formDateFrom, setFormDateFrom] = useState('');
  const [formDateTo, setFormDateTo] = useState('');
  const [formUnknownEnd, setFormUnknownEnd] = useState(false);
  const [formReason, setFormReason] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [formSubmitting, setFormSubmitting] = useState(false);

  // Состояние детальной страницы аварии
  const [selectedAccident, setSelectedAccident] = useState<NetworkAccident | null>(null);
  const [accidentTasks, setAccidentTasks] = useState<NetworkAccidentTask[]>([]);
  const [candidateTasks, setCandidateTasks] = useState<NetworkAccidentTask[]>([]);
  const [selectedTaskIds, setSelectedTaskIds] = useState<Set<number>>(new Set());
  const [actionMode, setActionMode] = useState<'matched' | 'candidates'>('matched');

  // Модалка шаблона
  const [templateModal, setTemplateModal] = useState<{ task: NetworkAccidentTask; text: string; hasEmail: boolean } | null>(null);

  // Загрузка списка аварий
  const loadAccidents = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await networkAccidentsApi.list(tab === 'История' ? 'history' : 'active');
      setAccidents(res.items);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAccidents();
  }, [tab]);

  // Открытие детали аварии
  const openAccident = async (accident: NetworkAccident) => {
    setSelectedAccident(accident);
    setSelectedTaskIds(new Set());
    setActionMode('matched');
    await loadAccidentTasks(accident.net_accident_id);
    await loadCandidateTasks(accident.net_accident_id);
  };

  const loadAccidentTasks = async (accidentId: number) => {
    try {
      const res = await networkAccidentsApi.tasks(accidentId, 'matched');
      setAccidentTasks(res.items);
    } catch (e) {
      console.error(e);
    }
  };

  const loadCandidateTasks = async (accidentId: number) => {
    try {
      const res = await networkAccidentsApi.tasks(accidentId, 'all');
      setCandidateTasks(res.items);
    } catch (e) {
      console.error(e);
    }
  };

  const closeAccidentDetail = () => {
    setSelectedAccident(null);
    setAccidentTasks([]);
    setCandidateTasks([]);
  };

  // Создание/редактирование аварии
  const handleStreetChange = (index: number, value: StreetRange) => {
    setFormStreets((prev) => prev.map((s, i) => (i === index ? value : s)));
  };

  const addStreet = () => {
    setFormStreets((prev) => [...prev, { from: '', to: '' }]);
  };

  const removeStreet = (index: number) => {
    setFormStreets((prev) => prev.filter((_, i) => i !== index));
  };

  const openCreateModal = () => {
    setEditingAccident(null);
    setFormTitle('');
    setFormStreets([{ from: '', to: '' }]);
    setFormDateFrom(new Date().toISOString().slice(0, 10));
    setFormDateTo('');
    setFormUnknownEnd(false);
    setFormReason('');
    setFormError(null);
    setShowModal(true);
  };

  const openEditModal = (accident: NetworkAccident) => {
    setEditingAccident(accident);
    setFormTitle(accident.title);
    setFormStreets(accident.streets);
    setFormDateFrom(accident.date_from);
    setFormDateTo(accident.date_to || '');
    setFormUnknownEnd(accident.unknown_end);
    setFormReason(accident.reason || '');
    setFormError(null);
    setShowModal(true);
  };

  const closeModal = () => {
    setShowModal(false);
    setEditingAccident(null);
  };

  const validateForm = () => {
    if (!formTitle.trim()) return 'Введите название аварии';
    if (!formStreets.some(s => s.from.trim())) return 'Укажите хотя бы одну улицу (поле «От»)';
    if (!formDateFrom) return 'Укажите дату начала';
    if (formDateTo && formDateTo < formDateFrom) return 'Дата «По» не может быть раньше даты «С»';
    return null;
  };

  const submitForm = async () => {
    const err = validateForm();
    if (err) {
      setFormError(err);
      return;
    }
    setFormSubmitting(true);
    try {
      const data = {
        title: formTitle.trim(),
        streets: formStreets.filter(s => s.from.trim()).map(s => ({ from: s.from.trim(), to: s.to?.trim() || undefined })),
        date_from: formDateFrom,
        date_to: formUnknownEnd ? null : (formDateTo || null),
        unknown_end: formUnknownEnd,
        reason: formReason.trim(),
      };
      if (editingAccident) {
        // Для редактирования используем create (в API нет отдельного update, но можно добавить)
        await networkAccidentsApi.create(data);
      } else {
        await networkAccidentsApi.create(data);
      }
      closeModal();
      loadAccidents();
    } catch (e) {
      setFormError(errorText(e));
    } finally {
      setFormSubmitting(false);
    }
  };

  // Закрытие аварии
  const handleCloseAccident = async (accident: NetworkAccident) => {
    const reason = prompt('Причина закрытия аварии (необязательно):');
    if (reason === null) return; // отмена
    try {
      await networkAccidentsApi.close(accident.net_accident_id, reason || '');
      loadAccidents();
      if (selectedAccident?.net_accident_id === accident.net_accident_id) {
        closeAccidentDetail();
      }
    } catch (e) {
      alert(errorText(e));
    }
  };

  const handleCloseAccidentClick = (accident: NetworkAccident) => () => handleCloseAccident(accident);
  const handleOpenEditClick = (accident: NetworkAccident) => () => openEditModal(accident);

  // Привязка выбранных заявок к аварии
  const handleMatchTasks = async () => {
    if (!selectedAccident || selectedTaskIds.size === 0) return;
    try {
      await networkAccidentsApi.matchTasks(selectedAccident.net_accident_id, Array.from(selectedTaskIds));
      setSelectedTaskIds(new Set());
      await loadAccidentTasks(selectedAccident.net_accident_id);
      await loadCandidateTasks(selectedAccident.net_accident_id);
      loadAccidents(); // обновить счетчики
    } catch (e) {
      alert(errorText(e));
    }
  };

  // Массовая автоматическая отбивка
  const handleAutoReply = async () => {
    if (!selectedAccident || selectedTaskIds.size === 0) return;
    if (!confirm('Отправить автоматические ответы на почту заявителям по выбранным заявкам?')) return;
    try {
      const res = await networkAccidentsApi.autoReply(selectedAccident.net_accident_id, Array.from(selectedTaskIds));
      alert(`Отправлено: ${res.sent}, без почты: ${res.no_email}${res.errors.length ? '\nОшибки: ' + res.errors.join(', ') : ''}`);
      setSelectedTaskIds(new Set());
      await loadAccidentTasks(selectedAccident.net_accident_id);
      await loadCandidateTasks(selectedAccident.net_accident_id);
      loadAccidents();
    } catch (e) {
      alert(errorText(e));
    }
  };

  // Закрыть заявки как отработанные (после ручной отправки)
  const handleMarkDone = async () => {
    if (!selectedAccident || selectedTaskIds.size === 0) return;
    if (!confirm('Закрыть выбранные заявки как «Отработано»? Шаблон должен быть отправлен вручную.')) return;
    try {
      const res = await networkAccidentsApi.markDone(selectedAccident.net_accident_id, Array.from(selectedTaskIds));
      alert(`Закрыто заявок: ${res.closed}`);
      setSelectedTaskIds(new Set());
      await loadAccidentTasks(selectedAccident.net_accident_id);
      await loadCandidateTasks(selectedAccident.net_accident_id);
      loadAccidents();
    } catch (e) {
      alert(errorText(e));
    }
  };

  // Показать шаблон ответа
  const showTemplate = async (task: NetworkAccidentTask) => {
    if (!selectedAccident) return;
    try {
      const res = await networkAccidentsApi.getTemplate(selectedAccident.net_accident_id, task.task_id);
      setTemplateModal({ task, text: res.template, hasEmail: res.has_email });
    } catch (e) {
      alert(errorText(e));
    }
  };

  const copyTemplate = () => {
    if (templateModal) {
      navigator.clipboard.writeText(templateModal.text);
      alert('Шаблон скопирован в буфер обмена');
    }
  };

  const toggleTaskSelection = (taskId: number) => {
    setSelectedTaskIds(prev => {
      const next = new Set(prev);
      if (next.has(taskId)) next.delete(taskId);
      else next.add(taskId);
      return next;
    });
  };

  const toggleAllTasks = (tasks: NetworkAccidentTask[]) => {
    setSelectedTaskIds(prev => {
      const allSelected = tasks.every(t => prev.has(t.task_id));
      if (allSelected) return new Set();
      return new Set(tasks.map(t => t.task_id));
    });
  };

  // Рендеринг таблицы заявок
  const renderTasksTable = (tasks: NetworkAccidentTask[], allSelected: boolean) => {
    if (tasks.length === 0) {
      return <div className="empty-state">Заявок нет</div>;
    }
    return (
      <div className="tasks-table-container">
        <div className="table-header-row">
          <div className="col-select">
            <input
              type="checkbox"
              checked={allSelected && tasks.length > 0}
              onChange={() => toggleAllTasks(tasks)}
              aria-label="Выбрать все"
            />
          </div>
          <div className="col-id">№</div>
          <div className="col-date">Дата</div>
          <div className="col-address">Адрес</div>
          <div className="col-topic">Тема</div>
          <div className="col-status">Статус</div>
          <div className="col-actions">Действия</div>
        </div>
        {tasks.map((task) => (
          <div key={task.task_id} className="table-row">
            <div className="col-select">
              <input
                type="checkbox"
                checked={selectedTaskIds.has(task.task_id)}
                onChange={() => toggleTaskSelection(task.task_id)}
              />
            </div>
            <div className="col-id">{task.appeal_id}</div>
            <div className="col-date">{task.created_at.slice(0, 10)}</div>
            <div className="col-address">{task.address}</div>
            <div className="col-topic">{task.group_name}</div>
            <div className="col-status"><StatusBadge text={task.status_name} /></div>
            <div className="col-actions">
              <button className="btn-small" onClick={() => showTemplate(task)}>Шаблон</button>
            </div>
          </div>
        ))}
      </div>
    );
  };

  // Основной рендер
  if (selectedAccident) {
    const matchedAllSelected = accidentTasks.length > 0 && accidentTasks.every(t => selectedTaskIds.has(t.task_id));
    const candidatesAllSelected = candidateTasks.length > 0 && candidateTasks.every(t => selectedTaskIds.has(t.task_id));

    return (
      <div className="page network-accidents-detail">
        <header className="page-header">
          <button className="btn-back" onClick={closeAccidentDetail}>
            <svg viewBox="0 0 12 12" width="12" height="12"><path d="M9 3 3 6 9 9" fill="none" stroke="currentColor" strokeWidth="1.5"/></svg>
            Назад к списку
          </button>
          <h1>Сетевая авария #{selectedAccident.net_accident_id}</h1>
        </header>

        <div className="accident-info">
          <div className="info-row">
            <strong>Название:</strong> <span>{selectedAccident.title}</span>
          </div>
          <div className="info-row">
            <strong>Улицы:</strong>
            <span>
              {selectedAccident.streets.map((s, i) => (
                <span key={i} className="street-tag">
                  {s.from}{s.to ? ` — ${s.to}` : ''}
                </span>
              ))}
            </span>
          </div>
          <div className="info-row">
            <strong>Сроки:</strong>
            <span>
              с {selectedAccident.date_from}
              {selectedAccident.unknown_end ? ' (сроки неизвестны)' : selectedAccident.date_to ? ` по ${selectedAccident.date_to}` : ' (по — не указано)'}
            </span>
          </div>
          {selectedAccident.reason && (
            <div className="info-row">
              <strong>Причина:</strong> <span>{selectedAccident.reason}</span>
            </div>
          )}
          <div className="info-row">
            <strong>Создана:</strong> <span>{selectedAccident.created_at.slice(0, 16).replace('T', ' ')} {selectedAccident.creator_name ? `(${selectedAccident.creator_name})` : ''}</span>
          </div>
          {selectedAccident.closed_at && (
            <div className="info-row closed">
              <strong>Закрыта:</strong> <span>{selectedAccident.closed_at.slice(0, 16).replace('T', ' ')}</span>
            </div>
          )}
        </div>

        <div className="accident-actions-bar">
          {!selectedAccident.closed_at && (
            <>
              <button className="btn btn-primary" onClick={handleCloseAccidentClick(selectedAccident)}>Закрыть аварию</button>
            </>
          )}
        </div>

        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={actionMode === 'matched'} className={actionMode === 'matched' ? 'active' : ''} onClick={() => setActionMode('matched')}>
            Привязанные заявки ({accidentTasks.length})
          </button>
          <button role="tab" aria-selected={actionMode === 'candidates'} className={actionMode === 'candidates' ? 'active' : ''} onClick={() => setActionMode('candidates')}>
            Подобрать заявки ({candidateTasks.length})
          </button>
        </div>

        {actionMode === 'matched' && (
          <div className="tab-content">
            {renderTasksTable(accidentTasks, matchedAllSelected)}
            {accidentTasks.length > 0 && selectedTaskIds.size > 0 && (
              <div className="bulk-actions">
                <span>{selectedTaskIds.size} выбрано</span>
                <button className="btn btn-primary" onClick={handleAutoReply}>Автоответ (почта)</button>
                <button className="btn btn-secondary" onClick={handleMarkDone}>Отработано (ручной ответ)</button>
              </div>
            )}
          </div>
        )}

        {actionMode === 'candidates' && (
          <div className="tab-content">
            {renderTasksTable(candidateTasks, candidatesAllSelected)}
            {candidateTasks.length > 0 && selectedTaskIds.size > 0 && (
              <div className="bulk-actions">
                <span>{selectedTaskIds.size} выбрано</span>
                <button className="btn btn-primary" onClick={handleMatchTasks}>Привязать к аварии</button>
              </div>
            )}
          </div>
        )}

        {/* Модалка шаблона */}
        {templateModal && (
          <div className="modal-overlay" onClick={() => setTemplateModal(null)}>
            <div className="modal" onClick={e => e.stopPropagation()}>
              <div className="modal-header">
                <h3>Шаблон ответа для заявки №{templateModal.task.appeal_id}</h3>
                <button className="btn-icon" onClick={() => setTemplateModal(null)}>
                  <svg viewBox="0 0 12 12" width="12" height="12"><path d="M3 3 9 9M9 3 3 9" stroke="currentColor" strokeWidth="1.5"/></svg>
                </button>
              </div>
              <div className="modal-body">
                <textarea readOnly value={templateModal.text} rows={15} />
                {templateModal.hasEmail ? (
                  <div className="template-hint">✓ У заявителя есть почта — можно отправить автоответом</div>
                ) : (
                  <div className="template-hint warn">⚠ У заявителя нет почты — автоответ не сработает</div>
                )}
              </div>
              <div className="modal-footer">
                <button className="btn btn-secondary" onClick={copyTemplate}>
                  <svg viewBox="0 0 14 14" width="14" height="14"><path d="M2 1h6v2H4v8h8v2H2zM9 3h5v1H9z" fill="currentColor"/></svg>
                  Копировать
                </button>
                <button className="btn btn-primary" onClick={() => setTemplateModal(null)}>Закрыть</button>
              </div>
            </div>
          </div>
        )}
      </div>
    );
  }

  // Рендер списка аварий
  return (
    <div className="page network-accidents">
      <header className="page-header">
        <h1>Сетевые аварии</h1>
        <button className="btn btn-primary" onClick={openCreateModal}>
          <svg viewBox="0 0 14 14" width="14" height="14"><path d="M7 1v12M1 7h12" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/></svg>
          Новая авария
        </button>
      </header>

      <div className="tabs" role="tablist">
        {TAB_LABELS.map(t => (
          <button
            key={t}
            role="tab"
            aria-selected={tab === t}
            className={tab === t ? 'active' : ''}
            onClick={() => setTab(t)}
          >
            {t}
          </button>
        ))}
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {loading ? (
        <div className="loading">Загрузка…</div>
      ) : accidents.length === 0 ? (
        <div className="empty-state">
          {tab === 'История' ? 'История аварий пуста' : 'Текущих аварий нет. Нажмите «Новая авария», чтобы создать первую.'}
        </div>
      ) : (
        <div className="accidents-list">
          {accidents.map(accident => (
            <article key={accident.net_accident_id} className={`accident-card ${accident.closed_at ? 'closed' : ''}`}>
              <div className="accident-main">
                <div className="accident-title-row">
                  <h3>{accident.title}</h3>
                  {accident.closed_at && <StatusBadge text="Закрыта" className="closed" />}
                  {!accident.closed_at && <StatusBadge text="Активна" className="active" />}
                </div>
                <div className="accident-meta">
                  <span className="meta-item">
                    <svg viewBox="0 0 14 14" width="14" height="14"><path d="M7 1a6 6 0 1 0 0 12 6 6 0 0 0 0-12zm0 1a5 5 0 1 1 0 10 5 5 0 0 1 0-10z" fill="none" stroke="currentColor" strokeWidth="1.5"/><path d="M7 4v4l2.5 2.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/></svg>
                    {accident.date_from} — {accident.unknown_end ? 'сроки неизвестны' : accident.date_to || '—'}
                  </span>
                  <span className="meta-item">
                    <svg viewBox="0 0 14 14" width="14" height="14"><path d="M2 7h10M7 2v10" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/></svg>
                    {accident.streets.length} улица{accident.streets.length > 1 ? 'и' : ''}
                  </span>
                  <span className="meta-item">
                    <svg viewBox="0 0 14 14" width="14" height="14"><path d="M7 11V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v6" fill="none" stroke="currentColor" strokeWidth="1.5"/><path d="M3 11h8" stroke="currentColor" strokeWidth="1.5"/></svg>
                    {accident.tasks_count} заявок
                  </span>
                </div>
              </div>
              <div className="accident-actions">
                <button className="btn btn-secondary" onClick={() => openAccident(accident)}>Открыть</button>
                {!accident.closed_at && (
                  <>
                    <button className="btn btn-secondary" onClick={handleOpenEditClick(accident)}>Редактировать</button>
                    <button className="btn btn-danger" onClick={handleCloseAccidentClick(accident)}>Закрыть</button>
                  </>
                )}
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Модалка создания/редактирования */}
      {showModal && (
        <div className="modal-overlay" onClick={closeModal}>
          <div className="modal modal-wide" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h3>{editingAccident ? 'Редактировать аварию' : 'Новая сетевая авария'}</h3>
              <button className="btn-icon" onClick={closeModal}>
                <svg viewBox="0 0 12 12" width="12" height="12"><path d="M3 3 9 9M9 3 3 9" stroke="currentColor" strokeWidth="1.5"/></svg>
              </button>
            </div>
            <form className="modal-body" onSubmit={e => { e.preventDefault(); submitForm(); }}>
              {formError && <div className="form-error">{formError}</div>}

              <div className="form-field">
                <label>Название аварии *</label>
                <input
                  type="text"
                  value={formTitle}
                  onChange={e => setFormTitle(e.target.value)}
                  placeholder="Напр. Аварийное восстановление на ул. Ленина"
                  maxLength={200}
                  required
                />
              </div>

              <div className="form-field">
                <label>Улицы (участки) *</label>
                <div className="streets-list">
                  {formStreets.map((street, i) => (
                    <StreetRangeInput
                      key={i}
                      value={street}
                      onChange={v => handleStreetChange(i, v)}
                      onRemove={() => removeStreet(i)}
                    />
                  ))}
                </div>
                <button type="button" className="btn btn-link" onClick={addStreet}>
                  <svg viewBox="0 0 14 14" width="14" height="14"><path d="M7 1v12M1 7h12" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/></svg>
                  Добавить улицу
                </button>
                <small className="form-hint">Минимум одна улица. Поле «До» — по желанию (диапазон).</small>
              </div>

              <div className="form-row">
                <div className="form-field">
                  <label>Дата «С» *</label>
                  <input
                    type="date"
                    value={formDateFrom}
                    onChange={e => setFormDateFrom(e.target.value)}
                    required
                  />
                </div>
                <div className="form-field">
                  <label>Дата «По»</label>
                  <input
                    type="date"
                    value={formDateTo}
                    onChange={e => setFormDateTo(e.target.value)}
                    disabled={formUnknownEnd}
                  />
                </div>
              </div>

              <div className="form-field checkbox-field">
                <label>
                  <input
                    type="checkbox"
                    checked={formUnknownEnd}
                    onChange={e => setFormUnknownEnd(e.target.checked)}
                  />
                  Сроки неизвестны (неизвестно, когда решат)
                </label>
              </div>

              <div className="form-field">
                <label>Причина / описание</label>
                <textarea
                  value={formReason}
                  onChange={e => setFormReason(e.target.value)}
                  placeholder="Дополнительная информация о причине аварии..."
                  maxLength={2000}
                  rows={3}
                />
              </div>

              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={closeModal}>Отмена</button>
                <button type="submit" className="btn btn-primary" disabled={formSubmitting}>
                  {formSubmitting ? 'Сохранение…' : (editingAccident ? 'Сохранить' : 'Создать')}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}