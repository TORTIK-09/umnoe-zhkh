// Спека 4, часть 1: карточка заявки — полный текст, история и письма. Открывается кнопкой
// «Подробнее» из любого списка: <TaskCardDialog taskId={…} onClose={…} />.
import type { ReactNode } from 'react';
import { ChevronDown, MapPin } from 'lucide-react';
import { useApi } from '../../state';
import { tasksApi } from './api';
import type { Task, TaskCard, TaskVisit } from './api';
import { BigButton, DaysLeft, Dialog, LoadingLine, Mark, Notice, PointsBadge, SeverityBadge, countDays, dayWords, weekdayWords } from './kit';
import { LetterTemplateBlock } from './LetterTemplate';
import { HouseHistoryBlock } from './HouseHistory';
import './request-journal.css';

/** Пометки заявки словами — одинаковые в списке и в карточке. */
export function TaskMarks({ t }: { t: Task }) {
  return (
    <>
      {t.pinned && <Mark tone="warn">Закреплена</Mark>}
      {t.repeat_appeal && <Mark tone="warn">Повторное обращение</Mark>}
      {t.self_answer && <Mark>Отвечаем сами</Mark>}
      {t.stale && <Mark tone="warn">Проверьте, актуально ли</Mark>}
    </>
  );
}

/** Строка про норматив: «По нормативу — устранить немедленно (короткое замыкание). Источник». */
export function NormLine({ t }: { t: Task }) {
  if (!t.norm) return null;
  return (
    <p className="tk-line">
      По нормативу — устранить {t.norm.label} ({t.norm.what}). <span className="tk-soft">{t.norm.source}</span>
    </p>
  );
}

/** Выезд одной строкой: «не решена: выдано предписание», «назначен на 19 ноября». */
function visitWords(v: TaskVisit, overdueDays: number): string {
  if (v.outcome) {
    const when = dayWords(v.arrived_at || v.planned_for);
    const what = v.outcome_name || (v.outcome === 'solved' ? 'проблема решена' : 'не решена');
    return `${when} — ${what}${v.note ? `: ${v.note}` : ''}`;
  }
  if (!v.planned_for) return 'дата не назначена';
  return `назначен на ${dayWords(v.planned_for)} (${weekdayWords(v.planned_for)})${overdueDays > 0 ? ` — эта дата прошла ${countDays(overdueDays)} назад` : ''}`;
}

export function taskTitle(task: Task) {
  const title = task.norm?.what || task.group_name || 'Заявка';
  return title.charAt(0).toUpperCase() + title.slice(1);
}

function RequestHistory({ c }: { c: TaskCard }) {
  const visits = c.visits ?? [];
  return (
    <div className="tk-card-full">
      <div className="tk-badges">
        <PointsBadge points={c.points} kind={c.class} />
        <TaskMarks t={c} />
      </div>
      <dl className="tk-facts">
        <dt>Округ</dt>
        <dd>{c.municipality || 'не указан'}</dd>
        {c.district && (
          <>
            <dt>Район</dt>
            <dd>{c.district}</dd>
          </>
        )}
        <dt>Тема</dt>
        <dd>{c.group_name}</dd>
        <dt>Поступила</dt>
        <dd>{dayWords(c.created_at, true)}</dd>
        {c.uk_name && (
          <>
            <dt>Управляющая компания</dt>
            <dd>{c.uk_name}</dd>
          </>
        )}
        {c.assignee && (
          <>
            <dt>Инспектор</dt>
            <dd>{c.assignee}</dd>
          </>
        )}
        {visits.length > 0 ? null : c.visited_at ? (
          <>
            <dt>Выезд</dt>
            <dd>состоялся {dayWords(c.visited_at)}</dd>
          </>
        ) : c.visit_due ? (
          <>
            <dt>Выезд</dt>
            <dd>
              желателен до {dayWords(c.visit_due)} ({weekdayWords(c.visit_due)})
            </dd>
          </>
        ) : null}
      </dl>
      {c.unknown_text && <p className="tk-why">{c.unknown_text}</p>}
      {c.why && (
        <p className="tk-why">
          <b>Почему здесь:</b> {c.why}
        </p>
      )}
      <NormLine t={c} />
      {c.evidence && (
        <p className="tk-line">
          <b>На что обратила внимание система:</b> «{c.evidence}»
        </p>
      )}
      {c.cant_comment && (
        <p className="tk-line">
          <b>Инспектор сообщил «не успеваю»{c.cant_at ? ` ${dayWords(c.cant_at)}` : ''}:</b> {c.cant_comment}
        </p>
      )}
      {c.result_text && !(c.repeat_visit && c.last_note === c.result_text) && (
        <p className="tk-line">
          <b>Что сделано:</b> {c.result_text}
        </p>
      )}
      {c.close_reason && (
        <p className="tk-line">
          <b>Причина закрытия:</b> {c.close_reason}
        </p>
      )}

      <h3>Выезды</h3>
      {visits.length ? (
        <ol className="tk-visits">
          {visits.map((v, i) => (
            <li key={`${v.no}:${i}`}>
              <b>Выезд {v.no}</b> — {visitWords(v, i === visits.length - 1 ? c.visit_overdue_days : 0)}
            </li>
          ))}
        </ol>
      ) : (
        <p className="tk-line">Выездов пока не было: заявку ещё не взяли в работу.</p>
      )}

      <h3>История</h3>
      {c.history.length ? (
        <ol className="tk-timeline">
          {c.history.map((e, i) => (
            <li key={i}>
              <span className="tk-timeline-day">{dayWords(e.day)}</span>
              <span>
                <b>{e.name}</b>
                {e.to ? ` — кому: ${e.to}` : ''} — {e.who}
                {e.reason ? ` — ${e.reason}` : ''}
              </span>
            </li>
          ))}
        </ol>
      ) : (
        <p className="tk-line">Записей пока нет.</p>
      )}

      <h3>Письма</h3>
      {c.letters.length ? (
        <ul className="tk-letters">
          {c.letters.map((l, i) => (
            <li key={i}>
              <b>{l.to_name}</b> — {l.sent_at ? `отправлено ${dayWords(l.sent_at)}` : 'письмо ещё не отправлено'}
              {l.answer_until ? `, ответ ждём до ${dayWords(l.answer_until)}` : ''}. Ответ: <b>{l.reply_name || 'нет ответа'}</b>
              {l.reply_at ? ` (${dayWords(l.reply_at)})` : ''}.
            </li>
          ))}
        </ul>
      ) : (
        <p className="tk-line">Писем по этой заявке не было.</p>
      )}
    </div>
  );
}

