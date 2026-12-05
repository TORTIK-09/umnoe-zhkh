// Спека 5, пункт 4: «Шаблон сообщения» в карточке заявки, пока она «На рассмотрении».
// Готовый текст для управляющей компании или муниципалитета: скопировать и отправить самим.
import { useState } from 'react';
import { useApi } from '../../state';
import { BigButton, LoadingLine, Notice } from './kit';
import { spec5Api } from './spec5Api';
import type { TemplateTo } from './spec5Api';

const WHO: { key: TemplateTo; label: string }[] = [
  { key: 'uk', label: 'Управляющей компании' },
  { key: 'municipality', label: 'Муниципалитету' },
];

export function LetterTemplateBlock({ taskId }: { taskId: number }) {
  const [to, setTo] = useState<TemplateTo>('uk');
  const [copied, setCopied] = useState(false);
  const q = useApi(() => spec5Api.template(taskId, to), [taskId, to], `${taskId}:${to}`);
  const t = q.data;

  const copy = async () => {
    if (!t) return;
    const text = `${t.subject}\n\n${t.body}`;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const area = document.createElement('textarea');
      area.value = text;
      document.body.appendChild(area);
      area.select();
      document.execCommand('copy');
      area.remove();
    }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2500);
  };

  return (
    <div className="tk-template">
      <div className="tk-template-who" role="group" aria-label="Кому сообщение">
        {WHO.map((w) => (
          <BigButton key={w.key} variant={w.key === to ? 'primary' : 'secondary'} aria-pressed={w.key === to} onClick={() => setTo(w.key)}>
            {w.label}
          </BigButton>
        ))}
      </div>
      {t ? (
        <>
          <p className="tk-line">
            <b>Тема:</b> {t.subject}
          </p>
          <pre className="tk-template-text">{t.body}</pre>
          <p className="tk-field-note">Исполнитель отвечает одним из трёх слов: «принято», «решено» или «не решено» — ответ отметьте кнопкой «Отметить ответ».</p>
          <BigButton onClick={() => void copy()}>{copied ? 'Скопировано' : 'Скопировать текст'}</BigButton>
        </>
      ) : q.error ? (
        <Notice kind="error" action={<BigButton onClick={q.reload}>Повторить</BigButton>}>{q.error}</Notice>
      ) : (
        <LoadingLine>Готовим текст…</LoadingLine>
      )}
    </div>
  );
}
