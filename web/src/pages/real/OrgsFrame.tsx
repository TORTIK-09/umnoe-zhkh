// Рейтинг управляющих компаний (спека 3) внутри приложения. Сам отчёт — готовая страница с вшитыми
// данными; сервер отдаёт её только после входа, поэтому она показывается во вложенном окне.
import { useEffect, useState } from 'react';
import { request } from '../../api';

export default function OrgsFrame() {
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

  if (error) {
    return (
      <div className="page">
        <h1>Управляющие компании</h1>
        <p role="alert" style={{ fontSize: 16 }}>{error}</p>
      </div>
    );
  }
  if (html === null) {
    return (
      <div className="page">
        <h1>Управляющие компании</h1>
        <p style={{ fontSize: 16 }}>Загружаем рейтинг компаний…</p>
      </div>
    );
  }
  return (
    <iframe
      title="Рейтинг управляющих компаний"
      srcDoc={html}
      sandbox="allow-scripts"
      style={{ width: '100%', height: 'calc(100vh - 150px)', minHeight: 560, border: 0, background: '#fff', borderRadius: 8 }}
    />
  );
}
