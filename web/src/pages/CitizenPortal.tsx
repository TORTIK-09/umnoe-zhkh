import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../api';
import type { HouseDirectoryItem, PortalComplaint, PortalEmail, PortalUser } from '../api';
import { Card } from '../ui';

const EXAMPLES = [
  {
    label: 'Холодные батареи в подъезде',
    topic: 'heating',
    text: 'В первом подъезде уже четвёртый день ледяные батареи, стояк отопления завоздушен, в квартире 14 градусов. УК на звонки не реагирует.',
  },
  {
    label: 'Течь кровли на верхнем этаже',
    topic: 'roof',
    text: 'На верхнем этаже сильно протекает крыша после дождя, мокрый потолок в подъезде и квартире, вода капает на электрощиток.',
  },
  {
    label: 'Затопление подвала и запах канализации',
    topic: 'sewer',
    text: 'В подвале дома прорвало канализационную трубу, стоит вода и сильный запах нечистот по всему первому этажу уже три дня.',
  },
  {
    label: 'Не работает лифт',
    topic: 'elevator',
    text: 'Лифт во 2 подъезде не работает уже вторые сутки, двери заедает, пожилые жильцы не могут подняться на верхние этажи.',
  },
];

export function CitizenPortal({
  user,
  initialMail,
  onClearInitialMail,
}: {
  user: PortalUser;
  initialMail?: PortalEmail | null;
  onClearInitialMail?: () => void;
}) {
  const [houses, setHouses] = useState<HouseDirectoryItem[]>([]);
  const [intake, setIntake] = useState(false);
  useEffect(() => {
    let alive = true;
    api.authOptions().then((o) => alive && setIntake(o.citizen_intake));
    return () => {
      alive = false;
    };
  }, []);
  const [houseQuery, setHouseQuery] = useState('');
  const [houseId, setHouseId] = useState<number | null>(user.house_id ?? null);
  const [rawAddress, setRawAddress] = useState(user.address ?? '');
  const [entrance, setEntrance] = useState(user.entrance ? String(user.entrance) : '1');
  const [apartment, setApartment] = useState(user.apartment ? String(user.apartment) : '14');
  const [phone, setPhone] = useState(user.phone ?? '');
  const [topic, setTopic] = useState('');
  const [text, setText] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [complaints, setComplaints] = useState<PortalComplaint[]>([]);
  const [emails, setEmails] = useState<PortalEmail[]>([]);
  const [loading, setLoading] = useState(true);
  const [activeMail, setActiveMail] = useState<PortalEmail | null>(initialMail ?? null);

  const loadData = async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const [cRes, eRes] = await Promise.all([api.myComplaints(), api.myEmails()]);
      setComplaints(cRes.items);
      setEmails(eRes.items);
    } catch (err) {
      if (!silent) {
        setError(err instanceof Error ? err.message : 'Не удалось загрузить обращения');
      }
    } finally {
      if (!silent) setLoading(false);
    }
  };

  useEffect(() => {
    loadData(false);
    const id = window.setInterval(() => loadData(true), 4000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    if (initialMail) setActiveMail(initialMail);
  }, [initialMail]);

  // Автозакрытие отбивки о письме через 4.5 секунды
  useEffect(() => {
    if (!activeMail) return;
    const t = window.setTimeout(() => {
      setActiveMail(null);
      onClearInitialMail?.();
    }, 4500);
    return () => window.clearTimeout(t);
  }, [activeMail]);

  useEffect(() => {
    let active = true;
    api
      .housesDirectory(houseQuery, 50)
      .then((list) => {
        if (!active) return;
        setHouses(list);
        if (houseId === null && list.length > 0 && !houseQuery) {
          setHouseId(list[0].house_id);
          setRawAddress(list[0].address);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [houseQuery]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const created = await api.submitComplaint({
        text,
        house_id: houseId,
        raw_address: rawAddress,
        entrance: entrance ? Number(entrance) : null,
        apartment: apartment ? Number(apartment) : null,
        phone,
        topic,
      });
      setText('');
      if (created.email_notification) {
        setActiveMail(created.email_notification);
      }
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка при отправке жалобы');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="portal-page">
      {activeMail && (
        <div className="mail-banner card">
          <div className="mail-banner-head">
            <div>
              <span className="chip chip-status" style={{ '--c': 'var(--ok)' } as React.CSSProperties}>
                <i /> Письмо доставлено
              </span>
              <b style={{ marginLeft: '0.6rem' }}>{activeMail.subject}</b>
            </div>
            <button
              type="button"
              className="btn btn-small"
              onClick={() => {
                setActiveMail(null);
                onClearInitialMail?.();
              }}
            >
              Скрыть письмо
            </button>
          </div>
          <div className="mail-banner-meta num">
            <span>
              От: <b>{activeMail.from_email}</b>
            </span>
            <span>
              Кому: <b>{activeMail.to_email}</b>
            </span>
            <span>Время: {activeMail.created_at.replace('T', ' ')}</span>
            <span className="muted">{activeMail.smtp_info}</span>
          </div>
          <pre className="mail-preview-text">{activeMail.body_text}</pre>
        </div>
      )}

      <div className="portal-grid">
        {intake ? (
        <Card
          title="Подать запрос / жалобу в систему «Домовой»"
          aside={<span className="hint">Уведомления с <b>anisim@anisim-site.ru</b></span>}
        >
          <form onSubmit={handleSubmit} className="portal-form">
            {error && (
              <div className="auth-error" role="alert">
                {error}
              </div>
            )}

            <div className="field">
              <label>Поиск дома по улице/номеру и выбор из реестра Калининграда</label>
              <div className="form-row-2">
                <input
                  type="text"
                  placeholder="Поиск улицы или дома..."
                  value={houseQuery}
                  onChange={(e) => setHouseQuery(e.target.value)}
                />
                <select
                  value={houseId ?? ''}
                  onChange={(e) => {
                    const id = e.target.value ? Number(e.target.value) : null;
                    setHouseId(id);
                    const found = houses.find((h) => h.house_id === id);
                    if (found) setRawAddress(found.address);
                  }}
                >
                  <option value="">Ввести адрес вручную ниже</option>
                  {houses.map((h) => (
                    <option key={h.house_id} value={h.house_id}>
                      {h.address} ({h.district} · {h.uk_name})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="form-row-3">
              <div className="field">
                <label>Адрес дома</label>
                <input
                  type="text"
                  required
                  placeholder="Например: ул. Ленина, д. 12"
                  value={rawAddress}
                  onChange={(e) => setRawAddress(e.target.value)}
                />
              </div>
              <div className="field">
                <label>Подъезд</label>
                <input type="number" min={1} max={30} value={entrance} onChange={(e) => setEntrance(e.target.value)} />
              </div>
              <div className="field">
                <label>Квартира</label>
                <input type="number" min={1} max={1000} value={apartment} onChange={(e) => setApartment(e.target.value)} />
              </div>
            </div>

            <div className="form-row-2">
              <div className="field">
                <label>Категория обращения</label>
                <select value={topic} onChange={(e) => setTopic(e.target.value)}>
                  <option value="">Определить автоматически (NLP-классификатор «Домовой»)</option>
                  <option value="heating">Отопление</option>
                  <option value="hot_water">Горячая вода</option>
                  <option value="cold_water">Холодная вода</option>
                  <option value="sewer">Канализация и подвал</option>
                  <option value="roof">Кровля и водосток</option>
                  <option value="elevator">Лифт</option>
                  <option value="electric">Электрика и освещение</option>
                  <option value="gas">Газ и вентиляция</option>
                  <option value="entrance">Подъезд</option>
                  <option value="yard">Двор и мусор</option>
                  <option value="facade">Фасад и стены</option>
                  <option value="pests">Грызуны и насекомые</option>
                </select>
              </div>
              <div className="field">
                <label>Контактный телефон</label>
                <input
                  type="text"
                  placeholder="+7 (900) 000-00-00"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                />
              </div>
            </div>

            <div className="field">
              <label>Текст жалобы / обращения *</label>
              <textarea
                rows={4}
                required
                placeholder="Подробно опишите проблему, где она находится и как давно продолжается..."
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
              <div className="example-pills">
                <span className="hint">Быстрый пример:</span>
                {EXAMPLES.map((ex) => (
                  <button
                    key={ex.label}
                    type="button"
                    className="pill-btn"
                    onClick={() => {
                      setText(ex.text);
                      setTopic('');
                    }}
                  >
                    {ex.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="form-actions">
              <button type="submit" className="btn btn-primary" disabled={submitting}>
                {submitting ? 'Отправка в «Домовой» и на почту…' : 'Подать жалобу в систему'}
              </button>
              <span className="hint">
                Жалоба сразу поступает в базу «Домового», влияет на риск дома, передаётся работникам ЖКХ и дублируется письмом на{' '}
                <b>{user.email}</b>.
              </span>
            </div>
          </form>
        </Card>
        ) : (
          <Card title="Приём жалоб через портал отключён">
            <p className="hint" style={{ margin: 0 }}>
              Система собирает обращения из существующих каналов — портала обратной связи, диспетчерской, почты — и
              не принимает их сама. Подайте обращение через один из этих каналов; ранее поданные жалобы и ответы на
              них остаются ниже.
            </p>
          </Card>
        )}

        <Card
          title={`Письма на почту (${user.email})`}
          aside={<span className="num muted">От: anisim@anisim-site.ru</span>}
        >
          {emails.length === 0 ? (
            <div className="muted" style={{ padding: '1rem 0' }}>
              Писем пока нет. При регистрации, подаче жалобы и после её исправления работником письма появляются здесь и
              отправляются на вашу почту.
            </div>
          ) : (
            <div className="email-list">
              {emails.map((m) => (
                <div
                  key={m.email_id}
                  className={`email-item${activeMail?.email_id === m.email_id ? ' active' : ''}`}
                  onClick={() => setActiveMail(m)}
                >
                  <div className="email-item-top">
                    <span className={`mail-kind kind-${m.kind}`}>
                      {m.kind === 'registration'
                        ? 'Регистрация'
                        : m.kind === 'complaint_resolved'
                          ? 'Исправлено'
                          : 'Жалоба принята'}
                    </span>
                    <span className="num muted">{m.created_at.replace('T', ' ')}</span>
                  </div>
                  <div className="email-item-subj">{m.subject}</div>
                  <div className="email-item-from num">
                    От: {m.from_email} → {m.to_email}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card
        title={`Мои поданные жалобы (${complaints.length})`}
        aside={
          <button type="button" className="btn btn-small" onClick={() => loadData(false)}>
            Обновить статус
          </button>
        }
      >
        {loading ? (
          <div className="muted">Загрузка ваших обращений…</div>
        ) : complaints.length === 0 ? (
          <div className="muted">Вы ещё не подавали жалоб. Заполните форму выше, чтобы отправить обращение в систему.</div>
        ) : (
          <div className="complaints-list">
            {complaints.map((c) => (
              <div key={c.complaint_id} className={`complaint-card status-${c.status}`}>
                <div className="complaint-head">
                  <div className="complaint-ids">
                    <span className="num strong">Жалоба №{c.complaint_id}</span>
                    <span className="num muted">Реестр Домового #{c.appeal_id}</span>
                    <span className="chip chip-plain small">{c.topic_name}</span>
                  </div>
                  <span
                    className="chip chip-status"
                    style={
                      {
                        '--c':
                          c.status === 'resolved' ? 'var(--ok)' : c.status === 'in_progress' ? 'var(--accent)' : 'var(--watch)',
                      } as React.CSSProperties
                    }
                  >
                    <i />
                    {c.status_label}
                  </span>
                </div>
                <div className="complaint-addr">
                  <b>{c.address || c.raw_address}</b>
                  {c.entrance ? ` · подъезд ${c.entrance}` : ''}
                  {c.apartment ? ` · кв. ${c.apartment}` : ''}
                  <span className="num muted" style={{ marginLeft: '0.8rem' }}>
                    Подана: {c.created_at.replace('T', ' ')}
                  </span>
                </div>
                <div className="complaint-text">{c.text}</div>
                {c.worker_name && (
                  <div className="complaint-worker">
                    Исполнитель: <b>{c.worker_name}</b>
                  </div>
                )}
                {c.status === 'resolved' && c.resolution_note && (
                  <div className="complaint-resolution">
                    <div className="complaint-resolution-title">
                      Жалоба исправлена ({c.resolved_at?.replace('T', ' ')}) · Уведомление отправлено с anisim@anisim-site.ru
                    </div>
                    <div>{c.resolution_note}</div>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
