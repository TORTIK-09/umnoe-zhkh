import { useEffect, useRef, useState } from 'react';
import { errorText } from './api';
import {
  BigButton, DaysLeft, Dialog, EmptyState, Hint, LoadingLine, Notice,
  countTasks, dayWords,
} from './kit';
import type { TaskTabProps } from './kit';
import { redirectApi } from './redirectApi';
import type { RedirectDraft, RedirectTask } from './redirectApi';

const PAGE = 50;

function RedirectCard({ task, onClose, onChanged }: {
  task: RedirectTask;
  onClose: () => void;
  onChanged: (message: string) => void;
}) {
  const [draft, setDraft] = useState<RedirectDraft | null>(null);
  const [email, setEmail] = useState('');
  const [savedEmail, setSavedEmail] = useState('');
  const [notice, setNotice] = useState('');
  const [destination, setDestination] = useState('');
  const [step, setStep] = useState<'edit' | 'confirm'>('edit');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState<'' | 'done' | 'manual'>('');
  const letter = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    let active = true;
    redirectApi.draft(task.task_id).then((value) => {
      if (!active) return;
      setDraft(value);
      setEmail(value.applicant_email ?? '');
      setSavedEmail(value.applicant_email ?? '');
      setNotice(value.notice_text);
    }).catch((failure) => {
      if (active) setError(errorText(failure));
    });
    return () => {
      active = false;
    };
  }, [task.task_id]);

  const emailChanged = email.trim() !== savedEmail;

  const saveEmail = async () => {
    setBusy(true);
    setError('');
    try {
      await redirectApi.saveEmail(task.task_id, email.trim());
      setSavedEmail(email.trim());
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  };

  // Буфер обмена браузер даёт только на защищённом адресе (https). Если его нет — выделяем текст
  // и копируем по-старому; не вышло и так — текст остаётся выделенным, человек нажимает Ctrl+C сам.
  const copy = async () => {
    if (!draft) return;
    try {
      if (!navigator.clipboard) throw new Error('no clipboard');
      await navigator.clipboard.writeText(draft.draft_text);
      setCopied('done');
      return;
    } catch {
      /* пробуем запасной способ */
    }
    const field = letter.current;
    let ok = false;
    if (field) {
      field.focus();
      field.select();
      try {
        ok = document.execCommand('copy');
      } catch {
        ok = false;
      }
    }
    setCopied(ok ? 'done' : 'manual');
  };

  const moveToReview = async () => {
    setBusy(true);
    setError('');
    try {
      await redirectApi.scope([task.task_id], false);
      onChanged('Заявка возвращена в общий список «На рассмотрении» — дальше ею занимается администратор.');
    } catch (failure) {
      setError(errorText(failure));
      setBusy(false);
    }
  };

  const cancel = () => {
    if (busy) return;
    if (step === 'edit') {
      onClose();
      return;
    }
    setError('');
    setStep('edit');
  };

  // Запрос уходит сразу по нажатию «Подтвердить»: всё, что произойдёт, уже показано в окне.
  const confirm = async () => {
    setBusy(true);
    setError('');
    try {
      const response = await redirectApi.record(task.task_id, {
        notice_text: notice.trim(), to_note: destination.trim(),
        without_notice: !savedEmail, expected_email: savedEmail,
      });
      onChanged(response.notice_queued
        ? 'Запрос перенаправлен, заявка закрыта. Сообщение заявителю поставлено в очередь на отправку.'
        : 'Запрос перенаправлен, заявка закрыта. Сообщение заявителю не отправлено.');
    } catch (failure) {
      setError(errorText(failure));
      setBusy(false);
    }
  };

  const overdue = (draft?.days_left ?? task.days_left) < 0;
  let footer = <BigButton onClick={cancel}>Закрыть</BigButton>;
  if (step === 'edit' && draft) {
    footer = <>
      {!overdue && <BigButton variant="primary" disabled={busy || emailChanged || (!!savedEmail && !notice.trim())} onClick={() => {
        setError('');
        setStep('confirm');
      }}>Запрос перенаправлен</BigButton>}
      <BigButton disabled={busy} onClick={() => void moveToReview()}>Это наша тема</BigButton>
      <BigButton disabled={busy} onClick={cancel}>Закрыть</BigButton>
    </>;
  } else if (step === 'confirm') {
    footer = <>
      <BigButton variant="primary" disabled={busy} onClick={() => void confirm()}>
        {busy ? 'Закрываем заявку…' : savedEmail ? 'Подтвердить перенаправление' : 'Перенаправить без сообщения'}
      </BigButton>
      <BigButton disabled={busy} onClick={cancel} data-autofocus>Вернуться к заявке</BigButton>
    </>;
  }

  return (
    <Dialog key={step} title={step === 'edit' ? `Обращение № ${task.appeal_id}` : 'Подтверждение перенаправления'} onClose={cancel} wide footer={footer}>
      {step === 'confirm' && <>
        <p className="tk-line">
          Подтвердите, что вы уже отправили обращение № {task.appeal_id} ({task.address}) в компетентную организацию
          {destination.trim() ? <> — <b>{destination.trim()}</b></> : null}.
        </p>
        <p className="tk-line"><b>Что произойдёт:</b> заявка закроется как перенаправленная и пропадёт из этого списка. В истории запишется, кто и когда подтвердил. Вернуть её обратно будет нельзя.</p>
        {savedEmail ? <>
          <p className="tk-line">Заявителю на адрес <b>{savedEmail}</b> будет отправлено такое сообщение:</p>
          <p className="tk-fulltext">{notice.trim()}</p>
        </> : <p className="tk-why"><b>Сообщение заявителю отправлено не будет:</b> его почта не указана. Чтобы сообщение ушло, вернитесь к заявке и впишите адрес.</p>}
        {error && <Notice kind="error">{error}</Notice>}
      </>}
      {step === 'edit' && <>
        <p><strong>{task.address}</strong> · {task.group_name} · {dayWords(task.created_at, true)}</p>
        {overdue
          ? <Notice kind="error">Срок перенаправления истёк. На заявку ответит инспектор.</Notice>
          : <DaysLeft days={draft?.days_left ?? task.days_left} prefix="До перенаправления" />}
        {!draft && !error && <LoadingLine>Загружаем карточку…</LoadingLine>}
        {draft && <>
          <h3>Текст обращения</h3>
          <p className="tk-fulltext">{draft.description.trim() || 'Текст обращения пуст.'}</p>
          <div className="tk-field">
            <label htmlFor="redirect-letter">Письмо в компетентную организацию</label>
            <textarea id="redirect-letter" ref={letter} readOnly rows={8} value={draft.draft_text} />
            <p className="tk-field-note">Укажите получателя и отправьте письмо через ПОС или свою почту.</p>
            <div><BigButton onClick={() => void copy()}>Скопировать письмо</BigButton></div>
            {copied === 'done' && <span role="status">Письмо скопировано. Вставьте его в ПОС или в почту.</span>}
            {copied === 'manual' && <span role="status">Текст выделен — нажмите Ctrl+C.</span>}
          </div>
          <div className="tk-filters">
            <label className="tk-select tk-select-wide">
              <span>Почта заявителя</span>
              <input type="email" autoComplete="off" maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} disabled={busy || overdue} />
            </label>
            <BigButton disabled={busy || overdue || !emailChanged} onClick={() => void saveEmail()}>Сохранить почту</BigButton>
          </div>
          {emailChanged && <p className="tk-field-note">Сохраните адрес перед перенаправлением.</p>}
          <div className="tk-field">
            <label htmlFor="redirect-notice">Сообщение заявителю</label>
            <textarea id="redirect-notice" rows={4} maxLength={8000} value={notice} onChange={(e) => setNotice(e.target.value)} disabled={busy || overdue} />
          </div>
          <label className="tk-select">
            <span>Куда направили (необязательно)</span>
            <input maxLength={300} value={destination} onChange={(e) => setDestination(e.target.value)} disabled={busy || overdue} />
          </label>
        </>}
        {error && <Notice kind="error">{error}</Notice>}
      </>}
    </Dialog>
  );
}

