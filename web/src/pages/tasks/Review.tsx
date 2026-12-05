// Спека 4, часть 1: вкладка администратора «На рассмотрении» — новые заявки, по которым
// ждём ответа муниципалитета. Часть 2 добавила сюда «Отметить ответ» и блок «Письма».
// Спека 5, пункт 3: знак «Проверить» и проверки нейросети.
// Спека 5, пункт 4: шаблон письма в карточке (через TaskCardDialog).
// Спека 5, пункт 9б: кнопка «Загрузить заявки».
import { useCallback, useEffect, useRef, useState } from 'react';
import { channelLabel } from '../../lib';
import { useApi } from '../../state';
import { errorText, tasksApi } from './api';
import { importApi } from './importApi';
import { checksApi } from './checksApi';
import type { PromoteResult, Reply, ReviewResponse, Task, WithdrawBy } from './api';
import { BigButton, ConfirmDialog, EmptyState, Hint, LoadingLine, Mark, Notice, PointsBadge, SeverityBadge, countTasks, dayWords } from './kit';
import type { TaskTabProps } from './kit';
import { TaskCardDialog } from './TaskCard';
import { redirectApi } from './redirectApi';
import { lettersApi } from './lettersApi';
import type { ReplyAnswer, ReplyFrom, UnparsedLetter } from './lettersApi';
import type { CheckItem, CheckPoint } from './checksApi';

const PAGE = 50;
const REPLIES: { value: Reply; label: string }[] = [
  { value: 'none', label: 'нет ответа' },
  { value: 'not_solved', label: 'не решено' },
  { value: 'accepted', label: 'принято' },
  { value: 'solved', label: 'решено' },
];
const WITHDRAWERS: { value: WithdrawBy; label: string }[] = [
  { value: 'applicant', label: 'Заявитель' },
  { value: 'uk', label: 'Управляющая компания' },
  { value: 'municipality', label: 'Муниципалитет' },
];

const REPLY_FROM: { value: ReplyFrom; label: string }[] = [
  { value: 'municipality', label: 'Муниципалитет' },
  { value: 'uk', label: 'Управляющая компания' },
];
const REPLY_ANSWERS: { value: ReplyAnswer; label: string; then: string }[] = [
  { value: 'accepted', label: 'Принято', then: 'Исполнитель забрал заявку в работу. Для нас она будет закрыта и к инспектору не попадёт.' },
  { value: 'solved', label: 'Решено', then: 'Проблему устранили. Заявка будет закрыта и к инспектору не попадёт.' },
  { value: 'not_solved', label: 'Не решено', then: 'Заявка сразу, не дожидаясь срока, уйдёт инспектору. С этого дня по ней пойдёт срок 30 дней.' },
];

type Msg = { kind: 'ok' | 'error'; text: string };
type Act = { kind: 'promote'; ids: number[]; preview: PromoteResult } | { kind: 'withdraw'; ids: number[] } |
  { kind: 'reject'; ids: number[] } | { kind: 'out-of-scope'; ids: number[] } | { kind: 'reply'; taskId: number; address: string | null };

function waitWords(t: Task): string | null {
  if (t.workdays_left === null || t.workdays_left === undefined) return null;
  if (t.workdays_left < 0) return 'Срок ответа истёк';
  if (t.workdays_left === 0) return 'Сегодня последний день ожидания ответа';
  return `Осталось рабочих дней: ${t.workdays_left}`;
}

