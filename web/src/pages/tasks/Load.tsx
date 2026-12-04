// Спека 4, ЧАСТЬ 4 «Нагрузка» (владелец части — Миша). Это заглушка: замените файл своей вкладкой.
// Запросы кладите в loadApi.ts (берите `call` из ./api), общие детали — из ./kit.
import { EmptyState } from './kit';
import type { TaskTabProps } from './kit';

export default function Load(_props: TaskTabProps) {
  return (
    <EmptyState title="Этот раздел в работе">
      Здесь будет загрузка каждого инспектора, сигналы «не успеваю» и «срок горит» и перенос заявок между инспекторами.
    </EmptyState>
  );
}
