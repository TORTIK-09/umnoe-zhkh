// Экран «Список случаев» (спека 2): невыполненные обещания, возвраты, переадресации, игнор.
// Главная страница контроля ответов — список того, что нужно проверить, а не отчёт.
import { useState } from 'react';
import { api } from '../api';
import type { AnswersCasesPage, CaseKind } from '../api';
import { arr, fmtDate, fmtNum, isNum, plural } from '../lib';
import { useApi } from '../state';
import { Async, Empty } from '../ui';

const KIND_LABEL: Record<CaseKind, string> = {
  broken_promise: 'Невыполнённое обещание',
  open_promise: 'Обещание без срока',
  returned: 'Возвращались после «устранено»',
  ping_pong: 'Переадресация по кругу',
  ignored: 'Без ответа по существу',
};

export function AnswersCases() {
  const [kindFilter, setKindFilter] = useState<CaseKind | ''>('');
  const [agencyFilter, setAgencyFilter] = useState('');
  const [noSerial, setNoSerial] = useState(false);

  const query = useApi(
    () =>
      api.answersCases({
        kind: kindFilter || undefined,
        agency: agencyFilter || undefined,
        no_serial: noSerial || undefined,
        limit: 100,
        offset: 0,
      }),
    [kindFilter, agencyFilter, noSerial]
  );

  return (
    <div className="page">
      <h1>Случаи контроля ответов</h1>
      <p className="hint">
        Случаи — это то, что нужно проверить: где пообещали и не сделали, где вернулись после
        «устранено», где ответили формально. Это список для работы, а не отчёт.
      </p>

      <div className="filters">
        <label>
          Вид случая:
          <select value={kindFilter} onChange={(e) => setKindFilter(e.target.value as CaseKind)}>
            <option value="">все</option>
            {Object.entries(KIND_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label>
          Ведомство:
          <input
            value={agencyFilter}
            onChange={(e) => setAgencyFilter(e.target.value)}
            placeholder="министерство, администрация…"
          />
        </label>
        <label className="check-row">
          <input type="checkbox" checked={noSerial} onChange={(e) => setNoSerial(e.target.checked)} />
          Без серийных заявителей
        </label>
        <button className="btn" onClick={() => query.reload}>
          Применить
        </button>
      </div>

      <Async q={query} rows={8}>
        {(s: AnswersCasesPage) => {
          const items = arr(s.items);
          if (items.length === 0) {
            return <Empty title="Случаев не найдено" compact />;
          }

          return (
            <div className="cases-list">
              <div className="case-count">
                {fmtNum(items.length)} из {fmtNum(s.total)} {plural(items.length, 'случай', 'случая', 'случаев')}
              </div>
              {items.map((it) => (
                <section key={it.case_id} className="case-card">
                  <div className="case-head">
                    <span className={`kind-badge kind-${it.kind}`}>{KIND_LABEL[it.kind]}</span>
                    <span className="case-serial">{it.serial ? 'серийный' : ''}</span>
                  </div>
                  <div className="case-body">
                    <div className="case-side">
                      <div className="case-label">Обращение и ответ</div>
                      <div className="case-num">№{it.first_appeal_id} · {fmtDate(it.first_date)}</div>
                      <div className="case-address">
                        <a href={`/house/${it.house_id}`}>{it.address || `Дом ${it.house_id}`}</a>
                      </div>
                      <div className="case-agency">{it.first_agency || '—'}</div>
                      <div className="case-outcome">
                        Исход: {it.first_outcome}
                        {it.first_evidence ? (
                          <div className="case-evidence">
                            «{it.first_evidence}»
                          </div>
                        ) : null}
                      </div>
                      {it.due_date ? (
                        <div className="case-due">Срок: {it.due_date}</div>
                      ) : null}
                    </div>
                    <div className="case-arrow">→</div>
                    <div className="case-side">
                      <div className="case-label">Повторная жалоба</div>
                      <div className="case-num">№{it.next_appeal_id} · {fmtDate(it.next_date)}</div>
                      <div className="case-outcome">Исход: {it.next_outcome}</div>
                      {it.next_evidence ? (
                        <div className="case-evidence">«{it.next_evidence}»</div>
                      ) : null}
                      <div className="case-days">
                        Прошло дней: {isNum(it.days_after) ? fmtNum(it.days_after) : '—'}
                      </div>
                    </div>
                  </div>
                </section>
              ))}
            </div>
          );
        }}
      </Async>
    </div>
  );
}
