// «Машина времени»: ползунок даты, шаги, проигрывание. Одна на все экраны.
import { useEffect, useMemo, useRef } from 'react';
import { CalendarDays, ChevronDown } from 'lucide-react';
import { addDays, daysBetween, fmtDateLong, fmtMonth, weekday } from './lib';
import { useApp } from './state';
import { Segmented } from './ui';

export function TimeBar() {
  const { meta, liveDate, date, setDate, shift, playing, setPlaying, speed, setSpeed } = useApp();
  const panel = useRef<HTMLDetailsElement>(null);
  const total = Math.max(1, daysBetween(meta.date_min, meta.date_max));
  const idx = Math.max(0, Math.min(total, daysBetween(meta.date_min, liveDate)));
  const atEnd = liveDate >= meta.date_max;
  const atStart = liveDate <= meta.date_min;

  const months = useMemo(() => {
    const out: { pos: number; label: string; year: boolean }[] = [];
    for (let i = 0; i <= total; i++) {
      const d = addDays(meta.date_min, i);
      if (d.endsWith('-01')) out.push({ pos: i / total, label: fmtMonth(d).split(' ')[0], year: d.slice(5, 7) === '01' });
    }
    return out;
  }, [meta.date_min, total]);

  const togglePlay = () => {
    if (playing) {
      setPlaying(false);
      return;
    }
    if (atEnd) setDate(meta.date_min, true);
    setPlaying(true);
  };

  // Стрелки работают, когда открыта панель истории.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!panel.current?.open) return;
      const el = e.target as HTMLElement | null;
      const tag = el?.tagName ?? '';
      if (['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON', 'SUMMARY'].includes(tag) || el?.isContentEditable) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === 'ArrowLeft') shift(e.shiftKey ? -7 : -1);
      else if (e.key === 'ArrowRight') shift(e.shiftKey ? 7 : 1);
      else return;
      e.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [shift]);

  return (
    <details className="workspace-date" ref={panel} onToggle={(e) => {
      if (!e.currentTarget.open && playing) setPlaying(false);
    }}>
      <summary>
        <span>
          <CalendarDays size={17} strokeWidth={1.7} aria-hidden="true" />
          Дата данных <b>{fmtDateLong(liveDate)}</b>
          <span className="workspace-weekday">{weekday(liveDate)}{liveDate !== date ? ' · загрузка…' : ''}</span>
        </span>
        <span className="workspace-date-action">История данных <ChevronDown size={16} aria-hidden="true" /></span>
      </summary>
      <div className="timebar" aria-label="История данных">
        <div className="tb-controls">
          <button className={`tb-play${playing ? ' on' : ''}`} onClick={togglePlay} title={playing ? 'Остановить' : 'Проиграть ход времени'} aria-label={playing ? 'Остановить' : 'Проиграть'}>
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
              {playing ? <path d="M4 3h3v10H4zM9 3h3v10H9z" /> : <path d="M4.5 2.5v11l9-5.5z" />}
            </svg>
          </button>
          <div className="tb-steps">
            <button onClick={() => shift(-7)} disabled={atStart} title="На неделю назад (Shift + ←)">
              −нед
            </button>
            <button onClick={() => shift(-1)} disabled={atStart} title="На день назад (←)">
              −день
            </button>
          </div>
        </div>

        <div className="tb-slider">
          <input
            type="range"
            min={0}
            max={total}
            step={1}
            value={idx}
            onChange={(e) => {
              if (playing) setPlaying(false);
              setDate(addDays(meta.date_min, Number(e.target.value)));
            }}
            aria-label="Дата"
            aria-valuetext={fmtDateLong(liveDate)}
            style={{ ['--pos' as string]: `${(idx / total) * 100}%` }}
          />
          <div className="tb-months" aria-hidden="true">
            {months.map((m, i) => (
              <span key={i} className={m.year ? 'year' : ''} style={{ left: `${m.pos * 100}%` }}>
                {m.label}
              </span>
            ))}
          </div>
        </div>

        <div className="tb-controls">
          <div className="tb-steps">
            <button onClick={() => shift(1)} disabled={atEnd} title="На день вперёд (→)">
              +день
            </button>
            <button onClick={() => shift(7)} disabled={atEnd} title="На неделю вперёд (Shift + →)">
              +нед
            </button>
          </div>
          <Segmented
            label="Шаг проигрывания"
            value={speed === 1 ? 'd' : 'w'}
            onChange={(v) => setSpeed(v === 'd' ? 1 : 7)}
            options={[
              { value: 'd', label: 'день', title: 'Проигрывать по дню' },
              { value: 'w', label: 'неделя', title: 'Проигрывать по неделе' },
            ]}
          />
          <button className="btn btn-small" onClick={() => setDate(meta.date_max, true)} disabled={atEnd} title="К последнему дню данных">
            в конец
          </button>
        </div>
      </div>
    </details>
  );
}