function ReviewRow({ t, checked, onToggle, onOpen, onReply }: { t: Task; checked: boolean; onToggle: () => void; onOpen: () => void; onReply: () => void }) {
  const wait = waitWords(t);
  const hasChecks = (t as Task & { checks_pending?: boolean; checks_disagree?: boolean }).checks_pending || (t as Task & { checks_pending?: boolean; checks_disagree?: boolean }).checks_disagree;
  return (
    <li className={`tk-task tk-task-review${checked ? ' selected' : ''}`}>
      <label className="tk-check">
        <input type="checkbox" checked={checked} onChange={onToggle} />
        <span>Выбрать</span>
      </label>
      <div className="tk-task-main">
        <div className="tk-task-address">{t.address}</div>
        <div className="tk-task-sub">
          Поступила {dayWords(t.created_at)} · {t.municipality ? `Округ: ${t.municipality}` : 'Округ не указан'}
          {t.district ? ` · Район: ${t.district}` : ''} · Тема: {t.group_name}
        </div>
        <div className="tk-badges">
          <SeverityBadge level={t.severity} name={t.severity_name} />
          <PointsBadge points={t.points} kind={t.class} />
          {t.returned && <Mark tone="warn">Повторное обращение</Mark>}
          {hasChecks && <Mark tone="warn" className="tk-check-sign" title="Есть расхождения нейросети с алгоритмом">🔎 Проверить</Mark>}
          {wait && <Mark tone={(t.workdays_left ?? 1) <= 0 ? 'warn' : 'info'}>{wait}</Mark>}
        </div>
        <p className="tk-line">
          Ответ муниципалитета: <b>{t.reply_mun_name ?? 'нет ответа'}</b> · Ответ УК: <b>{t.reply_uk_name ?? 'нет ответа'}</b>
        </p>
        {t.excerpt && <p className="tk-excerpt">«{t.excerpt}»</p>}
      </div>
      <div className="tk-task-actions">
        <BigButton onClick={onReply}>Отметить ответ</BigButton>
        <BigButton variant="quiet" onClick={onOpen}>
          Подробнее
        </BigButton>
      </div>
    </li>
  );
}

function cut(s: string | null, max: number): string {
  const t = (s ?? '').trim();
  return t.length > max ? `${t.slice(0, max).trimEnd()}…` : t;
}

