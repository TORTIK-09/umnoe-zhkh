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
const UNDO_MS = 10_000;

function RedirectCard({ task, administrator, onClose, onChanged }: {
  task: RedirectTask;
  administrator: boolean;
  onClose: () => void;
  onChanged: (message: string) => void;
}) {
  const [draft, setDraft] = useState<RedirectDraft | null>(null);
  const [email, setEmail] = useState('');
  const [savedEmail, setSavedEmail] = useState('');
  const [notice, setNotice] = useState('');
  const [destination, setDestination] = useState('');
  const [step, setStep] = useState<'edit' | 'confirm' | 'undo'>('edit');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const letter = useRef<HTMLTextAreaElement>(null);
  const timer = useRef<number | null>(null);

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
      if (timer.current !== null) window.clearTimeout(timer.current);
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

  const copy = async () => {
    if (!draft) return;
    try {
      await navigator.clipboard.writeText(draft.draft_text);
      setCopied(true);
    } catch {
      letter.current?.focus();
      letter.current?.select();
      setError('Браузер выделил письмо. Скопируйте выделенный текст вручную.');
    }
  };

  const moveToReview = async () => {
    setBusy(true);
    setError('');
    try {
      await redirectApi.scope([task.task_id], false);
      onChanged('Заявка возвращена в список «На рассмотрении».');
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
    if (timer.current !== null) {
      window.clearTimeout(timer.current);
      timer.current = null;
    }
    setStep('edit');
  };

  const confirm = () => {
    setStep('undo');
    timer.current = window.setTimeout(async () => {
      timer.current = null;
      setBusy(true);
      try {
        const response = await redirectApi.record(task.task_id, {
          notice_text: notice.trim(), to_note: destination.trim(),
          without_notice: !savedEmail, expected_email: savedEmail,
        });
        onChanged(response.notice_queued
          ? 'Запрос перенаправлен. Уведомление заявителю в очереди.'
          : 'Запрос перенаправлен. Сообщение заявителю не отправлено.');
      } catch (failure) {
        setError(errorText(failure));
        setStep('edit');
        setBusy(false);
      }
    }, UNDO_MS);
  };

  const overdue = (draft?.days_left ?? task.days_left) < 0;
  let footer = <BigButton onClick={cancel}>Закрыть</BigButton>;
  if (step === 'edit' && draft) {
    footer = <>
      {!overdue && <BigButton variant="primary" disabled={busy || emailChanged || (!!savedEmail && !notice.trim())} onClick={() => {
        setError('');
        setStep('confirm');
      }}>Запрос перенаправлен</BigButton>}
      {administrator && <BigButton disabled={busy} onClick={() => void moveToReview()}>Это наша тема</BigButton>}
      <BigButton disabled={busy} onClick={cancel}>Закрыть</BigButton>
    </>;
  } else if (step === 'confirm') {
    footer = <>
      <BigButton variant="primary" onClick={confirm}>{savedEmail ? 'Подтвердить перенаправление' : 'Перенаправить без сообщения'}</BigButton>
      <BigButton onClick={cancel} data-autofocus>Отмена</BigButton>
    </>;
  } else if (step === 'undo') {
    footer = <BigButton disabled={busy} onClick={cancel} data-autofocus>Отменить действие</BigButton>;
  }

  return (
    <Dialog key={step} title={step === 'edit' ? `Обращение № ${task.appeal_id}` : 'Подтверждение перенаправления'} onClose={cancel} wide footer={footer}>
      {step === 'confirm' && <>
        <p>Подтвердите, что вы уже отправили обращение в компетентную организацию. Заявка закроется.</p>
        <p>{savedEmail ? 'Сообщение заявителю встанет в очередь на отправку.' : 'Почта заявителя не указана. Сообщение заявителю не отправится.'}</p>
      </>}
      {step === 'undo' && <p role="status">{busy ? 'Закрываем заявку…' : 'Оставьте вкладку открытой ещё 10 секунд. Пока заявка открыта, действие можно отменить.'}</p>}
      {step === 'edit' && <>
        <p><strong>{task.address}</strong> · {task.group_name} · {dayWords(task.created_at, true)}</p>
        {overdue
          ? <Notice kind="error">Срок перенаправления истёк. На заявку ответит инспектор.</Notice>
          : <DaysLeft days={draft?.days_left ?? task.days_left} prefix="До перенаправления" />}
        {!draft && !error && <LoadingLine>Загружаем карточку…</LoadingLine>}
        {draft && <>
          <div className="tk-field">
            <label htmlFor="redirect-letter">Письмо в компетентную организацию</label>
            <textarea id="redirect-letter" ref={letter} readOnly rows={8} value={draft.draft_text} />
            <p className="tk-field-note">Укажите получателя и отправьте письмо через ПОС или свою почту.</p>
            <div><BigButton onClick={() => void copy()}>Скопировать письмо</BigButton></div>
            {copied && <span role="status">Письмо скопировано.</span>}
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

export default function OutOfScope({ user, today, onChanged }: TaskTabProps) {
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [municipality, setMunicipality] = useState('');
  const [offset, setOffset] = useState(0);
  const [reload, setReload] = useState(0);
  const [data, setData] = useState<Awaited<ReturnType<typeof redirectApi.list>> | null>(null);
  const [open, setOpen] = useState<RedirectTask | null>(null);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const administrator = user.role === 'administrator' || user.role === 'admin';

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
    {open && <RedirectCard key={open.task_id} task={open} administrator={administrator} onClose={() => setOpen(null)} onChanged={(text) => {
      setOpen(null);
      setMessage(text);
      setReload((n) => n + 1);
      onChanged();
    }} />}
  </>;
}
