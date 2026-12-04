// Экран «Проверка качества» (спека 2): точность разбора ответов и доля подтверждённых случаев.
import { api } from '../api';
import type { AnswersProofData } from '../api';
import { arr, fmtNum } from '../lib';
import { useApi } from '../state';
import { Async, Card } from '../ui';

export function AnswersProof() {
  const q = useApi(() => api.answersProof(), []);

  return (
    <div className="page">
      <h1>Проверка качества разбора ответов</h1>
      <p className="hint">
        Точность правил разбора оценивается вручную на размеченной выборке (200 ответов, по 40 от пяти
        крупнейших ведомств). Цифры ниже — текущее состояние таблиц контроля ответов.
      </p>

      <Async q={q} rows={4}>
        {(s: AnswersProofData) => (
          <>
            <div className="kpi-row">
              <Card title="Разобрано ответов">{fmtNum(s.outcomes_parsed)}</Card>
              <Card title="Найдено случаев">{fmtNum(s.cases_found)}</Card>
            </div>

            <h2>Случаи по видам</h2>
            <table className="table">
              <thead>
                <tr><th>Вид случая</th><th>Количество</th></tr>
              </thead>
              <tbody>
                {arr(Object.entries(s.cases_by_kind || {})).map(([kind, n]) => (
                  <tr key={kind}>
                    <td>{kind}</td>
                    <td className="num">{fmtNum(n)}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div className="note">
              <p><b>Цель точности:</b> исход совпадает с разметкой человека не реже чем в 85% случаев;</p>
              <p><b>Цель по срокам:</b> срок извлечён верно не реже чем в 90% ответов, где он есть;</p>
              <p><b>Проверка случаев:</b> 30 найденных случаев `broken_promise` проверяются вручную — действительно ли вторая жалоба о том же.</p>
              <p className="small">{s.note}</p>
            </div>
          </>
        )}
      </Async>
    </div>
  );
}
