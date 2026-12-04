// Экран «Сводка ответов» (спека 2): доли исходов по ведомствам, число случаев каждого вида.
import { api } from '../api';
import type { AnswersSummaryData, AnswerOutcome, AgencyRow, CaseKind } from '../api';
import { arr, fmtNum, fmtPct } from '../lib';
import { useApi, useApp } from '../state';
import { Async, Card, Empty } from '../ui';

const OUTCOME_LABEL: Record<AnswerOutcome, string> = {
  empty: 'ответа нет',
  formal: 'формальный',
  done: 'устранено',
  promise: 'обещано',
  redirect: 'переадресовано',
  refusal: 'отказ',
  explain: 'разъяснение',
};

const KIND_LABEL: Record<CaseKind, string> = {
  broken_promise: 'невыполнённое обещание',
  open_promise: 'обещание без срока',
  returned: 'возвращались после «устранено»',
  ping_pong: 'переадресация по кругу',
  ignored: 'без ответа по существу',
};

export function AnswersSummary() {
  const { date } = useApp();
  const q = useApi(() => api.answersSummary({ date_from: date, date_to: date }), [date]);

  return (
    <div className="page">
      <h1>Сводка ответов ведомств</h1>
      <p className="hint">Доли исходов ответов по обращениям на дату {date}. Квартал сравнивается с тем же кварталом других ведомств.</p>

      <Async q={q} rows={8}>
        {(s: AnswersSummaryData) => (
          <>
            <div className="kpi-row">
              <Card title="Всего ответов">{fmtNum(s.total)}</Card>
              <Card title="Устранено">{fmtPct(s.share_done)}</Card>
              <Card title="Обещано">{fmtPct(s.share_promise)}</Card>
              <Card title="Переадресовано">{fmtPct(s.share_redirect)}</Card>
              <Card title="Отказов">{fmtPct(s.share_refusal)}</Card>
              <Card title="Формальных">{fmtPct(s.share_formal)}</Card>
              <Card title="Без ответа">{fmtPct(s.share_empty)}</Card>
              <Card title="Разъяснений">{fmtPct(s.share_explain)}</Card>
            </div>

            <h2>По ведомствам</h2>
            <table className="table">
              <thead>
                <tr>
                  <th>Ведомство</th>
                  <th>Ответов</th>
                  <th>«Устранено»</th>
                  <th>«Обещано»</th>
                  <th>«Переадресовано»</th>
                  <th>Отказов</th>
                  <th>Формальных</th>
                </tr>
              </thead>
              <tbody>
                {arr(s.agency_by).map((a: AgencyRow) => (
                  <tr key={a.agency}>
                    <td>{a.agency}</td>
                    <td className="num">{fmtNum(a.total)}</td>
                    <td className="num">{fmtPct(a.share_done)}</td>
                    <td className="num">{fmtPct(a.share_promise)}</td>
                    <td className="num">{fmtPct(a.share_redirect)}</td>
                    <td className="num">{fmtPct(a.share_refusal)}</td>
                    <td className="num">{fmtPct(a.share_formal)}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            <h2>Случаи</h2>
            <div className="kpi-row">
              {arr(Object.entries(s.cases_by_kind || {})).length === 0 ? (
                <Empty title="Случаев не найдено" compact />
              ) : (
                <div className="cases-grid">
                  {arr(Object.entries(s.cases_by_kind || {})).map(([kind, n]) => (
                    <Card key={kind} title={KIND_LABEL[kind as CaseKind] || kind}>
                      {fmtNum(n)}
                    </Card>
                  ))}
                </div>
              )}
            </div>

            <h2>По исходам</h2>
            <table className="table">
              <thead>
                <tr>
                  <th>Исход</th>
                  <th>Количество</th>
                  <th>Доля</th>
                </tr>
              </thead>
              <tbody>
                {arr(Object.entries(s.by_outcome)).map(([code, n]) => (
                  <tr key={code}>
                    <td>{OUTCOME_LABEL[code as AnswerOutcome] || code}</td>
                    <td className="num">{fmtNum(n)}</td>
                    <td className="num">{fmtPct(s.total ? n / s.total : 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            <p className="note">
              Исход определяется по тексту ответа: «устранено», «обещано», «переадресовано», «отказ»,
              «формальный», «без ответа», «разъяснение». Цитата-основание показана в карточке обращения.
            </p>
          </>
        )}
      </Async>
    </div>
  );
}
