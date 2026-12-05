// Вкладка «Аварийные обращения» — заявки, привязанные к сетевым авариям
// Доступна admin/administrator перед вкладкой «Не по теме»

import { useEffect, useMemo, useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useApi } from '../../state';
import { networkAccidentsApi, type NetworkAccident, type NetworkAccidentTask } from './networkAccidentsApi';
import { BigButton, LoadingLine, Notice, StatusBadge } from './kit';
import { errorText } from './api';
import type { TaskTabProps } from './kit';

type AccidentTabMode = 'list' | 'detail';

export function AccidentTasks({ onChanged }: TaskTabProps) {
  const nav = useNavigate();
  const [mode, setMode] = useState<AccidentTabMode>('list');
  const [selectedAccident, setSelectedAccident] = useState<NetworkAccident | null>(null);
  const [accidentTasks, setAccidentTasks] = useState<NetworkAccidentTask[]>([]);
  const [selectedTaskIds, setSelectedTaskIds] = useState<Set<number>>(new Set());
  const [tasksError, setTasksError] = useState<string | null>(null);

  // Загрузка списка аварий
  const accidents = useApi(() => networkAccidentsApi.list('active'), []);

  // Загрузка заявок для выбранной аварии
  useEffect(() => {
    if (!selectedAccident) {
      setAccidentTasks([]);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const res = await networkAccidentsApi.tasks(selectedAccident.net_accident_id, 'matched');
        if (!cancelled) {
          setAccidentTasks(res.items);
          setSelectedTaskIds(new Set());
        }
      } catch (e) {
        if (!cancelled) setTasksError(errorText(e));
      }
    })();
    return () => { cancelled = true; };
  }, [selectedAccident]);

  const openAccident = (accident: NetworkAccident) => {
    setSelectedAccident(accident);
    setMode('detail');
  };

  const closeDetail = () => {
    setSelectedAccident(null);
    setMode('list');
    setSelectedTaskIds(new Set());
  };

  const handleMatchTasks = async () => {
    if (!selectedAccident || selectedTaskIds.size === 0) return;
    try {
      await networkAccidentsApi.matchTasks(selectedAccident.net_accident_id, Array.from(selectedTaskIds));
      setSelectedTaskIds(new Set());
      // перезагрузим данные аварии
      onChanged();
    } catch (e) {
      alert(errorText(e));
    }
  };

  const handleAutoReply = async () => {
    if (!selectedAccident || selectedTaskIds.size === 0) return;
    if (!confirm('Отправить автоматические ответы на почту заявителям по выбранным заявкам?')) return;
    try {
      const res = await networkAccidentsApi.autoReply(selectedAccident.net_accident_id, Array.from(selectedTaskIds));
      alert(`Отправлено: ${res.sent}, без почты: ${res.no_email}${res.errors.length ? '\nОшибки: ' + res.errors.join(', ') : ''}`);
      setSelectedTaskIds(new Set());
      onChanged();
    } catch (e) {
      alert(errorText(e));
    }
  };

  const handleMarkDone = async () => {
    if (!selectedAccident || selectedTaskIds.size === 0) return;
    if (!confirm('Закрыть выбранные заявки как «Отработано»? Шаблон должен быть отправлен вручную.')) return;
    try {
      const res = await networkAccidentsApi.markDone(selectedAccident.net_accident_id, Array.from(selectedTaskIds));
      alert(`Закрыто заявок: ${res.closed}`);
      setSelectedTaskIds(new Set());
      onChanged();
    } catch (e) {
      alert(errorText(e));
    }
  };

  const toggleTask = (id: number) => {
    setSelectedTaskIds(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleAll = () => {
    setSelectedTaskIds(prev =>
      prev.size === accidentTasks.length && accidentTasks.length > 0
        ? new Set()
        : new Set(accidentTasks.map(t => t.task_id))
    );
  };

  // Список аварий
  if (mode === 'list') {
    if (accidents.error) {
      return <Notice kind="error" action={<BigButton onClick={accidents.reload}>Повторить</BigButton>}>{accidents.error}</Notice>;
    }
    if (!accidents.data) return <LoadingLine>Загружаем аварии…</LoadingLine>;

    return (
      <div className="tk tk-accident-tasks">
        <div className="accidents-table" role="grid">
          <div className="accident-row header">
            <div className="col-id">№</div>
            <div className="col-title">Название / Причина</div>
            <div className="col-streets">Улицы</div>
            <div className="col-dates">Сроки</div>
            <div className="col-tasks">Заявок</div>
            <div className="col-actions"></div>
          </div>
          {accidents.data.items.length === 0 && (
            <div className="accident-row empty">
              <div className="col-title" style={{ gridColumn: '1 / -1' }}>
                Активных сетевых аварий нет. Создайте первую на странице <NavLink to="/network-accidents">«Сетевые аварии»</NavLink>.
              </div>
            </div>
          )}
          {accidents.data.items.map(accident => (
            <div key={accident.net_accident_id} className="accident-row">
              <div className="col-id">{accident.net_accident_id}</div>
              <div className="col-title">{accident.title}</div>
              <div className="col-streets">
                {accident.streets.map((s, i) => (
                  <span key={i} className="street-tag">{s.from}{s.to ? ` — ${s.to}` : ''}</span>
                ))}
              </div>
              <div className="col-dates">
                {accident.date_from}
                {accident.unknown_end ? ' (неизвестно)' : accident.date_to ? ` — ${accident.date_to}` : ''}
              </div>
              <div className="col-tasks">
                {accident.tasks_count > 0 ? (
                  <span className="task-count">{accident.tasks_count}</span>
                ) : (
                  <span className="task-count zero">—</span>
                )}
              </div>
              <div className="col-actions">
                <button className="btn-small" onClick={() => openAccident(accident)}>
                  Открыть
                </button>
                <NavLink to={`/network-accidents`} className="btn-small secondary">
                  В аварии
                </NavLink>
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  // Детальный просмотр заявок аварии
  if (!selectedAccident) return null;

  const allSelected = accidentTasks.length > 0 && accidentTasks.every(t => selectedTaskIds.has(t.task_id));

  return (
    <div className="tk tk-accident-tasks tk-accident-detail">
      <div className="detail-header">
        <button className="btn-back" onClick={closeDetail}>
          <svg viewBox="0 0 12 12" width="12" height="12"><path d="M9 3 3 6 9 9" fill="none" stroke="currentColor" strokeWidth="1.5"/></svg>
          Назад к авариям
        </button>
        <div className="accident-summary">
          <h2>#{selectedAccident.net_accident_id} {selectedAccident.title}</h2>
          <div className="summary-meta">
            <span>Улицы: {selectedAccident.streets.map(s => `${s.from}${s.to ? ` — ${s.to}` : ''}`).join(', ')}</span>
            <span>Сроки: {selectedAccident.date_from}{selectedAccident.unknown_end ? ' (неизвестно)' : selectedAccident.date_to ? ` — ${selectedAccident.date_to}` : ''}</span>
            <span>Заявок привязано: {selectedAccident.tasks_count}</span>
          </div>
        </div>
      </div>

      {tasksError && <Notice kind="error">{tasksError}</Notice>}

      <div className="tasks-table-container">
        <div className="table-header-row">
          <div className="col-select">
            <input
              type="checkbox"
              checked={allSelected && accidentTasks.length > 0}
              onChange={toggleAll}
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
        {accidentTasks.map((task) => (
          <div key={task.task_id} className="table-row">
            <div className="col-select">
              <input
                type="checkbox"
                checked={selectedTaskIds.has(task.task_id)}
                onChange={() => toggleTask(task.task_id)}
              />
            </div>
            <div className="col-id">{task.appeal_id}</div>
            <div className="col-date">{task.created_at.slice(0, 10)}</div>
            <div className="col-address">{task.address}</div>
            <div className="col-topic">{task.group_name}</div>
            <div className="col-status"><StatusBadge text={task.status_name} /></div>
            <div className="col-actions">
              <button className="btn-small" onClick={() => nav(`/tasks/${task.task_id}`)}>Открыть</button>
            </div>
          </div>
        ))}
        {accidentTasks.length === 0 && (
          <div className="empty-state">
            У этой аварии пока нет привязанных заявок. Откройте страницу «Сетевые аварии», чтобы подобрать и привязать заявки.
          </div>
        )}

        {accidentTasks.length > 0 && selectedTaskIds.size > 0 && (
          <div className="bulk-actions">
            <span>{selectedTaskIds.size} выбрано</span>
            <BigButton variant="primary" onClick={handleAutoReply}>Автоответ (почта)</BigButton>
            <BigButton variant="secondary" onClick={handleMarkDone}>Отработано (ручной ответ)</BigButton>
            <BigButton variant="secondary" onClick={handleMatchTasks}>Добавить ещё заявки</BigButton>
          </div>
        )}
      </div>
    </div>
  );
}