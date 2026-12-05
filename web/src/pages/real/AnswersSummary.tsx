// Экран «Как отвечают ведомства» (спека 2): число случаев каждого вида, распределение исходов,
// таблица ведомств и тем. Второй план, для руководителя; квартал сравнивается между ведомствами.
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ANSWER_OUTCOMES, ANSWER_OUTCOME_LABEL, CASE_KINDS, CASE_KIND_LABEL, api } from '../../api';
import type { AgencyRow, AnswerGroupRow, AnswersSummaryData } from '../../api';
import { arr, fmtDateLong, fmtNum, fmtPct } from '../../lib';
import { useApi, useApp } from '../../state';
import { Async, Empty } from '../../ui';
import { AnswersHeader, AnswersNotReady } from './AnswersCases';
import './answers.css';

const QUARTER_NAME = ['I', 'II', 'III', 'IV'];
const TOP = 12;

/** «2026-1» → границы и название квартала. */
function quarter(code: string): { from: string; to: string; label: string } | null {
  const m = /^(\d{4})-([1-4])$/.exec(code);
  if (!m) return null;
  const year = Number(m[1]);
  const q = Number(m[2]);
  const pad = (n: number) => String(n).padStart(2, '0');
  const lastDay = new Date(Date.UTC(year, q * 3, 0)).getUTCDate();
  return {
    from: `${year}-${pad(q * 3 - 2)}-01`,
    to: `${year}-${pad(q * 3)}-${pad(lastDay)}`,
    label: `${QUARTER_NAME[q - 1]} квартал ${year} года`,
  };
}

