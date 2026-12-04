// Спека 4, часть 4: история загрузки за 30 дней. Два ряда — «открыто работы на конец дня» и
// «закрыто за день» — нарисованы двумя графиками друг под другом с общей осью дат: числа у них
// разного порядка, на одной шкале второй ряд был бы не виден. Всё важное продублировано словами
// и таблицей; наведение мышью только уточняет день.
import { useState } from 'react';
import { useSize } from '../../state';
import { BigButton, dayWords } from './kit';
import type { HistoryDay } from './loadApi';

const LEFT = 64;
const RIGHT = 16;
const TOP = 36;
const OPEN_H = 150;
const DONE_H = 80;
const GAP = 44;
const BOTTOM = 30;

/** Круглое число не меньше наибольшего значения — верх шкалы. */
function niceMax(v: number): number {
  if (v <= 4) return 4;
  const p = 10 ** Math.floor(Math.log10(v));
  for (const m of [1, 2, 4, 5, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}

export function LoadChart({ history }: { history: HistoryDay[] }) {
  const [ref, width] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const n = history.length;

  if (n < 2) return <p className="tk-line">Истории пока нет: она накапливается по дням.</p>;

  const first = history[0];
  const last = history[n - 1];
  const doneSum = history.reduce((s, d) => s + d.points_done, 0);
  const trend = last.points_open > first.points_open ? 'выросла' : 'сократилась';
  const summary =
    last.points_open === first.points_open
      ? `За ${n} дней очередь не изменилась: ${first.points_open} условных единиц работы.`
      : `За ${n} дней очередь ${trend} с ${first.points_open} до ${last.points_open} условных единиц работы.`;

  const w = Math.max(320, width || 720);
  const plotW = w - LEFT - RIGHT;
  const step = plotW / n;
  const cx = (i: number) => LEFT + step * (i + 0.5);
  const openMax = niceMax(Math.max(...history.map((d) => d.points_open)));
  const doneMax = niceMax(Math.max(...history.map((d) => d.points_done)));
  const openY = (v: number) => TOP + OPEN_H - (v / openMax) * OPEN_H;
  const doneTop = TOP + OPEN_H + GAP;
  const doneY = (v: number) => doneTop + DONE_H - (v / doneMax) * DONE_H;
  const height = doneTop + DONE_H + BOTTOM;
  const barW = Math.max(2, Math.min(24, step - 2));
  const line = history.map((d, i) => `${i ? 'L' : 'M'}${cx(i).toFixed(1)} ${openY(d.points_open).toFixed(1)}`).join(' ');
  const mid = Math.floor(n / 2);
  const day = hover !== null ? history[hover] : null;

  return (
    <div className="tk-chart">
      <div className="tk-chart-legend">
        <span>
          <span className="tk-chart-key tk-chart-key-line" aria-hidden="true" /> верхний график, линия — открыто работы на конец дня
        </span>
        <span>
          <span className="tk-chart-key tk-chart-key-bar" aria-hidden="true" /> нижний график, столбики — закрыто за день
        </span>
        <span className="tk-soft">Всё — в условных единицах работы.</span>
      </div>
      <div ref={ref} className="tk-chart-box">
        <svg
          width={w}
          height={height}
          role="img"
          aria-label={`${summary} Закрыто за это время: ${doneSum}. Точные числа по дням — в таблице под графиком.`}
          onMouseLeave={() => setHover(null)}
        >
          {/* открыто на конец дня */}
          <text className="tk-chart-text" x={LEFT} y={TOP - 14}>
            Открыто работы на конец дня
          </text>
          {[0, openMax / 2, openMax].map((v) => (
            <g key={`o${v}`}>
              <line className="tk-chart-grid" x1={LEFT} x2={w - RIGHT} y1={openY(v)} y2={openY(v)} />
              <text className="tk-chart-text" x={LEFT - 8} y={openY(v) + 5} textAnchor="end">
                {v}
              </text>
            </g>
          ))}
          <path className="tk-chart-line" d={line} />
          <circle className="tk-chart-dot" cx={cx(n - 1)} cy={openY(last.points_open)} r={4} />

          {/* закрыто за день */}
          <text className="tk-chart-text" x={LEFT} y={doneTop - 14}>
            Закрыто за день
          </text>
          {[0, doneMax].map((v) => (
            <g key={`d${v}`}>
              <line className="tk-chart-grid" x1={LEFT} x2={w - RIGHT} y1={doneY(v)} y2={doneY(v)} />
              <text className="tk-chart-text" x={LEFT - 8} y={doneY(v) + 5} textAnchor="end">
                {v}
              </text>
            </g>
          ))}
          {history.map((d, i) =>
            d.points_done > 0 ? (
              <rect key={d.date} className="tk-chart-bar" x={cx(i) - barW / 2} y={doneY(d.points_done)} width={barW} height={doneTop + DONE_H - doneY(d.points_done)} rx={2} />
            ) : null,
          )}

          {/* даты */}
          <text className="tk-chart-text" x={LEFT} y={height - 8}>
            {dayWords(first.date)}
          </text>
          {plotW > 520 && (
            <text className="tk-chart-text" x={cx(mid)} y={height - 8} textAnchor="middle">
              {dayWords(history[mid].date)}
            </text>
          )}
          <text className="tk-chart-text" x={w - RIGHT} y={height - 8} textAnchor="end">
            {dayWords(last.date)}
          </text>

          {/* выбранный день */}
          {hover !== null && day && (
            <g pointerEvents="none">
              <line className="tk-chart-cursor" x1={cx(hover)} x2={cx(hover)} y1={TOP} y2={doneTop + DONE_H} />
              <circle className="tk-chart-dot" cx={cx(hover)} cy={openY(day.points_open)} r={5} />
            </g>
          )}
          {history.map((d, i) => (
            <rect key={d.date} x={LEFT + step * i} y={TOP} width={step} height={doneTop + DONE_H - TOP} fill="transparent" onMouseEnter={() => setHover(i)} />
          ))}
        </svg>
      </div>
      <p className="tk-line tk-chart-readout">
        {day ? (
          <>
            <b>{dayWords(day.date)}:</b> открыто на конец дня — {day.points_open}, закрыто за день — {day.points_done}.
          </>
        ) : (
          <>
            <b>Сегодня, {dayWords(last.date)}:</b> открыто — {last.points_open}, закрыто за день — {last.points_done}. Наведите мышь на график, чтобы увидеть
            другой день, или откройте таблицу.
          </>
        )}
      </p>
      <p className="tk-line">
        {summary} Закрыто за это время: {doneSum}.
      </p>
      <div>
        <BigButton variant="quiet" aria-expanded={table} onClick={() => setTable(!table)}>
          {table ? 'Скрыть таблицу по дням' : 'Показать те же числа таблицей'}
        </BigButton>
      </div>
      {table && (
        <table className="tk-table">
          <caption>Работа по дням, в условных единицах.</caption>
          <thead>
            <tr>
              <th scope="col">День</th>
              <th scope="col">Открыто на конец дня</th>
              <th scope="col">Закрыто за день</th>
            </tr>
          </thead>
          <tbody>
            {[...history].reverse().map((d) => (
              <tr key={d.date}>
                <th scope="row">{dayWords(d.date)}</th>
                <td>{d.points_open}</td>
                <td>{d.points_done}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
