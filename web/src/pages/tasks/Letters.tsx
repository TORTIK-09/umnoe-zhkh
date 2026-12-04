// Спека 4, часть 2: вкладка инспектора «Письма» — кому писали по его заявкам и что ответили.
import { useState } from 'react';
import { useApi } from '../../state';
import type { Reply } from './api';
import { BigButton, EmptyState, Hint, LoadingLine, Mark, Notice, dayWords } from './kit';
import type { TaskTabProps } from './kit';
import { lettersApi } from './lettersApi';
import type { Letter } from './lettersApi';
import { TaskCardDialog } from './TaskCard';

const FILTERS: { value: Reply | ''; label: string }[] = [
  { value: '', label: 'все' },
  { value: 'none', label: 'нет ответа' },
  { value: 'not_solved', label: 'не решено' },
  { value: 'accepted', label: 'принято' },
  { value: 'solved', label: 'решено' },
];

function sentWords(l: Letter): string {
  if (l.sent_at) return `Письмо от ${dayWords(l.sent_at)}`;
  return `Письмо подготовлено${l.created_at ? ` ${dayWords(l.created_at)}` : ''}, ещё не отправлено`;
}

function LetterRow({ l, onOpen }: { l: Letter; onOpen: () => void }) {
  const answered = !!l.reply && l.reply !== 'none';
  const details = [l.reply_at ? dayWords(l.reply_at) : '', l.reply_by].filter(Boolean).join(', ');
  return (
    <li className="tk-task">
      <div className="tk-task-main">
        <div className="tk-task-address">{l.address}</div>
        <div className="tk-task-sub">
          Тема: {l.group_name} · {l.municipality ? `Округ: ${l.municipality}` : 'Округ не указан'} · Заявка: {l.status_name.toLowerCase()}
        </div>
        <p className="tk-line">
          Кому: <b>{l.to_name}</b> · {sentWords(l)}
          {l.answer_until ? ` · Ответить просили до ${dayWords(l.answer_until)}` : ''}
        </p>
        <div className="tk-badges">
          {answered ? (
            <Mark tone={l.reply === 'not_solved' ? 'warn' : 'info'}>
              Ответ: {l.reply_name}
              {details ? ` (${details})` : ''}
            </Mark>
          ) : (
            <Mark>Ответа пока нет</Mark>
          )}
        </div>
      </div>
      <div className="tk-task-actions">
        <BigButton onClick={onOpen}>Открыть заявку</BigButton>
      </div>
    </li>
  );
}

export default function Letters(_props: TaskTabProps) {
  const [reply, setReply] = useState<Reply | ''>('');
  const [cardId, setCardId] = useState<number | null>(null);
  const q = useApi(() => lettersApi.my(reply), [reply]);
  const items = q.data?.items;

  return (
    <div className="tk-tab">
      <Hint
        id="letters"
        lines={[
          'Здесь письма по вашим открытым заявкам: кому писали, когда и что ответили.',
          'Письма система готовит и отправляет сама. Отвечать на них отсюда не нужно.',
          'Если ответили «не решено» — заявка остаётся у вас в работе. Откройте её, чтобы посмотреть подробности.',
        ]}
      />

      <div className="tk-filters" role="group" aria-label="Отбор писем">
        <label className="tk-select">
          <span>Ответ</span>
          <select value={reply} onChange={(e) => setReply(e.target.value as Reply | '')}>
            {FILTERS.map((f) => (
              <option key={f.value} value={f.value}>
                {f.label}
              </option>
            ))}
          </select>
        </label>
        {items && (
          <span className="tk-filters-count">
            {reply ? 'Найдено писем' : 'Всего писем'}: {items.length}
          </span>
        )}
        {reply !== '' && <BigButton onClick={() => setReply('')}>Сбросить</BigButton>}
        {q.loading && items && <span className="tk-filters-count">Обновляем список…</span>}
      </div>

      {q.error && (
        <Notice kind="error" action={<BigButton onClick={q.reload}>Повторить</BigButton>}>
          {q.error}
        </Notice>
      )}

      {!items ? (
        !q.error && <LoadingLine>Загружаем письма…</LoadingLine>
      ) : items.length === 0 ? (
        reply ? (
          <EmptyState title="Писем с таким ответом нет" action={<BigButton onClick={() => setReply('')}>Показать все письма</BigButton>}>
            Выберите другой ответ или покажите все письма.
          </EmptyState>
        ) : (
          <EmptyState title="Писем по вашим заявкам нет">
            Когда по заявке, которая сейчас у вас, есть письмо в муниципалитет или управляющую компанию, оно появится здесь.
          </EmptyState>
        )
      ) : (
        <ul className="tk-list">
          {items.map((l) => (
            <LetterRow key={l.letter_id} l={l} onOpen={() => setCardId(l.task_id)} />
          ))}
        </ul>
      )}

      {cardId !== null && <TaskCardDialog taskId={cardId} onClose={() => setCardId(null)} />}
    </div>
  );
}