/** Окно с карточкой заявки. */
export function TaskCardDialog({ taskId, title, onClose, actions, templates }: {
  /** показать «Шаблон сообщения» (только администратору и только пока заявка на рассмотрении) */
  templates?: boolean;
  taskId: number;
  title?: string;
  onClose: () => void;
  actions?: (task: TaskCard) => ReactNode;
}) {
  const q = useApi(() => tasksApi.card(taskId), [taskId], taskId);
  const task = q.data;
  const taskActions = task && actions?.(task);
  return (
    <Dialog title={task ? taskTitle(task) : title || 'Заявка'} onClose={onClose} wide>
      <div className="request-sheet">
        {task ? (
          <>
            <div className="request-address-tag">
              <span className="request-address-icon"><MapPin size={22} aria-hidden="true" /></span>
              <strong>{task.address || task.municipality || 'Адрес не указан'}</strong>
              <span className="request-address-number">№ {task.task_id}</span>
            </div>
            <dl className="request-sheet-facts">
              <div>
                <dt>Серьёзность</dt>
                <dd><SeverityBadge level={task.severity} name={task.severity_name} /></dd>
              </div>
              <div>
                <dt>Состояние</dt>
                <dd className="request-row-status" data-in-work={task.status === 'in_work'}>{task.status_name}</dd>
              </div>
              <div>
                <dt>Срок ответа</dt>
                <dd>
                  {task.due_at ? <time dateTime={task.due_at}>До {dayWords(task.due_at, true)}</time> : 'Срок не назначен'}
                  <DaysLeft days={task.days_left} />
                </dd>
              </div>
              {task.visit_planned && (
                <div>
                  <dt>{task.repeat_visit ? 'Повторный выезд' : 'Выезд'}</dt>
                  <dd><time dateTime={task.visit_planned}>{dayWords(task.visit_planned)}, {weekdayWords(task.visit_planned)}</time></dd>
                </div>
              )}
            </dl>
            <div className="request-sheet-work" data-actions={Boolean(taskActions)}>
              <section className="request-appeal-text">
                <h3>Текст обращения</h3>
                <p className="tk-fulltext">{task.excerpt || 'Текст обращения пуст.'}</p>
                {task.repeat_visit && task.last_note && <p className="tk-lastnote"><b>В прошлый раз:</b> {task.last_note}</p>}
              </section>
              {taskActions && (
                <section className="request-sheet-actions">
                  <h3>Действия по заявке</h3>
                  {taskActions}
                </section>
              )}
            </div>
            {templates && task.status === 'review' && (
              <details className="request-sheet-details">
                <summary tabIndex={0}>
                  Шаблон сообщения <ChevronDown size={20} aria-hidden="true" />
                </summary>
                <LetterTemplateBlock taskId={task.task_id} />
              </details>
            )}
            {task.house_id !== null && (
              <details className="request-sheet-details">
                <summary tabIndex={0}>
                  История заявок дома <ChevronDown size={20} aria-hidden="true" />
                </summary>
                <HouseHistoryBlock houseId={task.house_id} currentId={task.task_id} />
              </details>
            )}
            <details className="request-sheet-details" open={!taskActions}>
              <summary tabIndex={0}>
                Подробности и история <ChevronDown size={20} aria-hidden="true" />
              </summary>
              <RequestHistory c={task} />
            </details>
          </>
        ) : q.error ? (
          <Notice kind="error" action={<BigButton onClick={q.reload}>Повторить</BigButton>}>{q.error}</Notice>
        ) : (
          <LoadingLine>Загружаем заявку…</LoadingLine>
        )}
      </div>
    </Dialog>
  );
}