/** Блок администратора «Письма»: отправка подготовленных писем и ответы, которые система не смогла разобрать. */
function MailBlock() {
  const unparsed = useApi(() => lettersApi.unparsed(), []);
  const [askSend, setAskSend] = useState(false);
  const [done, setDone] = useState<UnparsedLetter | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const items = unparsed.data?.items ?? [];

  return (
    <section className="tk-section" aria-labelledby="tk-review-mail">
      <h2 id="tk-review-mail" className="tk-section-title">
        Письма
      </h2>
      <h3 className="tk-line">Подготовленные письма</h3>
      <p className="tk-line">
        По каждой новой заявке система готовит письмо в муниципалитет. Кнопка отправляет до 20 подготовленных писем за раз. Пока почта не настроена, письма
        остаются во внутреннем ящике портала и наружу не уходят.
      </p>
      <div className="tk-select-bar">
        <BigButton onClick={() => setAskSend(true)}>Отправить подготовленные письма</BigButton>
      </div>
      {sent && (
        <Notice kind="ok" onClose={() => setSent(null)}>
          {sent}
        </Notice>
      )}

      {unparsed.error && (
        <Notice kind="error" action={<BigButton onClick={unparsed.reload}>Повторить</BigButton>}>
          Не удалось проверить, есть ли неразобранные ответы: {unparsed.error}
        </Notice>
      )}
      {items.length > 0 && (
        <>
          <h3 className="tk-line">Неразобранные ответы — {items.length}</h3>
          <p className="tk-line">
            Система не поняла, к какой заявке относятся эти письма или что в них ответили. Прочитайте письмо, отметьте ответ у нужной заявки кнопкой
            «Отметить ответ» и нажмите здесь «Разобрано».
          </p>
          <ul className="tk-list">
            {items.map((u) => (
              <li key={u.unparsed_id} className="tk-task">
                <div className="tk-task-main">
                  <div className="tk-task-address">{cut(u.subject, 200) || 'Письмо без темы'}</div>
                  {u.at && <div className="tk-task-sub">Получено {dayWords(u.at, true)}</div>}
                  <p className="tk-quote">{cut(u.body, 600) || 'Текст письма пуст.'}</p>
                </div>
                <div className="tk-task-actions">
                  <BigButton onClick={() => setDone(u)}>Разобрано</BigButton>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}

      {askSend && (
        <ConfirmDialog
          title="Отправить подготовленные письма"
          confirmLabel="Отправить письма"
          onCancel={() => setAskSend(false)}
          onConfirm={async () => {
            const res = await lettersApi.send(20);
            setAskSend(false);
            setSent(
              res.sent === 0 && res.left === 0
                ? 'Подготовленных писем нет — отправлять нечего.'
                : `Отправлено писем: ${res.sent}, осталось подготовленных: ${res.left}.` +
                    (res.sent === 0 ? ' Ни одно письмо не ушло — проверьте настройку почты.' : res.left > 0 ? ' Нажмите кнопку ещё раз, чтобы отправить следующие.' : ''),
            );
          }}
        >
          <p className="tk-line">
            <b>Что произойдёт:</b> до 20 подготовленных писем в муниципалитеты и управляющие компании будут отправлены через почту портала. С этого дня по
            ним считается срок ответа.
          </p>
          <p className="tk-line">Пока почта не настроена, письма остаются во внутреннем ящике портала и наружу не уходят. Отозвать отправленное письмо нельзя.</p>
        </ConfirmDialog>
      )}

      {done && (
        <ConfirmDialog
          title="Письмо разобрано"
          confirmLabel="Убрать из списка"
          onCancel={() => setDone(null)}
          onConfirm={async () => {
            await lettersApi.unparsedDone(done.unparsed_id);
            setDone(null);
            unparsed.reload();
          }}
        >
          <p className="tk-line">
            Письмо «{cut(done.subject, 120) || 'без темы'}» пропадёт из списка неразобранных. Сам ответ при этом никуда не запишется — сначала отметьте его у
            нужной заявки кнопкой «Отметить ответ».
          </p>
        </ConfirmDialog>
      )}
    </section>
  );
}

export default function Review({ onChanged }: TaskTabProps) {
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [mun, setMun] = useState('');
  const [sev, setSev] = useState(0);
  const [replyMun, setReplyMun] = useState<Reply | ''>('');
  const [replyUk, setReplyUk] = useState<Reply | ''>('');
  const [channel, setChannel] = useState('');
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<ReviewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [msg, setMsg] = useState<Msg | null>(null);
  const [act, setAct] = useState<Act | null>(null);
  const [cardId, setCardId] = useState<number | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [by, setBy] = useState<WithdrawBy | null>(null);
  const [replyFrom, setReplyFrom] = useState<ReplyFrom | null>(null);
  const [replyAnswer, setReplyAnswer] = useState<ReplyAnswer | null>(null);
  const [showImport, setShowImport] = useState(false);
  const [importFile, setImportFile] = useState<File | null>(null);
  const [importPreview, setImportPreview] = useState<any>(null);
  const [importLoading, setImportLoading] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);
  const [importSuccess, setImportSuccess] = useState<string | null>(null);
  const seq = useRef(0);

  const filtered = q !== '' || mun !== '' || sev !== 0 || replyMun !== '' || replyUk !== '' || channel !== '';

  // поиск срабатывает, когда человек перестал печатать
  useEffect(() => {
    const t = window.setTimeout(() => setQ(search.trim()), 400);
    return () => window.clearTimeout(t);
  }, [search]);

  // новый отбор — с первой страницы и без прежних отметок: отмечено только то, что видно
  useEffect(() => {
    setOffset(0);
    setSelected(new Set());
  }, [q, mun, sev, replyMun, replyUk, channel]);

  const load = useCallback(async () => {
    const my = ++seq.current;
    setLoading(true);
    try {
      const res = await tasksApi.review({ q, municipality: mun, severity: sev, reply_mun: replyMun, reply_uk: replyUk, channel, limit: PAGE, offset });
      if (seq.current !== my) return;
      if (res.items.length === 0 && res.total > 0 && offset > 0) {
        setOffset(Math.max(0, (Math.ceil(res.total / PAGE) - 1) * PAGE)); // страница опустела — на последнюю
        return;
      }
      setData(res);
      setError(null);
      // заявки, которых в списке уже нет, из отмеченных убираем
      const alive = new Set(res.all_ids);
      setSelected((prev) => {
        const next = new Set([...prev].filter((id) => alive.has(id)));
        return next.size === prev.size ? prev : next;
      });
    } catch (e) {
      if (seq.current === my) setError(errorText(e));
    } finally {
      if (seq.current === my) setLoading(false);
    }
  }, [q, mun, sev, replyMun, replyUk, channel, offset]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (msg?.kind !== 'ok') return;
    const t = window.setTimeout(() => setMsg(null), 8000);
    return () => window.clearTimeout(t);
  }, [msg]);

  const reset = () => {
    setSearch('');
    setQ('');
    setMun('');
    setSev(0);
    setReplyMun('');
    setReplyUk('');
    setChannel('');
  };

  const after = (text: string) => {
    setAct(null);
    setBy(null);
    setSelected(new Set());
    setMsg({ kind: 'ok', text });
    void load();
    onChanged();
  };

  const toggle = (id: number) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const askPromote = async () => {
    const ids = [...selected];
    setPreparing(true);
    try {
      const preview = await tasksApi.promote(ids, true);
      setAct({ kind: 'promote', ids, preview });
    } catch (e) {
      setMsg({ kind: 'error', text: errorText(e) });
    } finally {
      setPreparing(false);
    }
  };

  const askReply = (taskId: number) => {
    setReplyFrom(null);
    setReplyAnswer(null);
    setAct({ kind: 'reply', taskId, address: data?.items.find((t) => t.task_id === taskId)?.address ?? null });
  };

  const handleImportFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      setImportFile(file);
      setImportError(null);
      setImportPreview(null);
      setImportSuccess(null);
    }
  };

  const doImportPreview = async () => {
    if (!importFile) return;
    setImportLoading(true);
    setImportError(null);
    try {
      const preview = await importApi.preview(importFile);
      setImportPreview(preview);
    } catch (e) {
      setImportError(errorText(e));
    } finally {
      setImportLoading(false);
    }
  };

  const doImportExecute = async () => {
    if (!importFile) return;
    setImportLoading(true);
    setImportError(null);
    try {
      const result = await importApi.execute(importFile);
      setImportSuccess(`Готово: создано ${result.created}, пропущено дублей ${result.skipped_duplicate}, ошибок ${result.errors}.`);
      setImportFile(null);
      setImportPreview(null);
      setShowImport(false);
      void load();
      onChanged();
    } catch (e) {
      setImportError(errorText(e));
    } finally {
      setImportLoading(false);
    }
  };

  const closeImport = () => {
    setShowImport(false);
    setImportFile(null);
    setImportPreview(null);
    setImportError(null);
    setImportSuccess(null);
  };

  if (!data) {
    if (error) {
      return (
        <Notice kind="error" action={<BigButton onClick={() => void load()}>Повторить</BigButton>}>
          {error}
        </Notice>
      );
    }
    return <LoadingLine>Загружаем заявки…</LoadingLine>;
  }

  const pageIds = data.items.map((t) => t.task_id);
  const pageAllSelected = pageIds.length > 0 && pageIds.every((id) => selected.has(id));
  const pages = Math.max(1, Math.ceil(data.total / PAGE));
  const page = Math.floor(offset / PAGE) + 1;
  const n = selected.size;

  const replySelect = (label: string, value: Reply | '', set: (v: Reply | '') => void) => (
    <label className="tk-select">
      <span>{label}</span>
      <select value={value} onChange={(e) => set(e.target.value as Reply | '')}>
        <option value="">все</option>
        {REPLIES.map((r) => (
          <option key={r.value} value={r.value}>
            {r.label}
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <div className="tk-tab">
      <Hint
        id="review"
        lines={[
          'Здесь новые заявки. По каждой уже ушло письмо в муниципалитет — ждём ответа 3 рабочих дня.',
          'Если за это время никто не ответит, заявка сама перейдёт к инспектору. Делать для этого ничего не нужно.',
          'Срочную заявку можно передать раньше: отметьте её галочкой и нажмите «Передать инспектору».',
          'Заявку, которую отозвали или которая не подлежит рассмотрению, отметьте и нажмите «Отозвана» или «Отклонить».',
        ]}
      />

      <p className="tk-summary">
        Всего на рассмотрении — <b>{countTasks(data.counts.review)}</b>. {filtered ? 'Среди отобранных: ' : 'Из них: '}серьёзных (4 и 5) —{' '}
        <b>{filtered ? data.counts.shown_urgent : data.counts.urgent}</b>, возвратов — <b>{filtered ? data.counts.shown_returned : data.counts.returned}</b>.
      </p>

      <div className="tk-filters" role="group" aria-label="Отбор заявок">
        <label className="tk-select tk-select-wide">
          <span>Поиск по адресу и тексту</span>
          <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="например: Свердлова или щиток" />
        </label>
        <label className="tk-select">
          <span>Округ</span>
          <select value={mun} onChange={(e) => setMun(e.target.value)}>
            <option value="">все округа</option>
            {data.municipalities.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </label>
        <label className="tk-select">
          <span>Серьёзность</span>
          <select value={sev} onChange={(e) => setSev(Number(e.target.value))}>
            <option value={0}>все</option>
            <option value={4}>4 и выше</option>
            <option value={3}>3 и выше</option>
          </select>
        </label>
        {replySelect('Ответ муниципалитета', replyMun, setReplyMun)}
        {replySelect('Ответ УК', replyUk, setReplyUk)}
        {(data.channels.length > 1 || channel !== '') && (
          <label className="tk-select">
            <span>Откуда пришла</span>
            <select value={channel} onChange={(e) => setChannel(e.target.value)}>
              <option value="">все</option>
              {data.channels.map((c) => (
                <option key={c} value={c}>
                  {channelLabel(c)}
                </option>
              ))}
            </select>
          </label>
        )}
        {filtered && (
          <>
            <span className="tk-filters-count">
              Показано {data.total} из {data.counts.review}
            </span>
            <BigButton onClick={reset}>Сбросить</BigButton>
          </>
        )}
        {loading && <span className="tk-filters-count">Обновляем список…</span>}
        <div className="tk-filters-extra">
          <BigButton variant="primary" onClick={() => setShowImport(true)}>
            Загрузить заявки
          </BigButton>
        </div>
      </div>

      {error && (
        <Notice kind="error" action={<BigButton onClick={() => void load()}>Повторить</BigButton>}>
          Список не обновился: {error} Показаны прежние заявки.
        </Notice>
      )}

      {data.counts.review === 0 ? (
        <EmptyState title="Заявок на рассмотрении нет">
          Все новые заявки уже переданы инспекторам или закрыты. Когда придут новые, они появятся здесь сами.
        </EmptyState>
      ) : data.total === 0 ? (
        <EmptyState title="По такому отбору заявок нет" action={<BigButton onClick={reset}>Сбросить отбор</BigButton>}>
          На рассмотрении {countTasks(data.counts.review)}, но ни одна не подходит под выбранные условия.
        </EmptyState>
      ) : (
        <>
          <div className="tk-select-bar">
            <BigButton
              onClick={() =>
                setSelected((prev) => {
                  const next = new Set(prev);
                  pageIds.forEach((id) => (pageAllSelected ? next.delete(id) : next.add(id)));
                  return next;
                })
              }
            >
              {pageAllSelected ? 'Снять отметки на странице' : 'Выбрать все на странице'}
            </BigButton>
            {data.total > pageIds.length && n < data.all_ids.length && (
              <BigButton onClick={() => setSelected(new Set(data.all_ids))}>Выбрать все {data.all_ids.length}</BigButton>
            )}
            {n > 0 && <BigButton onClick={() => setSelected(new Set())}>Снять все отметки</BigButton>}
          </div>

          <ul className="tk-list">
            {data.items.map((t) => (
              <ReviewRow key={t.task_id} t={t} checked={selected.has(t.task_id)} onToggle={() => toggle(t.task_id)} onOpen={() => setCardId(t.task_id)} onReply={() => askReply(t.task_id)} />
            ))}
          </ul>

          {pages > 1 && (
            <nav className="tk-pager" aria-label="Страницы списка">
              <BigButton disabled={page <= 1} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
                Назад
              </BigButton>
              <span>
                Страница {page} из {pages}
              </span>
              <BigButton disabled={page >= pages} onClick={() => setOffset(offset + PAGE)}>
                Дальше
              </BigButton>
            </nav>
          )}
        </>
      )}

      <MailBlock />

      {n > 0 && (
        <div className="tk-actionbar" role="region" aria-label="Действия с выбранными заявками">
          <span className="tk-actionbar-count">Выбрано: {n}</span>
          <BigButton variant="primary" disabled={preparing} onClick={() => void askPromote()}>
            {preparing ? 'Считаем, кому передать…' : 'Передать инспектору'}
          </BigButton>
          <BigButton
            onClick={() => {
              setBy(null);
              setAct({ kind: 'withdraw', ids: [...selected] });
            }}
          >
            Отозвана
          </BigButton>
          <BigButton disabled={n !== 1} onClick={() => askReply([...selected][0])}>
            Отметить ответ
          </BigButton>
          <BigButton onClick={() => setAct({ kind: 'out-of-scope', ids: [...selected] })}>
            Не наша тема
          </BigButton>
          <BigButton variant="danger" onClick={() => setAct({ kind: 'reject', ids: [...selected] })}>
            Отклонить
          </BigButton>
          {n !== 1 && <span className="tk-actionbar-note tk-soft">«Отметить ответ» работает, когда выбрана ровно одна заявка: ответ приходит на письмо по одной заявке.</span>}
        </div>
      )}

      {msg && (
        <Notice kind={msg.kind} floating onClose={() => setMsg(null)}>
          {msg.text}
        </Notice>
      )}

      {cardId !== null && <TaskCardDialog taskId={cardId} onClose={() => setCardId(null)} />}

      {act?.kind === 'out-of-scope' && (
        <ConfirmDialog
          title="Перенести в «Не по теме»"
          confirmLabel={act.ids.length === 1 ? 'Перенести заявку' : 'Перенести заявки'}
          onCancel={() => setAct(null)}
          onConfirm={async () => {
            const result = await redirectApi.scope(act.ids, true);
            after(result.changed ? `Перенесено в «Не по теме»: ${countTasks(result.changed)}.` : 'Выбранные заявки уже в списке «Не по теме».');
          }}
        >
          <p className="tk-line">
            <b>{countTasks(act.ids.length)}</b> {act.ids.length === 1 ? 'переместится' : 'переместятся'} на вкладку «Не по теме» и {act.ids.length === 1 ? 'пропадёт' : 'пропадут'} из
            этого списка. Там {act.ids.length === 1 ? 'её' : 'их'} перенаправляют в другую организацию. Семь дней на перенаправление считаются с даты поступления заявки.
          </p>
        </ConfirmDialog>
      )}

      {act?.kind === 'reply' && (
        <ConfirmDialog
          title="Отметить ответ на письмо"
          confirmLabel="Отметить ответ"
          canConfirm={replyFrom !== null && replyAnswer !== null}
          onCancel={() => setAct(null)}
          onConfirm={async () => {
            if (!replyFrom || !replyAnswer) return;
            const res = await lettersApi.reply(act.taskId, replyFrom, replyAnswer);
            after(`Ответ отмечен. Состояние заявки теперь: «${res.status_name}».`);
          }}
        >
          <p className="tk-line">
            {act.address ? (
              <>
                Заявка: <b>{act.address}</b>.{' '}
              </>
            ) : null}
            Отмечайте ответ здесь, если он пришёл не через систему — по телефону, на бумаге или на другую почту.
          </p>
          <fieldset className="tk-fieldset">
            <legend>Кто ответил (выберите одно)</legend>
            <div className="tk-radio-cards">
              {REPLY_FROM.map((w) => (
                <label key={w.value} className={`tk-radio-card${replyFrom === w.value ? ' on' : ''}`}>
                  <input type="radio" name="tk-reply-from" checked={replyFrom === w.value} onChange={() => setReplyFrom(w.value)} />
                  <span>
                    <b>{w.label}</b>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset className="tk-fieldset">
            <legend>Что ответили (выберите одно) — и что после этого будет с заявкой</legend>
            <div className="tk-radio-cards">
              {REPLY_ANSWERS.map((w) => (
                <label key={w.value} className={`tk-radio-card${replyAnswer === w.value ? ' on' : ''}`}>
                  <input type="radio" name="tk-reply-answer" checked={replyAnswer === w.value} onChange={() => setReplyAnswer(w.value)} />
                  <span>
                    <b>{w.label}</b>
                    <span className="tk-radio-text">{w.then}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          <p className="tk-line">Ответ запишется в историю заявки. Отменить отметку будет нельзя.</p>
        </ConfirmDialog>
      )}

      {act?.kind === 'promote' && (
        <ConfirmDialog
          title="Передать инспекторам"
          confirmLabel={`Передать ${countTasks(act.preview.promoted)}`}
          canConfirm={act.preview.promoted > 0}
          wide
          onCancel={() => setAct(null)}
          onConfirm={async () => {
            const res = await tasksApi.promote(act.ids, false);
            after(`Инспекторам передано: ${countTasks(res.promoted)}.`);
          }}
        >
          {act.preview.promoted === 0 ? (
            <p className="tk-line">Ни одну из выбранных заявок передать нельзя: они уже не на рассмотрении. Закройте окно — список обновится.</p>
          ) : (
            <>
              <p className="tk-line">
                Система сама распределит <b>{countTasks(act.preview.promoted)}</b> между инспекторами — так, чтобы работа легла ровно. С этого дня
                по ним пойдёт срок 30 дней. Вернуть заявки обратно на рассмотрение будет нельзя.
                {act.preview.promoted < act.ids.length ? ` Остальные из выбранных (${act.ids.length - act.preview.promoted}) уже не на рассмотрении.` : ''}
              </p>
              <table className="tk-table">
                <caption>Кто что получит. Объём работы — в условных единицах; загрузка — на сколько рабочих дней у инспектора работы до и после передачи.</caption>
                <thead>
                  <tr>
                    <th scope="col">Инспектор</th>
                    <th scope="col">Получит заявок</th>
                    <th scope="col">Объём этих заявок</th>
                    <th scope="col">Вся его работа: было → станет</th>
                  </tr>
                </thead>
                <tbody>
                  {act.preview.by_inspector.map((r) => (
                    <tr key={r.user_id}>
                      <th scope="row">{r.name}</th>
                      <td>{r.tasks}</td>
                      <td>{r.points}</td>
                      <td>
                        работы на {r.days_before} → {r.days_after} дн.
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </ConfirmDialog>
      )}

      {act?.kind === 'withdraw' && (
        <ConfirmDialog
          title="Заявка отозвана"
          confirmLabel={`Закрыть как отозванные: ${act.ids.length}`}
          danger
          canConfirm={by !== null}
          onCancel={() => setAct(null)}
          onConfirm={async () => {
            if (!by) return;
            const res = await tasksApi.withdraw(act.ids, by);
            after(`Закрыто как отозванные: ${countTasks(res.n)}.`);
          }}
        >
          <p className="tk-line">
            <b>{countTasks(act.ids.length)}</b> {act.ids.length === 1 ? 'будет закрыта как отозванная и не попадёт' : 'будут закрыты как отозванные и не попадут'}{' '}
            к инспекторам. Вернуть обратно в список будет нельзя.
          </p>
          <fieldset className="tk-fieldset">
            <legend>Кто отозвал (выберите одно)</legend>
            <div className="tk-radio-cards">
              {WITHDRAWERS.map((w) => (
                <label key={w.value} className={`tk-radio-card${by === w.value ? ' on' : ''}`}>
                  <input type="radio" name="tk-withdraw-by" checked={by === w.value} onChange={() => setBy(w.value)} />
                  <span>
                    <b>{w.label}</b>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
        </ConfirmDialog>
      )}

      {act?.kind === 'reject' && (
        <ConfirmDialog
          title="Отклонить"
          confirmLabel={`Отклонить: ${act.ids.length}`}
          danger
          textLabel="Причина отклонения"
          textRequired
          textMinLength={3}
          onCancel={() => setAct(null)}
          onConfirm={async (text) => {
            const res = await tasksApi.reject(act.ids, text);
            after(`Отклонено: ${countTasks(res.n)}.`);
          }}
        >
          <p className="tk-line">
            <b>{countTasks(act.ids.length)}</b> {act.ids.length === 1 ? 'будет отклонена и закрыта: к инспекторам она не попадёт' : 'будут отклонены и закрыты: к инспекторам они не попадут'}.
            Причина запишется в историю каждой заявки. Вернуть обратно в список будет нельзя.
          </p>
        </ConfirmDialog>
      )}

      {showImport && (
        <ConfirmDialog
          title="Загрузить заявки из файла"
          confirmLabel={importPreview ? 'Загрузить' : 'Показать превью'}
          cancelLabel="Закрыть"
          onCancel={closeImport}
          onConfirm={importPreview ? doImportExecute : doImportPreview}
          canConfirm={importPreview ? !importLoading : !!importFile && !importLoading}
          wide
        >
          {!importPreview ? (
            <>
              <p className="tk-line">
                Принимаются файлы <b>.xlsx</b> и <b>.json</b>. Колонки сопоставятся со справочником автоматически —
                их можно поправить в таблице ниже перед загрузкой.
              </p>
              <div className="tk-field">
                <label htmlFor="import-file">Файл</label>
                <input
                  id="import-file"
                  type="file"
                  accept=".xlsx,.json"
                  onChange={handleImportFileChange}
                  disabled={importLoading}
                />
                {importFile && <p className="tk-field-note">Выбран: {importFile.name} ({Math.round(importFile.size / 1024)} КБ)</p>}
              </div>
              {importError && <Notice kind="error">{importError}</Notice>}
            </>
          ) : (
            <>
              <p className="tk-line">
                <b>Превью загрузки:</b> всего строк — {importPreview.stats.total}, годных — {importPreview.stats.valid},
                дублей — {importPreview.stats.duplicates}, с ошибками — {importPreview.stats.invalid}.
              </p>
              {importPreview.errors.length > 0 && (
                <div className="tk-field-note" style={{ color: 'var(--alert, #c00)' }}>
                  Ошибки: {importPreview.errors.map((e: any) => `стр.${e.row} ${e.field}: ${e.message}`).join('; ')}
                </div>
              )}
              <div className="tk-table-wrap">
                <table className="tk-table">
                  <thead>
                    <tr>
                      <th>Колонка файла</th>
                      <th>Наше поле</th>
                      <th>Пример</th>
                    </tr>
                  </thead>
                  <tbody>
                    {importPreview.columns.map((c: any, i: number) => (
                      <tr key={i}>
                        <td>{c.file_column}</td>
                        <td>
                          <select
                            value={c.mapped_field || ''}
                            onChange={(e) => {
                              const next = [...importPreview.columns];
                              next[i] = { ...next[i], mapped_field: e.target.value || null };
                              setImportPreview({ ...importPreview, columns: next });
                            }}
                          >
                            <option value="">— не загружать —</option>
                            <option value="text">Текст обращения</option>
                            <option value="address">Адрес</option>
                            <option value="applicant_email">Почта заявителя</option>
                            <option value="date">Дата</option>
                            <option value="topic">Тема</option>
                            <option value="municipality">Муниципалитет</option>
                            <option value="their_number">Их номер</option>
                            <option value="channel">Канал</option>
                          </select>
                        </td>
                        <td className="tk-soft">{c.sample}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {importSuccess && <Notice kind="ok">{importSuccess}</Notice>}
              {importError && <Notice kind="error">{importError}</Notice>}
            </>
          )}
        </ConfirmDialog>
      )}
    </div>
  );
}