function AgencyTable({ rows }: { rows: AgencyRow[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, TOP);
  return (
    <>
      <div className="an-table-wrap">
        <table className="an-table">
          <thead>
            <tr>
              <th>Ведомство</th>
              <th className="an-num">Ответов</th>
              <th className="an-num">Сообщили, что устранено</th>
              <th className="an-num">Пообещали сделать</th>
              <th className="an-num">Обещаний не выполнено</th>
              <th className="an-num">Формальных ответов</th>
              <th className="an-num">Переадресовали</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((a) => (
              <tr key={a.agency}>
                <td>{a.agency}</td>
                <td className="an-num">{fmtNum(a.total)}</td>
                <td className="an-num">{fmtPct(a.share_done)}</td>
                <td className="an-num">{fmtPct(a.share_promise)}</td>
                <td className="an-num">
                  {a.promises > 0 ? (
                    <>
                      {fmtPct(a.share_broken)}
                      <span className="an-sub">
                        {fmtNum(a.broken)} из {fmtNum(a.promises)}
                      </span>
                    </>
                  ) : (
                    'обещаний не было'
                  )}
                </td>
                <td className="an-num">{fmtPct(a.share_formal)}</td>
                <td className="an-num">{fmtPct(a.share_redirect)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > TOP && (
        <button type="button" className="btn an-more" onClick={() => setAll((v) => !v)}>
          {all ? 'Показать только крупнейшие' : `Показать все ведомства (${fmtNum(rows.length)})`}
        </button>
      )}
    </>
  );
}

function GroupTable({ rows }: { rows: AnswerGroupRow[] }) {
  return (
    <div className="an-table-wrap">
      <table className="an-table">
        <thead>
          <tr>
            <th>Тема</th>
            <th className="an-num">Ответов</th>
            <th className="an-num">Сообщили, что устранено</th>
            <th className="an-num">Пообещали сделать</th>
            <th className="an-num">Отказали или не нашли нарушений</th>
            <th className="an-num">Формальных ответов</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((g) => (
            <tr key={g.group_code}>
              <td>{g.group_name}</td>
              <td className="an-num">{fmtNum(g.total)}</td>
              <td className="an-num">{fmtPct(g.share_done)}</td>
              <td className="an-num">{fmtPct(g.share_promise)}</td>
              <td className="an-num">{fmtPct(g.share_refusal)}</td>
              <td className="an-num">{fmtPct(g.share_formal)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function AnswersSummary() {
  const { date } = useApp();
  const [period, setPeriod] = useState('');
  const sel = period ? quarter(period) : null;
  // правило «на дату»: берём обращения не позже выбранной даты; квартал — в своих границах
  const dateFrom = sel ? sel.from : undefined;
  const dateTo = sel ? (date && date < sel.to ? date : sel.to) : date || undefined;
  const q = useApi<AnswersSummaryData>(() => api.answersSummary({ date_from: dateFrom, date_to: dateTo }), [dateFrom, dateTo]);

  return (
    <div className="page an">
      <AnswersHeader title="Как отвечают ведомства">
        {sel ? `Показаны обращения за ${sel.label}` : 'Показаны все обращения'}
        {dateTo ? `, поданные не позже ${fmtDateLong(dateTo)}.` : '.'}
      </AnswersHeader>

      <Async q={q} rows={8}>
        {(s: AnswersSummaryData) => {
          if (s.ready === false) return <AnswersNotReady note={s.note} />;
          const quarters = arr(s.quarters);
          return (
            <>
              <section className="an-filters an-filters-period" aria-label="Период сводки">
                <label className="an-field">
                  <span>Период</span>
                  <select value={period} onChange={(e) => setPeriod(e.target.value)}>
                    <option value="">За всё время</option>
                    {quarters.map((code) => (
                      <option key={code} value={code}>
                        {quarter(code)?.label ?? code}
                      </option>
                    ))}
                  </select>
                </label>
                <p className="an-muted">
                  Ведомства сравниваются между собой внутри одного квартала. Годы между собой не сравниваем: до 2025 года
                  обращений собрано намного меньше.
                </p>
              </section>

              <h2>Случаи, которые нужно проверить</h2>
              {s.cases_total === 0 ? (
                <Empty title="Случаев за этот период не найдено" compact />
              ) : (
                <div className="an-kpis">
                  {CASE_KINDS.map((k) => (
                    <Link key={k} to={`/answers?kind=${k}`} className={`an-kpi${k === 'broken_promise' ? ' an-kpi-alert' : ''}`}>
                      <span className="an-kpi-num">{fmtNum(s.cases_by_kind?.[k] ?? 0)}</span>
                      <span className="an-kpi-label">{CASE_KIND_LABEL[k]}</span>
                    </Link>
                  ))}
                </div>
              )}

              <h2>Чем заканчиваются ответы</h2>
              {s.total === 0 ? (
                <Empty title="Ответов за этот период нет" compact />
              ) : (
                <>
                  <div className="an-table-wrap">
                    <table className="an-table an-outcomes">
                      <thead>
                        <tr>
                          <th>Исход ответа</th>
                          <th className="an-num">Ответов</th>
                          <th className="an-num">Доля</th>
                        </tr>
                      </thead>
                      <tbody>
                        {ANSWER_OUTCOMES.map((code) => {
                          const count = s.by_outcome?.[code] ?? 0;
                          const share = count / s.total;
                          return (
                            <tr key={code} data-outcome={code}>
                              <td>
                                {ANSWER_OUTCOME_LABEL[code]}
                                <span className="an-outcome-track" aria-hidden="true">
                                  <span style={{ inlineSize: `${Math.min(100, Math.max(0, share * 100))}%` }} />
                                </span>
                              </td>
                              <td className="an-num">{fmtNum(count)}</td>
                              <td className="an-num">{fmtPct(share)}</td>
                            </tr>
                          );
                        })}
                        <tr>
                          <td>
                            <b>Всего обращений</b>
                          </td>
                          <td className="an-num">
                            <b>{fmtNum(s.total)}</b>
                          </td>
                          <td className="an-num">100 %</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <p>
                    Обещание есть в {fmtNum(s.promises)} ответах (в том числе внутри ответов «устранено»). Срок назван в{' '}
                    {fmtNum(s.promises_with_due)} из них
                    {s.promises > 0 ? ` — это ${fmtPct(s.promises_with_due / s.promises)}.` : '.'}
                  </p>

                  <h2>По ведомствам</h2>
                  <AgencyTable rows={arr(s.agency_by)} />
                  <p className="an-muted">
                    «Обещаний не выполнено» — сколько ответов с обещанием закончились новой жалобой: срок прошёл, и позже
                    чем через 14 дней после него по тому же дому и теме написали снова. Доля считается от всех ответов
                    ведомства с обещанием.
                  </p>

                  <h2>По темам</h2>
                  <GroupTable rows={arr(s.group_by)} />
                </>
              )}

              <details className="an-note an-disclosure">
                <summary>Как читать сводку</summary>
                <p>
                  Исход определяется по словам в тексте ответа, без участия человека. Точность этих правил пока не
                  измерена. Подробнее — в разделе «Качество разбора».
                </p>
                <p>
                  Даты ответа в данных нет. Если в ответе нет слов «по состоянию на …», дата ответа — оценка: 30 дней
                  после обращения.
                </p>
              </details>
            </>
          );
        }}
      </Async>
    </div>
  );
}

export default AnswersSummary;
