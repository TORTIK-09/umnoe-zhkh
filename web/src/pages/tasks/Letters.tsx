// Спека 4, ЧАСТЬ 2 «Письма» (владелец части — Анисим). Это заглушка: замените файл своей вкладкой.
// Запросы кладите в lettersApi.ts (берите `call` из ./api), общие детали — из ./kit.
import { EmptyState } from './kit';
import type { TaskTabProps } from './kit';

export default function Letters(_props: TaskTabProps) {
  return (
    <EmptyState title="Этот раздел в работе">
      Здесь будет переписка по вашим заявкам: кому писали, когда и что ответили муниципалитет и управляющая компания.
    </EmptyState>
  );
}
