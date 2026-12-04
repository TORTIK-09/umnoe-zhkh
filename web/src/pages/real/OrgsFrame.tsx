import { useEffect, useRef, useState } from 'react';
import { request } from '../../api';
import { useTheme } from '../../theme';
import './answers.css';

export default function OrgsFrame() {
  const { theme } = useTheme();
  const frame = useRef<HTMLIFrameElement>(null);
  const [html, setHtml] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    request<{ html: string }>('GET', '/real/orgs/page')
      .then((r) => alive && setHtml(r.html))
      .catch((e: unknown) => {
        const detail = (e as { detail?: string; message?: string })?.detail ?? (e as Error)?.message;
        if (alive) setError(detail || 'Не удалось загрузить рейтинг компаний');
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    frame.current?.contentWindow?.postMessage({ domovoyTheme: theme }, '*');
  }, [theme]);

  if (html === null) {
    return (
      <div className="page an">
        <h1>Рейтинг управляющих компаний</h1>
        {error ? <p role="alert">{error}</p> : <p role="status">Загружаем рейтинг компаний…</p>}
      </div>
    );
  }

  return <iframe ref={frame} className="orgs-frame" title="Рейтинг управляющих компаний" srcDoc={html} sandbox="allow-scripts"
    onLoad={() => frame.current?.contentWindow?.postMessage({ domovoyTheme: theme }, '*')} />;
}
