// Сетевые аварии: одна авария на сетях — много одинаковых обращений с соседних улиц.
// Администратор заводит аварию, система подбирает заявки «На рассмотрении» с её улиц,
// по отмеченным заявителям уходит один ответ со сроками, заявки закрываются.
import { useState } from 'react';
import { useApi } from '../../state';
import { errorText } from './api';
import { BigButton, ConfirmDialog, Dialog, EmptyState, LoadingLine, Mark, Notice, SeverityBadge, countTasks, dayWords } from './kit';
import type { TaskTabProps } from './kit';
import { spec5Api } from './spec5Api';
import type { Accident } from './spec5Api';
import { TaskCardDialog } from './TaskCard';

function termWords(a: Accident): string {
  return `с ${dayWords(a.date_from, true)}${a.date_to ? ` по ${dayWords(a.date_to, true)}` : ', срок завершения уточняется'}`;
}

function NewAccident({ today, onClose, onCreated }: { today: string; onClose: () => void; onCreated: (a: Accident) => void }) {
  const [title, setTitle] = useState('');
  const [streets, setStreets] = useState('');
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const list = streets.split(/[\n,;]+/).map((s) => s.trim()).filter(Boolean);
  const datesOk = !to || to >= from;
  const ready = title.trim().length >= 5 && list.length > 0 && Boolean(from) && datesOk;

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await spec5Api.createAccident({ title, streets: list, date_from: from, date_to: to, note });
      onCreated(res.accident);
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  };

  return (
    <Dialog
      title="Новая авария на сетях"
      onClose={onClose}
      footer={
        <>
          <BigButton variant="primary" disabled={!ready || busy} onClick={() => void save()}>Завести аварию</BigButton>
          <BigButton onClick={onClose}>Отмена</BigButton>
        </>
      }
    >
      <div className="tk-field">
        <label htmlFor="acc-title">Что случилось (обязательно)</label>
        <input id="acc-title" type="text" value={title} maxLength={200} placeholder="Например: прорыв водовода на ул. Морской" onChange={(e) => setTitle(e.target.value)} />
      </div>
      <div className="tk-field">
        <label htmlFor="acc-streets">Какие улицы затронуты (обязательно)</label>
        <textarea id="acc-streets" rows={3} value={streets} placeholder="По одной на строке или через запятую: Морская, Тестовая" onChange={(e) => setStreets(e.target.value)} />
        <div className="tk-field-note">По этим улицам система подберёт заявки «На рассмотрении». Писать «ул.» не обязательно.</div>
      </div>
      <div className="tk-absence-dates">
        <label className="tk-select tk-select-block">
          <span>Работы идут с</span>
          <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label className="tk-select tk-select-block">
          <span>Плановое завершение</span>
          <input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} />
        </label>
      </div>
      {!datesOk ? <p className="tk-field-note tk-date-bad">Завершение не может быть раньше начала</p> : <p className="tk-field-note">Срок неизвестен — оставьте завершение пустым: в ответе будет «срок уточняется».</p>}
      <div className="tk-field">
        <label htmlFor="acc-note">Что ещё сообщить заявителям (необязательно)</label>
        <textarea id="acc-note" rows={2} value={note} maxLength={2000} placeholder="Например: подвоз воды — во дворе дома 3 с 9 до 18" onChange={(e) => setNote(e.target.value)} />
      </div>
      {error && <Notice kind="error">{error}</Notice>}
    </Dialog>
  );
}

