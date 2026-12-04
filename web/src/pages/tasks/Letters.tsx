// Спека 4, ЧАСТЬ 2 «Письма» (владелец части — Анисим). Этот файл реализует вкладку.
import { useEffect, useState } from "react";
import { EmptyState } from "./kit";
import type { TaskTabProps } from "./kit";
import { call } from "./api";

export default function Letters(_props: TaskTabProps) {
  const [letters, setLetters] = useState<Array<{task_id: number; to_kind: string; reply: string; reply_at: string; reply_source: string; address: string; group_code: string}>>([]);

  useEffect(() => {
    async function loadLetters() {
      try {
        const resp = await call("/api/real/tasks/my/letters");
        setLetters(resp.data.letters || []);
      } catch (err) {
        console.error("Failed to load letters:", err);
      }
    }
    loadLetters();
  }, []);

  if (letters.length === 0) {
    return (
      <EmptyState title="Переписки нет">
        Здесь будет переписка по вашим заявкам: кому писали, когда и что ответили муниципалитет и управляющая компания.
      </EmptyState>
    );
  }

  return (
    <div>
      <h3>Переписка по заявкам</h3>
      <table>
        <thead>
          <tr>
            <th>№ заявки</th>
            <th>Кому</th>
            <th>Статус ответа</th>
            <th>Дата ответа</th>
            <th>Источник</th>
            <th>Адрес</th>
            <th>Тема</th>
          </tr>
        </thead>
        <tbody>
          {letters.map((l) => (
            <tr key={l.task_id}>
              <td>{l.task_id}</td>
              <td>
                {l.to_kind === "municipality"
                  ? "Муниципалитет"
                  : l.to_kind === "uk"
                    ? "УК"
                    : l.to_kind}
              </td>
              <td>
                {l.reply === "solved"
                  ? "Решено"
                  : l.reply === "accepted"
                    ? "Принято"
                    : l.reply === "not_solved"
                      ? "Не решено"
                      : "Нет ответа"}
              </td>
              <td>{l.reply_at ? new Date(l.reply_at).toLocaleDateString() : "—"}</td>
              <td>{l.reply_source || "ручное"}</td>
              <td>{l.address}</td>
              <td>{l.group_code}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}