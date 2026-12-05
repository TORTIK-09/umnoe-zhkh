// Спека 5, пункт 8б: история заявок дома в карточке заявки — что здесь уже было и чем закончилось.
// Инспектор видит её перед выездом; те же данные берёт мобильное приложение (спека 6).
import { useApi } from '../../state';
import { BigButton, LoadingLine, Mark, Notice, SeverityBadge, dayWords } from './kit';
import { spec5Api } from './spec5Api';

export function HouseHistoryBlock({ houseId, currentId }: { houseId: number; currentId: number }) {
  const q = useApi(() => spec5Api.houseTasks(houseId), [houseId], houseId);
  const d = q.data;
  if (!d) {
    return q.error ? <Notice kind="error" action={<BigButton onClick={q.reload}>Повторить</BigButton>}>{q.error}</Notice> : <LoadingLine>Загружаем историю дома…</LoadingLine>;
  }
  const others = d.items.filter((t) => t.task_id !== currentId);
  if (!others.length) return <p className="tk-line">Других заявок по этому дому не было.</p>;
  return (
    <>
      <p className="tk-line">
        Кроме этой, по дому — {others.length}: незакрытых — {others.filter((t) => t.open).length}.
      </p>
      <ol className="tk-visits">
        {others.map((t) => {
          const last = [...t.visits].reverse().find((v) => v.outcome);
          return (
            <li key={t.task_id}>
              <div className="tk-badges">
                <b>№ {t.task_id}</b>
                <SeverityBadge level={t.severity} name={t.severity_name} />
                <Mark tone={t.open ? 'warn' : 'ok'}>{t.status_name}</Mark>
              </div>
              <div className="tk-soft">
                {dayWords(t.created_at, true)} · {t.group_name}
                {t.assignee ? ` · ${t.assignee}` : ''}
              </div>
              {t.excerpt && <div>«{t.excerpt}»</div>}
              {last && (
                <div>
                  <b>Выезд {last.no}:</b> {last.outcome_name}
                  {last.note ? ` — ${last.note}` : ''}
                </div>
              )}
              {!last && (t.result_text || t.close_reason) && (
                <div>
                  <b>Итог:</b> {t.result_text || t.close_reason}
                </div>
              )}
            </li>
          );
        })}
      </ol>
    </>
  );
}