function AccidentView({ id, onBack, onChanged }: { id: number; onBack: () => void; onChanged: () => void }) {
  const q = useApi(() => spec5Api.accident(id), [id], id);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [ask, setAsk] = useState<'answer' | 'close' | null>(null);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null);
  const [cardId, setCardId] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const d = q.data;
  if (!d) {
    return q.error ? <Notice kind="error" action={<BigButton onClick={q.reload}>Повторить</BigButton>}>{q.error}</Notice> : <LoadingLine>Загружаем аварию…</LoadingLine>;
  }
  const a = d.accident;
  const ids = [...picked].filter((i) => d.waiting.some((t) => t.task_id === i));
  const noMail = d.waiting.filter((t) => ids.includes(t.task_id) && !t.has_email).length;
  const toggle = (i: number) =>
    setPicked((s) => {
      const n = new Set(s);
      if (n.has(i)) n.delete(i);
      else n.add(i);
      return n;
    });
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(d.reply_sample);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2500);
    } catch {
      setMsg({ kind: 'error', text: 'Скопировать не удалось — выделите текст и скопируйте вручную.' });
    }
  };

  return (
    <div className="tk-tab">
      <div className="tk-select-bar">
        <BigButton variant="quiet" onClick={onBack}>← Все аварии</BigButton>
      </div>
      <section className="tk-section tk-accident-head">
        <h2 className="tk-section-title">{a.title}</h2>
        <div className="tk-badges">
          {a.active ? <Mark tone="alert">Идёт</Mark> : <Mark tone="ok">Закрыта {dayWords(a.closed_at)}</Mark>}
          <Mark>{termWords(a)}</Mark>
        </div>
        <p className="tk-line">
          <b>Улицы:</b> {a.streets.join(', ')}
        </p>
        {a.note && <p className="tk-line"><b>Заявителям сообщаем:</b> {a.note}</p>}
        {a.close_note && <p className="tk-line"><b>Чем закончилось:</b> {a.close_note}</p>}
        {a.active && (
          <div className="tk-select-bar">
            <BigButton onClick={() => setAsk('close')}>Закрыть аварию</BigButton>
          </div>
        )}
      </section>

      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}

      {a.active && (
        <section className="tk-section">
          <h2 className="tk-section-title">Заявки с этих улиц — {d.waiting.length}</h2>
          {d.waiting.length ? (
            <>
              <p className="tk-line">
                Отметьте заявки, вызванные этой аварией. Заявителю с почтой ответ уйдёт письмом; без почты заявка закроется, а ответ отправьте сами — текст ниже.
              </p>
              <div className="tk-select-bar">
                <BigButton variant="primary" disabled={!ids.length} onClick={() => setAsk('answer')}>
                  Ответить и закрыть{ids.length ? ` — ${ids.length}` : ''}
                </BigButton>
                <BigButton onClick={() => setPicked(new Set(d.waiting.filter((t) => t.by_topic).map((t) => t.task_id)))}>Выбрать по теме сетей</BigButton>
                <BigButton onClick={() => setPicked(new Set(d.waiting.map((t) => t.task_id)))}>Выбрать все</BigButton>
                {ids.length > 0 && <BigButton onClick={() => setPicked(new Set())}>Снять отметки</BigButton>}
              </div>
              <ul className="tk-list">
                {d.waiting.map((t) => (
                  <li key={t.task_id} className={`tk-task tk-task-review${picked.has(t.task_id) ? ' selected' : ''}`}>
                    <label className="tk-check">
                      <input type="checkbox" checked={picked.has(t.task_id)} onChange={() => toggle(t.task_id)} />
                      <span>Выбрать</span>
                    </label>
                    <div className="tk-task-main">
                      <div className="tk-task-address">{t.address}</div>
                      <div className="tk-task-sub">
                        № {t.task_id} · поступила {dayWords(t.created_at)} · Тема: {t.group_name}
                      </div>
                      <div className="tk-badges">
                        <SeverityBadge level={t.severity} name={t.severity_name} />
                        {t.by_topic ? <Mark tone="warn">Тема связана с сетями</Mark> : <Mark>Тема другая — проверьте текст</Mark>}
                        {t.has_email ? <Mark tone="ok">Ответ уйдёт письмом</Mark> : <Mark>Почты нет — ответ вручную</Mark>}
                      </div>
                      {t.excerpt && <p className="tk-excerpt">«{t.excerpt}»</p>}
                    </div>
                    <div className="tk-task-actions">
                      <BigButton variant="quiet" onClick={() => setCardId(t.task_id)}>Подробнее</BigButton>
                    </div>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <EmptyState title="Заявок с этих улиц на рассмотрении нет">Когда придут новые обращения с улиц аварии, они появятся здесь.</EmptyState>
          )}
        </section>
      )}

      <section className="tk-section">
        <h2 className="tk-section-title">Текст ответа заявителю</h2>
        <pre className="tk-template-text">{d.reply_sample}</pre>
        <p className="tk-field-note">Номер, дата и адрес подставляются из каждой заявки.</p>
        <BigButton onClick={() => void copy()}>{copied ? 'Скопировано' : 'Скопировать текст'}</BigButton>
      </section>

      <section className="tk-section">
        <h2 className="tk-section-title">Ответ дан — {d.answered.length}</h2>
        {d.answered.length ? (
          <ul className="tk-list">
            {d.answered.map((t) => (
              <li key={t.task_id} className="tk-task">
                <div className="tk-task-main">
                  <div className="tk-task-address">{t.address}</div>
                  <div className="tk-task-sub">
                    № {t.task_id} · {t.by_email ? 'ответ ушёл письмом' : 'почты нет — ответ вручную'}
                  </div>
                </div>
                <div className="tk-task-actions">
                  <BigButton variant="quiet" onClick={() => setCardId(t.task_id)}>Подробнее</BigButton>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <p className="tk-line">По этой аварии ещё никому не ответили.</p>
        )}
      </section>

      {cardId !== null && <TaskCardDialog taskId={cardId} onClose={() => setCardId(null)} />}
      {ask === 'answer' && (
        <ConfirmDialog
          title="Ответить по аварии и закрыть заявки"
          confirmLabel={`Ответить и закрыть — ${ids.length}`}
          onCancel={() => setAsk(null)}
          onConfirm={async () => {
            const r = await spec5Api.answerAccident(id, ids);
            setAsk(null);
            setPicked(new Set());
            setMsg({ kind: 'ok', text: `Закрыто заявок: ${r.closed}. Писем подготовлено: ${r.sent}. Без почты, ответ вручную: ${r.by_hand}.${r.skipped ? ` Пропущено (уже не на рассмотрении): ${r.skipped}.` : ''}` });
            q.reload();
            onChanged();
          }}
        >
          <p className="tk-line">
            {countTasks(ids.length)} закроются с состоянием «Ответ дан: авария на сетях». Письма заявителям встанут в очередь и уйдут кнопкой
            «Отправить подготовленные письма» во вкладке «На рассмотрении».
          </p>
          {noMail > 0 && <p className="tk-line">У {noMail} из них нет почты заявителя: ответ по ним отправьте сами тем каналом, которым пришло обращение.</p>}
          <p className="tk-line">Вернуть закрытую заявку на рассмотрение нельзя: если проблема останется, заявитель напишет снова.</p>
        </ConfirmDialog>
      )}
      {ask === 'close' && (
        <ConfirmDialog
          title="Закрыть аварию"
          confirmLabel="Закрыть аварию"
          textLabel="Чем закончилось"
          textMinLength={0}
          onCancel={() => setAsk(null)}
          onConfirm={async (text) => {
            await spec5Api.closeAccident(id, text);
            setAsk(null);
            q.reload();
            onChanged();
          }}
        >
          <p className="tk-line">Авария уйдёт в историю, заявки по ней больше не подбираются. Уже закрытые заявки останутся закрытыми.</p>
        </ConfirmDialog>
      )}
    </div>
  );
}

export default function Accidents({ today, onChanged }: TaskTabProps) {
  const [scope, setScope] = useState<'active' | 'history'>('active');
  const [openId, setOpenId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const q = useApi(() => spec5Api.accidents(scope), [scope], scope);

  if (openId !== null) {
    return (
      <AccidentView
        id={openId}
        onBack={() => {
          setOpenId(null);
          q.reload();
        }}
        onChanged={onChanged}
      />
    );
  }
  const items = q.data?.items;
  return (
    <div className="tk-tab">
      <p className="tk-summary">
        Когда на сетях авария, с соседних улиц приходят десятки одинаковых обращений. Заведите аварию — система подберёт такие заявки, и вы ответите всем заявителям разом.
      </p>
      <div className="tk-select-bar">
        <BigButton variant="primary" onClick={() => setAdding(true)}>Завести аварию</BigButton>
        <BigButton variant={scope === 'active' ? 'secondary' : 'quiet'} aria-pressed={scope === 'active'} onClick={() => setScope('active')}>Идут сейчас</BigButton>
        <BigButton variant={scope === 'history' ? 'secondary' : 'quiet'} aria-pressed={scope === 'history'} onClick={() => setScope('history')}>История</BigButton>
      </div>
      {!items ? (
        q.error ? <Notice kind="error" action={<BigButton onClick={q.reload}>Повторить</BigButton>}>{q.error}</Notice> : <LoadingLine>Загружаем аварии…</LoadingLine>
      ) : items.length ? (
        <ul className="tk-list">
          {items.map((a) => (
            <li key={a.accident_id} className="tk-task">
              <div className="tk-task-main">
                <div className="tk-task-address">{a.title}</div>
                <div className="tk-task-sub">
                  {termWords(a)} · Улицы: {a.streets.join(', ')}
                </div>
                <div className="tk-badges">
                  {a.active && (a.waiting ?? 0) > 0 && <Mark tone="warn">Ждут ответа: {a.waiting}</Mark>}
                  <Mark>Ответ дан: {a.answered ?? 0}</Mark>
                  {!a.active && <Mark tone="ok">Закрыта {dayWords(a.closed_at)}</Mark>}
                </div>
              </div>
              <div className="tk-task-actions">
                <BigButton onClick={() => setOpenId(a.accident_id)}>Открыть</BigButton>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState title={scope === 'active' ? 'Аварий сейчас нет' : 'В истории пока пусто'}>
          {scope === 'active' ? 'Если на сетях что-то случилось — заведите аварию, чтобы не отвечать на каждое обращение отдельно.' : 'Здесь будут закрытые аварии.'}
        </EmptyState>
      )}
      {adding && (
        <NewAccident
          today={today}
          onClose={() => setAdding(false)}
          onCreated={(a) => {
            setAdding(false);
            setOpenId(a.accident_id);
          }}
        />
      )}
    </div>
  );
}
