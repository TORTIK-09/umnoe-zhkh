// Спека 5, пункт 3: вкладка «Проверка» — где нейросеть не согласилась с правилами. Решает человек.
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '../../state';
import { errorText } from './api';
import { BigButton, EmptyState, LoadingLine, Notice, dayWords } from './kit';
import type { TaskTabProps } from './kit';
import { spec5Api } from './spec5Api';
import { TaskCardDialog } from './TaskCard';

export default function Checks({ user }: TaskTabProps) {
  const [scope, setScope] = useState<'open' | 'decided'>('open');
  const q = useApi(() => spec5Api.checks(scope), [scope], scope);
  const [busy, setBusy] = useState<number | 'run' | null>(null);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null);
  const [cardId, setCardId] = useState<number | null>(null);
  const d = q.data;

  const decide = async (id: number, decision: 'algo' | 'ai') => {
    setBusy(id);
    try {
      await spec5Api.decide(id, decision);
      setMsg({
        kind: 'ok',
        text: decision === 'ai' ? 'Записано: права нейросеть. Сама заявка не изменилась — если нужно, перенесите её в «Не по теме» или отклоните во вкладке «На рассмотрении».' : 'Записано: прав алгоритм.',
      });
      q.reload();
    } catch (e) {
      setMsg({ kind: 'error', text: errorText(e) });
    } finally {
      setBusy(null);
    }
  };
  const runNow = async () => {
    setBusy('run');
    try {
      const r = await spec5Api.checksRun();
      setMsg(r.skipped === 'error' ? { kind: 'error', text: r.ai_error || 'Нейросеть не ответила.' } : { kind: 'ok', text: `Проверено заявок: ${r.checked}. Новых расхождений: ${r.flags}.` });
      q.reload();
    } catch (e) {
      setMsg({ kind: 'error', text: errorText(e) });
    } finally {
      setBusy(null);
    }
  };

  if (!d) {
    return q.error ? <Notice kind="error" action={<BigButton onClick={q.reload}>Повторить</BigButton>}>{q.error}</Notice> : <LoadingLine>Загружаем проверки…</LoadingLine>;
  }
  const intake = d.stats.points.find((p) => p.point === 'intake');
  return (
    <div className="tk-tab">
      <p className="tk-summary">
        Нейросеть перечитывает каждую новую заявку и называет её тему. Если тема не совпала с той, что определили правила, заявка попадает сюда. Нейросеть ничего не
        меняет — кто прав, решаете вы.
      </p>
      {!d.ai_on ? (
        <Notice kind="ok" lead="Нейросеть выключена. ">
          Заявки не перепроверяются, работа идёт по правилам.{' '}
          {user.role === 'admin' ? <Link to="/settings/ai">Включить в настройках</Link> : 'Включить её может главный администратор в настройках системы.'}
        </Notice>
      ) : d.ai_error ? (
        <Notice kind="error" lead="Нейросеть не отвечает. ">{d.ai_error} Заявки пока не перепроверяются, работа идёт по правилам.</Notice>
      ) : null}
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}

      <div className="tk-select-bar">
        <BigButton variant={scope === 'open' ? 'secondary' : 'quiet'} aria-pressed={scope === 'open'} onClick={() => setScope('open')}>Ждут решения</BigButton>
        <BigButton variant={scope === 'decided' ? 'secondary' : 'quiet'} aria-pressed={scope === 'decided'} onClick={() => setScope('decided')}>Решённые</BigButton>
        {d.ai_on && (
          <BigButton disabled={busy === 'run' || d.stats.waiting === 0} onClick={() => void runNow()}>
            {d.stats.waiting ? `Проверить сейчас (ждут: ${d.stats.waiting})` : 'Все заявки проверены'}
          </BigButton>
        )}
      </div>

      {d.items.length ? (
        <ul className="tk-list">
          {d.items.map((c) => (
            <li key={c.check_id} className="tk-task">
              <div className="tk-task-main">
                <div className="tk-task-address">{c.address || 'Адрес не указан'}</div>
                <div className="tk-task-sub">
                  № {c.task_id} · {c.point_name} · проверено {dayWords(c.created_at)}
                </div>
                <p className="tk-line">{c.note}</p>
                {c.decided_name && (
                  <p className="tk-line tk-soft">
                    Решение: <b>{c.decided_name.toLowerCase()}</b>
                    {c.decided_by_name ? ` — ${c.decided_by_name}` : ''}
                  </p>
                )}
              </div>
              <div className="tk-task-actions">
                {!c.decided && (
                  <>
                    <BigButton disabled={busy === c.check_id} onClick={() => void decide(c.check_id, 'algo')}>Прав алгоритм</BigButton>
                    <BigButton disabled={busy === c.check_id} onClick={() => void decide(c.check_id, 'ai')}>Права нейросеть</BigButton>
                  </>
                )}
                <BigButton variant="quiet" onClick={() => setCardId(c.task_id)}>Подробнее</BigButton>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState title={scope === 'open' ? 'Расхождений нет' : 'Решений пока нет'}>
          {scope === 'open' ? 'Там, где нейросеть проверяла, она согласна с правилами.' : 'Здесь будут расхождения, по которым вы решили, кто прав.'}
        </EmptyState>
      )}

      {intake && (
        <section className="tk-section">
          <h2 className="tk-section-title">Кто чаще прав</h2>
          <p className="tk-line">
            Проверено заявок — <b>{intake.checked}</b>, расхождений — <b>{intake.flags}</b>. Из решённых: права нейросеть — <b>{intake.ai_right}</b>, прав алгоритм —{' '}
            <b>{intake.algo_right}</b>.
          </p>
          <p className="tk-field-note">
            Сейчас нейросеть сверяет только тему заявки. Шум, адрес, смысл ответа исполнителя и итог инспектора она пока не проверяет: служба нейросети умеет только
            называть тему.
          </p>
        </section>
      )}
      {cardId !== null && <TaskCardDialog taskId={cardId} onClose={() => setCardId(null)} />}
    </div>
  );
}