export default function OutOfScope({ today, onChanged }: TaskTabProps) {
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [municipality, setMunicipality] = useState('');
  const [offset, setOffset] = useState(0);
  const [reload, setReload] = useState(0);
  const [data, setData] = useState<Awaited<ReturnType<typeof redirectApi.list>> | null>(null);
  const [open, setOpen] = useState<RedirectTask | null>(null);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => {
    let active = true;
    setError('');
    redirectApi.list({ q, municipality, limit: PAGE, offset }).then((result) => {
      if (!active) return;
      const lastOffset = Math.max(0, (Math.ceil(result.total / PAGE) - 1) * PAGE);
      if (offset > lastOffset) {
        setOffset(lastOffset);
      } else {
        setData(result);
      }
    }).catch((failure) => {
      if (active) setError(errorText(failure));
    });
    return () => { active = false; };
  }, [q, municipality, offset, today, reload]);

  return <>
    <Hint id="out-of-scope" lines={[
      'Откройте заявку и скопируйте письмо.',
      'Заполните получателя и отправьте письмо через ПОС или свою почту.',
      'Вернитесь в карточку и подтвердите перенаправление. Через семь дней заявка переходит инспектору.',
    ]} />
    <form className="tk-filters" onSubmit={(event) => {
      event.preventDefault();
      setQ(search.trim());
      setOffset(0);
      setReload((n) => n + 1);
    }}>
      <label className="tk-select tk-select-wide">
        <span>Поиск по адресу, теме или номеру</span>
        <input type="search" maxLength={200} value={search} onChange={(e) => setSearch(e.target.value)} />
      </label>
      <BigButton type="submit">Найти</BigButton>
      <label className="tk-select">
        <span>Муниципалитет</span>
        <select value={municipality} onChange={(e) => { setMunicipality(e.target.value); setOffset(0); }}>
          <option value="">Все муниципалитеты</option>
          {data?.municipalities.map((m) => <option key={m}>{m}</option>)}
        </select>
      </label>
      {(q || municipality) && <BigButton onClick={() => {
        setSearch('');
        setQ('');
        setMunicipality('');
        setOffset(0);
      }}>Сбросить отбор</BigButton>}
    </form>
    {message && <Notice kind="ok" onClose={() => setMessage('')}>{message}</Notice>}
    {error && <Notice kind="error" action={<BigButton onClick={() => setReload((n) => n + 1)}>Повторить</BigButton>}>{error}</Notice>}
    {!data && !error && <LoadingLine>Загружаем заявки…</LoadingLine>}
    {data && (data.items.length ? <>
      <h2 className="tk-group-title">{countTasks(data.total)}</h2>
      <ul className="tk-list">
        {data.items.map((row) => (
          <li key={row.task_id} className="tk-task">
            <div className="tk-task-main">
              <div className="tk-task-address">{row.address}</div>
              <div className="tk-task-sub">№ {row.appeal_id} · {row.group_name}{row.municipality ? ` · ${row.municipality}` : ''}</div>
              <DaysLeft days={row.days_left} prefix="До перенаправления" />
            </div>
            <div className="tk-task-actions">
              <BigButton variant="primary" onClick={() => setOpen(row)}>Открыть заявку</BigButton>
            </div>
          </li>
        ))}
      </ul>
      {data.total > PAGE && <nav className="tk-pager" aria-label="Страницы списка">
        <BigButton disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Назад</BigButton>
        <span>Страница {offset / PAGE + 1} из {Math.ceil(data.total / PAGE)}</span>
        <BigButton disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Дальше</BigButton>
      </nav>}
    </> : <EmptyState title={q || municipality ? 'По этому отбору заявок нет' : 'Заявок не по теме нет'}>
      {q || municipality ? 'Измените поиск или выберите другой муниципалитет.' : 'Новые обращения появятся здесь после отбора.'}
    </EmptyState>)}
    {open && <RedirectCard key={open.task_id} task={open} onClose={() => setOpen(null)} onChanged={(text) => {
      setOpen(null);
      setMessage(text);
      setReload((n) => n + 1);
      onChanged();
    }} />}
  </>;
}
