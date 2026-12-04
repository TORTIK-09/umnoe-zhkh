// Экран «Насколько можно верить разбору» (спека 2). Размеченной вручную выборки ответов пока нет,
// поэтому точность не показываем: только то, что действительно посчитано.
import { ANSWER_OUTCOMES, ANSWER_OUTCOME_LABEL, CASE_KINDS, CASE_KIND_LABEL, api } from '../../api';
import type { AnswersProofData } from '../../api';
import { fmtDateLong, fmtNum, fmtPct } from '../../lib';
import { useApi } from '../../state';
import { Async } from '../../ui';
import { AnswersNotReady, AnswersTabs } from './AnswersCases';
import './answers.css';

export function AnswersProof() {
  const q = useApi<AnswersProofData>(() => api.answersProof(), []);

  return (
    <div className="page an">
      <AnswersTabs />
      <h1>Насколько можно верить разбору</h1>
      <p className="an-lead">
        Ответы разбирают правила: списки слов и шаблоны дат. Языковых моделей нет. Здесь честно показано, что о
        качестве этих правил известно, а что — нет. Цифры на этой странице — по всей области.
      </p>

      <Async q={q} rows={6}>
        {(s: AnswersProofData) => {
          if (s.ready === false) return <AnswersNotReady note={s.note} />;
          const total = s.outcomes_parsed || 0;
          const share = (n: number) => (total ? fmtPct(n / total) : '—');
          return (
            <>
              <div className="an-note" role="note">
                <p>
                  <b>Точность правил не измерена.</b> Чтобы её измерить, нужно вручную разметить 200 случайных ответов и
                  проверить 30 найденных случаев «обещание не выполнено». Такой разметки пока нет, поэтому доли
                  «совпало с человеком» здесь нет.
                </p>
                <p>Ниже — только подсчёты: сколько ответов разобрано и что в них найдено.</p>
              </div>

              <div className="an-kpis">
                <div className="an-kpi">
                  <span className="an-kpi-num">{fmtNum(total)}</span>
                  <span className="an-kpi-label">Ответов разобрано</span>
                </div>
                <div className="an-kpi">
                  <span className="an-kpi-num">{fmtNum(s.promises)}</span>
                  <span className="an-kpi-label">Ответов с обещанием</span>
                  <span className="an-kpi-hint">
                    Срок назван в {fmtNum(s.promises_with_due)}
                    {s.promises ? ` (${fmtPct(s.promises_with_due / s.promises)})` : ''}
                  </span>
                </div>
                <div className="an-kpi">
                  <span className="an-kpi-num">{fmtNum(s.answer_date_from_text)}</span>
                  <span className="an-kpi-label">Ответов с датой в тексте</span>
                  <span className="an-kpi-hint">У остальных дата ответа — оценка: 30 дней после обращения</span>
                </div>
                <div className="an-kpi">
                  <span className="an-kpi-num">{fmtNum(s.cases_found)}</span>
                  <span className="an-kpi-label">Случаев найдено</span>
                </div>
              </div>

              <h2>Как распределились исходы</h2>
              <div className="an-table-wrap">
                <table className="an-table">
                  <thead>
                    <tr>
                      <th>Исход ответа</th>
                      <th className="an-num">Ответов</th>
                      <th className="an-num">Доля</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ANSWER_OUTCOMES.map((code) => (
                      <tr key={code}>
                        <td>{ANSWER_OUTCOME_LABEL[code]}</td>
                        <td className="an-num">{fmtNum(s.by_outcome?.[code] ?? 0)}</td>
                        <td className="an-num">{share(s.by_outcome?.[code] ?? 0)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <h2>Сколько найдено случаев</h2>
              <div className="an-table-wrap">
                <table className="an-table">
                  <thead>
                    <tr>
                      <th>Вид случая</th>
                      <th className="an-num">Случаев</th>
                      <th className="an-num">Из них повторную жалобу подал серийный заявитель</th>
                    </tr>
                  </thead>
                  <tbody>
                    {CASE_KINDS.map((k) => (
                      <tr key={k}>
                        <td>{CASE_KIND_LABEL[k]}</td>
                        <td className="an-num">{fmtNum(s.cases_by_kind?.[k] ?? 0)}</td>
                        <td className="an-num">{fmtNum(s.cases_serial_by_kind?.[k] ?? 0)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <h2>Что нужно помнить</h2>
              <ul>
                <li>Правила могут ошибаться: каждый случай стоит прочитать, прежде чем делать выводы.</li>
                <li>
                  Случай находится по новой жалобе на тот же дом и ту же тему. Она может быть о другой проблеме в этом
                  доме — оба текста показаны рядом, чтобы это было видно.
                </li>
                <li>Выполнены ли работы на самом деле, система не знает: она видит только новые жалобы.</li>
              </ul>
              {s.created_at && <p className="an-muted">Разбор выполнен {fmtDateLong(s.created_at.slice(0, 10))}.</p>}
            </>
          );
        }}
      </Async>
    </div>
  );
}

export default AnswersProof;
