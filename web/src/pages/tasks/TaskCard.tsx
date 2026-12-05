// Спека 4, часть 1: карточка заявки — полный текст, история и письма. Открывается кнопкой
// «Подробнее» из любого списка: <TaskCardDialog taskId={…} onClose={…} />.
// Спека 5, пункт 4: блок «Шаблон сообщения» для заявок «На рассмотрении».
import { useApi, useState } from '../../state';
import { tasksApi } from './api';
import { lettersApi } from './lettersApi';
import type { Task, TaskCard, TaskVisit } from './api';
import { BigButton, DaysLeft, Dialog, LoadingLine, Mark, Notice, PointsBadge, SeverityBadge, countDays, dayWords, weekdayWords } from './kit';

/** Пометки заявки словами — одинаковые в списке и в карточке. */
export function TaskMarks({ t }: { t: Task }) {
  return (
    <>
      {t.pinned && <Mark tone="warn">Закреплена</Mark>}
      {t.returned && <Mark tone="warn">Повторное обращение</Mark>}
      {t.self_answer && <Mark>Отвечаем сами</Mark>}
      {t.stale && <Mark tone="warn">Проверьте, актуально ли</Mark>}
    </>
  );
}

/** Блок «Шаблон сообщения» для заявок «На рассмотрении» (спека 5, пункт 4). */
function LetterTemplateBlock({ taskId, address }: { taskId: number; address: string }) {
  const [to, setTo] = useState<'municipality' | 'uk'>('municipality');
  const [template, setTemplate] = useState<{ subject: string; body: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState(false);

  const loadTemplate = async () => {
    setLoading(true);
    try {
      const res = await lettersApi.template(taskId, to);
      setTemplate({ subject: res.subject, body: res.body });
      setCopied(false);
    } catch (e) {
      setTemplate(null);
    } finally {
      setLoading(false);
    }
  };

  useApi(loadTemplate, [taskId, to], taskId);

  const copy = async () => {
    if (!template) return;
    const text = `${template.subject}\n\n${template.body}`;
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  if (loading) {
    return (
      <div className="tk-letter-template tk-loading">
        Готовим шаблон…
      </div>
    );
  }

  if (!template) {
    return (
      <div className="tk-letter-template">
        <p className="tk-line">Не удалось загрузить шаблон.</p>
      </div>
    );
  }

  return (
    <div className="tk-letter-template">
      <div className="tk-letter-template-header">
        <h4>Шаблон сообщения</h4>
        <div className="tk-letter-template-switch">
          <label>
            <input type="radio" name="tk-letter-to" checked={to === 'municipality'} onChange={() => setTo('municipality')} />
            <span>Муниципалитет</span>
          </label>
          <label>
            <input type="radio" name="tk-letter-to" checked={to === 'uk'} onChange={() => setTo('uk')} />
            <span>Управляющая компания</span>
          </label>
        </div>
      </div>
      <div className="tk-letter-template-body">
        <div className="tk-letter-template-field">
          <label>Тема</label>
          <input type="text" value={template.subject} readOnly />
        </div>
        <div className="tk-letter-template-field">
          <label>Текст</label>
          <textarea value={template.body} readOnly rows={8} />
        </div>
      </div>
      <div className="tk-letter-template-hint">
        <b>Три слова для ответа исполнителя:</b> «принято» — заявку заберут в работу; «решено» — проблему устранили; «не решено» — заявка уйдёт инспектору.
      </div>
      <div className="tk-letter-template-actions">
        <BigButton onClick={copy} variant="secondary">
          {copied ? 'Скопировано!' : 'Скопировать'}
        </BigButton>
      </div>
    </div>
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
    const what = v.outcome === 'solved' ? 'проблема решена' : 'не решена';
    return `${when} — ${what}${v.note ? `: ${v.note}` : ''}`;
  }
  if (v.arrived_at) return `${dayWords(v.arrived_at)} — инспектор на месте, итог пока не отмечен`;
  if (!v.planned_for) return 'дата не назначена';
  return `назначен на ${dayWords(v.planned_for)} (${weekdayWords(v.planned_for)})${overdueDays > 0 ? ` — эта дата прошла ${countDays(overdueDays)} назад` : ''}`;
}

function Body({ c }: { c: TaskCard }) {
  const visits = c.visits ?? [];
  const inReview = c.status === 'review';
  return (
    <div className="tk-card-full">
      <div className="tk-badges">
        <SeverityBadge level={c.severity} name={c.severity_name} />
        <PointsBadge points={c.points} kind={c.class} />
        <DaysLeft days={c.days_left} />
        <TaskMarks t={c} />
      </div>
      {inReview && <LetterTemplateBlock taskId={c.task_id} address={c.address} />}
      <dl className="tk-facts">
        <dt>Состояние</dt>
        <dd>{c.status_name}</dd>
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
        {c.due_at && (
          <>
            <dt>Срок ответа заявителю</dt>
            <dd>до {dayWords(c.due_at, true)}</dd>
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
      {c.result_text && (
        <p className="tk-line">
          <b>Что сделано:</b> {c.result_text}
        </p>
      )}
      {c.close_reason && (
        <p className="tk-line">
          <b>Причина закрытия:</b> {c.close_reason}
        </p>
      )}

      <h3>Текст обращения</h3>
      <p className="tk-fulltext">{c.excerpt || 'Текст обращения пуст.'}</p>

      <h3>Выезды</h3>
      {visits.length ? (
        <ol className="tk-visits">
          {visits.map((v, i) => (
            <li key={v.no}>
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
export function TaskCardDialog({ taskId, title, onClose }: { taskId: number; title?: string; onClose: () => void }) {
  const q = useApi(() => tasksApi.card(taskId), [taskId], taskId);
  return (
    <Dialog
      title={q.data?.address || title || 'Заявка'}
      onClose={onClose}
      wide
      footer={
        <BigButton onClick={onClose} data-autofocus>
          Закрыть
        </BigButton>
      }
    >
      {q.data ? (
        <Body c={q.data} />
      ) : q.error ? (
        <Notice kind="error" action={<BigButton onClick={q.reload}>Повторить</BigButton>}>
          {q.error}
        </Notice>
      ) : (
        <LoadingLine>Загружаем заявку…</LoadingLine>
      )}
    </Dialog>
  );
}
