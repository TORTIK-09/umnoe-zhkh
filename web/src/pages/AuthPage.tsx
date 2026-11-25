import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api, setAuthSession } from '../api';
import type { CaptchaChallenge, HouseDirectoryItem, PortalEmail, PortalUser } from '../api';

const TOPICS_LIST = [
  { code: '', name: 'Определить тему автоматически (алгоритм «Домовой»)' },
  { code: 'heating', name: 'Отопление' },
  { code: 'hot_water', name: 'Горячая вода' },
  { code: 'cold_water', name: 'Холодная вода' },
  { code: 'sewer', name: 'Канализация и подвал' },
  { code: 'roof', name: 'Кровля и водосток' },
  { code: 'elevator', name: 'Лифт' },
  { code: 'electric', name: 'Электрика и освещение' },
  { code: 'gas', name: 'Газ и вентиляция' },
  { code: 'entrance', name: 'Подъезд' },
  { code: 'yard', name: 'Двор и вывоз мусора' },
  { code: 'facade', name: 'Фасад, стены и балкон' },
  { code: 'pests', name: 'Грызуны и насекомые' },
];

const LANDING_CATEGORIES = [
  { title: 'Отопление и тепловые узлы', desc: 'Контроль параметров теплоносителя на вводе, завоздушивания стояков и перетопов в домах Калининграда.' },
  { title: 'Кровля, чердаки и водостоки', desc: 'Раннее выявление протечек крыши, неисправности ливневых воронок, сырости и наледи.' },
  { title: 'Канализация и подвалы', desc: 'Мониторинг подтоплений подвальных помещений, засоров лежаков и санитарной обработки.' },
  { title: 'Горячее и холодное водоснабжение', desc: 'Отслеживание давления ХВС, температуры ГВС, работы циркуляционных насосов и свищей на трубах.' },
  { title: 'Лифтовое хозяйство', desc: 'Учёт простоев кабин, сбоев приводов дверей и своевременности технического освидетельствования.' },
  { title: 'Электрика и фасады', desc: 'Предотвращение аварий электрощитков, контроль трещин несущих стен, межпанельных швов и балконов.' },
];

