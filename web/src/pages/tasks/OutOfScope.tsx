// Спека 4, ЧАСТЬ 3 «Не по теме» (владелец части — Серго). Это заглушка: замените файл своей вкладкой.
// Вкладка одна и та же у администратора и у инспектора. Запросы кладите в redirectApi.ts
// (берите `call` из ./api), общие детали — из ./kit.
import { EmptyState } from './kit';
import type { TaskTabProps } from './kit';

export default function OutOfScope(_props: TaskTabProps) {
  return (
    <EmptyState title="Этот раздел в работе">
      Здесь будут заявки не по нашей теме: текст письма в нужную организацию, сообщение заявителю и кнопка «Запрос
      перенаправлен».
    </EmptyState>
  );
}