export function AuthPage({
  onAuth,
  blockedLink,
  theme,
  toggleTheme,
}: {
  onAuth: (user: PortalUser, welcomeMail?: PortalEmail | null) => void;
  blockedLink?: string | null;
  theme: string;
  toggleTheme: () => void;
}) {
  const [view, setView] = useState<'landing' | 'auth'>(blockedLink ? 'auth' : 'landing');
  const [tab, setTab] = useState<'login' | 'register' | 'reset'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [houseSearch, setHouseSearch] = useState('');
  const [houses, setHouses] = useState<HouseDirectoryItem[]>([]);
  const [selectedHouseId, setSelectedHouseId] = useState<number | null>(null);
  const [entrance, setEntrance] = useState('1');
  const [apartment, setApartment] = useState('12');
  const [includeComplaint, setIncludeComplaint] = useState(true);
  const [complaintTopic, setComplaintTopic] = useState('');
  const [complaintText, setComplaintText] = useState('');

  // Капча
  const [captcha, setCaptcha] = useState<CaptchaChallenge | null>(null);
  const [captchaAnswer, setCaptchaAnswer] = useState('');

  // Восстановление пароля
  const [resetStep, setResetStep] = useState<'email' | 'code'>('email');
  const [resetCode, setResetCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [resetMail, setResetMail] = useState<PortalEmail | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadCaptcha = () => {
    setCaptchaAnswer('');
    api
      .getCaptcha()
      .then((c) => setCaptcha(c))
      .catch(() => {});
  };

  useEffect(() => {
    if (blockedLink) setView('auth');
  }, [blockedLink]);

  useEffect(() => {
    if (view === 'auth' && (tab === 'login' || tab === 'register')) {
      loadCaptcha();
    }
  }, [view, tab]);

  useEffect(() => {
    if (view !== 'auth' || tab !== 'register') return;
    let active = true;
    api
      .housesDirectory(houseSearch, 40)
      .then((list) => {
        if (active) {
          setHouses(list);
          if (selectedHouseId === null && list.length > 0 && !houseSearch) {
            setSelectedHouseId(list[0].house_id);
          }
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [view, tab, houseSearch]);

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    setLoading(true);
    try {
      const res = await api.authLogin({
        email,
        password,
        captcha_id: captcha?.captcha_id ?? '',
        captcha_answer: captchaAnswer,
      });
      setAuthSession(res.token, res.user.view_key);
      onAuth(res.user, null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка входа');
      loadCaptcha();
    } finally {
      setLoading(false);
    }
  };

  const handleRegister = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    setLoading(true);
    try {
      const res = await api.authRegister({
        email,
        password,
        full_name: fullName,
        phone,
        house_id: selectedHouseId,
        address: houseSearch,
        entrance: entrance ? Number(entrance) : null,
        apartment: apartment ? Number(apartment) : null,
        initial_complaint_text: includeComplaint ? complaintText : '',
        initial_complaint_topic: includeComplaint ? complaintTopic : '',
        captcha_id: captcha?.captcha_id ?? '',
        captcha_answer: captchaAnswer,
      });
      setAuthSession(res.token, res.user.view_key);
      onAuth(res.user, res.initial_complaint?.email_notification ?? res.email_notification);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка регистрации');
      loadCaptcha();
    } finally {
      setLoading(false);
    }
  };

  const handleForgotSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    setLoading(true);
    try {
      const res = await api.authForgotPassword(email);
      setResetMail(res.email_notification ?? null);
      setResetStep('code');
      setSuccessMsg(`Если почта ${email} зарегистрирована, код восстановления отправлен на неё.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось отправить код восстановления');
    } finally {
      setLoading(false);
    }
  };

  const handleResetConfirm = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    setLoading(true);
    try {
      await api.authResetPassword({
        email,
        code: resetCode,
        new_password: newPassword,
      });
      setResetMail(null);
      setResetStep('email');
      setResetCode('');
      setPassword(newPassword);
      setNewPassword('');
      setTab('login');
      setSuccessMsg('Пароль успешно изменён! Введите код с картинки (капчу) и войдите в систему.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка сброса пароля');
    } finally {
      setLoading(false);
    }
  };

  const openAuth = (targetTab: 'login' | 'register' | 'reset') => {
    setView('auth');
    setTab(targetTab);
    setError(null);
    setSuccessMsg(null);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const renderCaptchaBox = () => (
    <div className="captcha-box">
      <div className="captcha-left">
        <span className="captcha-label">Защитный код (Капча) *</span>
        <div className="captcha-row">
          {captcha ? (
            <div
              className="captcha-svg"
              dangerouslySetInnerHTML={{ __html: captcha.svg }}
              title="Защитный код"
            />
          ) : (
            <div className="captcha-svg muted">Загрузка…</div>
          )}
          <button
            type="button"
            className="btn btn-small"
            onClick={loadCaptcha}
            title="Обновить защитный код"
          >
            ↻ Обновить
          </button>
        </div>
      </div>
      <div className="field" style={{ flex: 1 }}>
        <label>Введите 6 цифр с картинки *</label>
        <input
          type="text"
          required
          maxLength={8}
          placeholder="Код с картинки"
          value={captchaAnswer}
          onChange={(e) => setCaptchaAnswer(e.target.value.toUpperCase())}
          autoComplete="off"
        />
      </div>
    </div>
  );

  if (view === 'landing') {
    return (
      <div className="landing-wrap">
        <header className="topbar landing-topbar">
          <div className="brand">
            <svg viewBox="0 0 28 28" width="26" height="26" aria-hidden="true">
              <path d="M3.5 13.5 14 4l10.5 9.5V24h-21z" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round" />
              <rect x="11.5" y="15" width="5" height="9" className="brand-door" />
            </svg>
            <span>Домовой · Умное ЖКХ Калининград</span>
          </div>
          <nav className="nav landing-nav" aria-label="Навигация по сайту">
            <a href="#how-it-works">Как работает</a>
            <a href="#categories">Категории контроля</a>
          </nav>
          <div className="topbar-right">
            <span className="city">
              <b>г. Калининград</b> · почта: <span className="num">anisim@anisim-site.ru</span>
            </span>
            <button type="button" className="btn btn-small" onClick={() => openAuth('register')}>
              Регистрация и жалоба
            </button>
            <button type="button" className="btn btn-primary btn-small" onClick={() => openAuth('login')}>
              Авторизация / Войти
            </button>
            <button
              className="icon-btn"
              onClick={toggleTheme}
              title={theme === 'dark' ? 'Светлая тема' : 'Тёмная тема'}
              aria-label="Переключить тему"
            >
              {theme === 'dark' ? '☀' : '☾'}
            </button>
          </div>
        </header>

        <section className="landing-hero">
          <div className="landing-hero-inner">
            <div className="landing-hero-copy">
              <div className="landing-badge">Единая цифровая платформа ЖКХ · г. Калининград</div>
              <h1 className="landing-title">
                Раннее обнаружение проблемных домов и портал обращений жителей Калининграда
              </h1>
              <p className="landing-lead">
                Система «Домовой» объединяет обращения граждан из пяти городских каналов, автоматически распознаёт тему и адрес,
                связывает жалобы в инциденты, ежедневно рассчитывает индекс риска каждого дома и передаёт заявки работникам ЖКХ
                с уведомлением жителей с официальной почты <b>anisim@anisim-site.ru</b>.
              </p>
              <div className="landing-cta-row">
                <button type="button" className="btn btn-primary landing-btn-lg" onClick={() => openAuth('login')}>
                  Авторизация в системе
                </button>
                <button type="button" className="btn landing-btn-lg" onClick={() => openAuth('register')}>
                  Подать жалобу (Регистрация жителя)
                </button>
              </div>
              <div className="landing-stats-grid">
                <div className="landing-stat">
                  <div className="landing-stat-num num">1 500</div>
                  <div className="landing-stat-label">Домов Калининграда в ежедневном мониторинге</div>
                </div>
                <div className="landing-stat">
                  <div className="landing-stat-num num">15</div>
                  <div className="landing-stat-label">Тематических категорий и чек-листов проверки</div>
                </div>
                <div className="landing-stat">
                  <div className="landing-stat-num num">9</div>
                  <div className="landing-stat-label">Признаков расчёта системного риска дома</div>
                </div>
                <div className="landing-stat">
                  <div className="landing-stat-num num">24/7</div>
                  <div className="landing-stat-label">Почтовые уведомления от anisim@anisim-site.ru</div>
                </div>
              </div>
            </div>

            <div className="landing-hero-preview card">
              <div className="preview-header">
                <span className="chip chip-status small" style={{ '--c': 'var(--ok)' } as React.CSSProperties}>
                  <i /> Оперативный контур · г. Калининград
                </span>
                <span className="num muted">Сквозной цикл обращения</span>
              </div>
              <div className="preview-steps">
                <div className="preview-step">
                  <div className="preview-step-num num">01</div>
                  <div>
                    <div className="strong">Житель подаёт жалобу на портале</div>
                    <div className="hint">
                      Выбор дома из реестра Калининграда и описание проблемы. На почту сразу приходит подтверждение от{' '}
                      <b>anisim@anisim-site.ru</b>.
                    </div>
                  </div>
                </div>
                <div className="preview-step">
                  <div className="preview-step-num num">02</div>
                  <div>
                    <div className="strong">NLP-разбор и пересчёт риска в «Домовом»</div>
                    <div className="hint">
                      Автоматическое определение темы, фактов опасности, склейка в инцидент и обновление рейтинга риска дома.
                    </div>
                  </div>
                </div>
                <div className="preview-step">
                  <div className="preview-step-num num">03</div>
                  <div>
                    <div className="strong">Работник ЖКХ принимает заявку в работу</div>
                    <div className="hint">
                      Исполнитель видит обращение в своём журнале в реальном времени, нажимает «Принять и взять в работу» и выезжает по чек-листу.
                    </div>
                  </div>
                </div>
                <div className="preview-step">
                  <div className="preview-step-num num">04</div>
                  <div>
                    <div className="strong">Статус «Обращение выполнено» и отчёт</div>
                    <div className="hint">
                      После устранения проблемы обращение закрывается в системе, а житель получает письмо с отчётом о работах.
                    </div>
                  </div>
                </div>
              </div>
              <div className="preview-footer">
                <button type="button" className="btn btn-primary" style={{ width: '100%' }} onClick={() => openAuth('login')}>
                  Перейти к авторизации →
                </button>
              </div>
            </div>
          </div>
        </section>

        <section id="how-it-works" className="landing-section">
          <div className="landing-section-inner">
            <h2 className="landing-h2">Архитектура «Умное ЖКХ — Домовой» в Калининграде</h2>
            <p className="landing-sub">
              Без закрытых «чёрных ящиков»: прозрачная математическая модель, объяснимые факторы риска и чёткое разделение прав
              доступа с защитой от пересылки внутренних ссылок.
            </p>
            <div className="landing-features-grid">
              <div className="card landing-feature-card">
                <div className="landing-feature-tag num">АНАЛИТИКА И РИСК</div>
                <h3>Ранжирование домов по 9 признакам</h3>
                <p>
                  Система учитывает превышение нормы по возрасту дома, охват квартир и подъездов, повторяемость, возвраты после
                  закрытия, длительность, ускорение потока жалоб и предвестники аварий.
                </p>
              </div>
              <div className="card landing-feature-card">
                <div className="landing-feature-tag num">ИСПОЛНЕНИЕ ЗАЯВОК</div>
                <h3>Кабинет работника ЖКХ</h3>
                <p>
                  Единая очередь жалоб жителей Калининграда в реальном времени: мастер принимает заявку в работу одним нажатием, сверяется с
                  техническим чек-листом и переводит обращение в статус «Обращение выполнено».
                </p>
              </div>
              <div className="card landing-feature-card">
                <div className="landing-feature-tag num">БЕЗОПАСНОСТЬ</div>
                <h3>Разделение ролей и защита ссылок</h3>
                <p>
                  Строгая изоляция контуров доступа, проверка капчей и защита сессий. Прямые и пересланные ссылки
                  блокируются без подтверждённой сессии и соответствующей роли.
                </p>
              </div>
            </div>
          </div>
        </section>

        <section id="categories" className="landing-section landing-section-alt">
          <div className="landing-section-inner">
            <h2 className="landing-h2">Направления жилищного контроля г. Калининград</h2>
            <div className="landing-cat-grid">
              {LANDING_CATEGORIES.map((c) => (
                <div key={c.title} className="card landing-cat-card">
                  <h3>{c.title}</h3>
                  <p>{c.desc}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <footer className="landing-footer">
          <div className="landing-section-inner landing-footer-inner">
            <div>
              <b>«Домовой» — Умное ЖКХ г. Калининград</b> · Раннее обнаружение проблемных домов и портал обращений граждан
            </div>
            <div className="num muted">Официальная доменная почта уведомлений: anisim@anisim-site.ru</div>
          </div>
        </footer>
      </div>
    );
  }

  return (
    <div className="auth-wrap">
      <header className="topbar">
        <div className="brand" style={{ cursor: 'pointer' }} onClick={() => setView('landing')}>
          <svg viewBox="0 0 28 28" width="26" height="26" aria-hidden="true">
            <path d="M3.5 13.5 14 4l10.5 9.5V24h-21z" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round" />
            <rect x="11.5" y="15" width="5" height="9" className="brand-door" />
          </svg>
          <span>Домовой · Умное ЖКХ Калининград</span>
        </div>
        <div className="topbar-right">
          <button type="button" className="btn btn-small" onClick={() => setView('landing')}>
            ← На главную страницу сайта
          </button>
          <span className="city">
            г. Калининград · <b>anisim@anisim-site.ru</b>
          </span>
          <button
            className="icon-btn"
            onClick={toggleTheme}
            title={theme === 'dark' ? 'Светлая тема' : 'Тёмная тема'}
            aria-label="Переключить тему"
          >
            {theme === 'dark' ? '☀' : '☾'}
          </button>
        </div>
      </header>

      <div className="auth-container">
        {blockedLink && (
          <div className="security-alert" role="alert">
            <div className="security-alert-title">Защита от пересылки ссылок и несанкционированного доступа</div>
            <div>
              Прямой переход по ссылке <code className="num">{blockedLink}</code> заблокирован. Для просмотра раздела необходимо
              войти под учётной записью с соответствующим уровнем доступа (сессии привязаны к браузеру и роли).
            </div>
          </div>
        )}

        <div className="auth-card card">
          <div className="auth-tabs">
            <button
              type="button"
              className={tab === 'login' ? 'auth-tab on' : 'auth-tab'}
              onClick={() => {
                setTab('login');
                setError(null);
                setSuccessMsg(null);
              }}
            >
              Вход в систему
            </button>
            <button
              type="button"
              className={tab === 'register' ? 'auth-tab on' : 'auth-tab'}
              onClick={() => {
                setTab('register');
                setError(null);
                setSuccessMsg(null);
              }}
            >
              Регистрация и жалоба
            </button>
            <button
              type="button"
              className={tab === 'reset' ? 'auth-tab on' : 'auth-tab'}
              onClick={() => {
                setTab('reset');
                setError(null);
                setSuccessMsg(null);
              }}
            >
              Восстановление пароля
            </button>
          </div>

          <div className="card-body">
            {error && (
              <div className="auth-error" role="alert">
                {error}
              </div>
            )}
            {successMsg && (
              <div className="mail-banner card" style={{ padding: '0.75rem 1rem', marginBottom: '0.85rem' }}>
                <b style={{ color: 'var(--ok)' }}>{successMsg}</b>
              </div>
            )}

            {tab === 'login' && (
              <form onSubmit={handleLogin} className="auth-form">
                <div className="field">
                  <label>Электронная почта (Логин)</label>
                  <input
                    type="email"
                    required
                    placeholder="Введите ваш E-mail"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="field">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <label>Пароль</label>
                    <button
                      type="button"
                      className="link-btn"
                      onClick={() => {
                        setTab('reset');
                        setError(null);
                        setSuccessMsg(null);
                      }}
                    >
                      Забыли пароль?
                    </button>
                  </div>
                  <input
                    type="password"
                    required
                    placeholder="Введите пароль"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </div>

                {renderCaptchaBox()}

                <button type="submit" className="btn btn-primary auth-submit" disabled={loading}>
                  {loading ? 'Проверка доступа…' : 'Войти в систему'}
                </button>
              </form>
            )}

            {tab === 'register' && (
              <form onSubmit={handleRegister} className="auth-form">
                <div className="hint" style={{ marginBottom: '0.5rem' }}>
                  После регистрации на вашу почту с адреса <b>anisim@anisim-site.ru</b> придёт письмо с подтверждением и данными
                  поданной жалобы.
                </div>

                <div className="form-row-2">
                  <div className="field">
                    <label>Ваше ФИО *</label>
                    <input
                      type="text"
                      required
                      placeholder="Иванов Иван Иванович"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label>Телефон</label>
                    <input
                      type="text"
                      placeholder="+7 (900) 000-00-00"
                      value={phone}
                      onChange={(e) => setPhone(e.target.value)}
                    />
                  </div>
                </div>

                <div className="form-row-2">
                  <div className="field">
                    <label>Электронная почта (для писем от anisim@anisim-site.ru) *</label>
                    <input
                      type="email"
                      required
                      placeholder="yourname@mail.ru"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label>Пароль (минимум 8 символов) *</label>
                    <input
                      type="password"
                      required
                      minLength={8}
                      placeholder="Придумайте пароль"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                    />
                  </div>
                </div>

                <div className="field">
                  <label>Поиск вашего дома в г. Калининград (улица, номер) и выбор из справочника</label>
                  <div className="form-row-2">
                    <input
                      type="text"
                      placeholder="Фильтр по улице или адресу (например: Ленина, Мира)..."
                      value={houseSearch}
                      onChange={(e) => setHouseSearch(e.target.value)}
                    />
                    <select
                      value={selectedHouseId ?? ''}
                      onChange={(e) => setSelectedHouseId(e.target.value ? Number(e.target.value) : null)}
                    >
                      {houses.map((h) => (
                        <option key={h.house_id} value={h.house_id}>
                          {h.address} ({h.district}, {h.uk_name})
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="form-row-2">
                  <div className="field">
                    <label>Подъезд</label>
                    <input type="number" min={1} max={30} value={entrance} onChange={(e) => setEntrance(e.target.value)} />
                  </div>
                  <div className="field">
                    <label>Квартира</label>
                    <input type="number" min={1} max={1000} value={apartment} onChange={(e) => setApartment(e.target.value)} />
                  </div>
                </div>

                <div className="complaint-reg-box">
                  <label className="checkbox-line">
                    <input
                      type="checkbox"
                      checked={includeComplaint}
                      onChange={(e) => setIncludeComplaint(e.target.checked)}
                    />
                    <span>Сразу подать жалобу в систему «Домовой» (придёт в письме при регистрации)</span>
                  </label>

                  {includeComplaint && (
                    <div className="complaint-reg-fields">
                      <div className="field">
                        <label>Категория проблемы</label>
                        <select value={complaintTopic} onChange={(e) => setComplaintTopic(e.target.value)}>
                          {TOPICS_LIST.map((t) => (
                            <option key={t.code} value={t.code}>
                              {t.name}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="field">
                        <label>Текст жалобы / обращения *</label>
                        <textarea
                          rows={3}
                          required={includeComplaint}
                          placeholder="Опишите проблему: например, «Уже третий день в 1 подъезде холодные батареи, стояк завоздушен, УК не реагирует»"
                          value={complaintText}
                          onChange={(e) => setComplaintText(e.target.value)}
                        />
                      </div>
                    </div>
                  )}
                </div>

                {renderCaptchaBox()}

                <button type="submit" className="btn btn-primary auth-submit" disabled={loading}>
                  {loading
                    ? 'Регистрация и отправка письма…'
                    : includeComplaint && complaintText.trim()
                      ? 'Зарегистрироваться и отправить жалобу в систему'
                      : 'Зарегистрироваться на портале'}
                </button>
              </form>
            )}

            {tab === 'reset' && (
              <div className="auth-form">
                {resetStep === 'email' ? (
                  <form onSubmit={handleForgotSubmit} className="auth-form">
                    <div className="hint">
                      Укажите адрес электронной почты вашей учётной записи. С доменной почты <b>anisim@anisim-site.ru</b> вам будет
                      отправлен 6-значный код восстановления пароля.
                    </div>
                    <div className="field">
                      <label>Электронная почта (E-mail) *</label>
                      <input
                        type="email"
                        required
                        placeholder="Введите ваш E-mail"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                      />
                    </div>
                    <button type="submit" className="btn btn-primary auth-submit" disabled={loading}>
                      {loading ? 'Отправка кода…' : 'Получить код восстановления на почту'}
                    </button>
                  </form>
                ) : (
                  <form onSubmit={handleResetConfirm} className="auth-form">
                    {resetMail && (
                      <div className="mail-banner card" style={{ marginBottom: '0.6rem' }}>
                        <div className="mail-banner-head">
                          <b>Письмо от {resetMail.from_email}</b>
                          <button type="button" className="btn btn-small" onClick={() => setResetMail(null)}>
                            Скрыть
                          </button>
                        </div>
                        <pre className="mail-preview-text">{resetMail.body_text}</pre>
                      </div>
                    )}
                    <div className="field">
                      <label>Электронная почта</label>
                      <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
                    </div>
                    <div className="form-row-2">
                      <div className="field">
                        <label>6-значный код из письма *</label>
                        <input
                          type="text"
                          required
                          placeholder="Например: 482910"
                          value={resetCode}
                          onChange={(e) => setResetCode(e.target.value)}
                        />
                      </div>
                      <div className="field">
                        <label>Новый пароль (от 8 символов) *</label>
                        <input
                          type="password"
                          required
                          minLength={8}
                          placeholder="Введите новый пароль"
                          value={newPassword}
                          onChange={(e) => setNewPassword(e.target.value)}
                        />
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: '0.7rem' }}>
                      <button type="submit" className="btn btn-primary auth-submit" style={{ flex: 1 }} disabled={loading}>
                        {loading ? 'Сохранение…' : 'Сохранить новый пароль'}
                      </button>
                      <button
                        type="button"
                        className="btn auth-submit"
                        onClick={() => {
                          setResetStep('email');
                          setResetMail(null);
                        }}
                      >
                        Отправить код повторно
                      </button>
                    </div>
                  </form>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
