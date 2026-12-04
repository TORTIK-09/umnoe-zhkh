import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api, setAuthSession } from '../api';
import type { CaptchaChallenge, HouseDirectoryItem, PortalEmail, PortalUser } from '../api';
import { LegalModal, PasswordInput } from '../LegalDocs';
import type { LegalDocKey } from '../LegalDocs';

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
  {
    tag: 'ТЕПЛОСЕТИ И ИТП',
    title: 'Отопление и тепловые узлы',
    desc: 'Контроль параметров теплоносителя на вводе, завоздушивания стояков и перетопов в домах Калининграда.',
    color: '#ff7b3a',
    icon: 'M12 3v18M8 7c0-2 1.8-3.5 4-3.5s4 1.5 4 3.5-4 3.5-4 6.5 4 4 4 6.5',
  },
  {
    tag: 'КОНСТРУКТИВ И ОСАДКИ',
    title: 'Кровля, чердаки и водостоки',
    desc: 'Раннее выявление протечек крыши, неисправности ливневых воронок, сырости чердачных перекрытий и наледи.',
    color: 'currentColor',
    icon: 'M3 13 12 4l9 9M5 11v9h14v-9',
  },
  {
    tag: 'ИНЖЕНЕРНЫЕ СЕТИ',
    title: 'Канализация и подвалы',
    desc: 'Мониторинг подтоплений подвальных помещений, засоров лежаков и своевременности санитарной обработки.',
    color: '#34d399',
    icon: 'M4 6h16M4 12h16M4 18h10M18 15v6m-3-3h6',
  },
  {
    tag: 'ВОДОСНАБЖЕНИЕ',
    title: 'Горячая и холодная вода',
    desc: 'Отслеживание давления ХВС, температуры ГВС, работы циркуляционных насосов и свищей на стояках.',
    color: '#60a5fa',
    icon: 'M12 3c-4.5 5.5-7 9-7 12.5a7 7 0 0 0 14 0C19 12 16.5 8.5 12 3z',
  },
  {
    tag: 'ВЕРТИКАЛЬНЫЙ ТРАНСПОРТ',
    title: 'Лифтовое хозяйство',
    desc: 'Учёт простоев кабин, сбоев приводов дверей и контроль сроков технического освидетельствования.',
    color: '#a78bfa',
    icon: 'M6 4h12v16H6zM10 8l2-2 2 2M10 16l2 2 2-2',
  },
  {
    tag: 'БЕЗОПАСНОСТЬ ФОНДА',
    title: 'Электрика, газ и фасады',
    desc: 'Предотвращение аварий электрощитков, контроль вентиляции, трещин несущих стен, швов и балконов.',
    color: '#fbbf24',
    icon: 'M13 2 4 14h7l-1 8 9-12h-7l1-8z',
  },
];

/**
 * Многослойный оптический фон для преломления сквозь жидкое стекло Apple Liquid Glass:
 * световые каустики, архитектурная сетка и плавающие сферы с высоким контрастом граней.
 */
export function LiquidBackdrop() {
  return (
    <div className="liquid-backdrop" aria-hidden="true">
      <div className="liquid-orb orb-1" />
      <div className="liquid-orb orb-2" />
      <div className="liquid-orb orb-3" />
      <div className="liquid-orb orb-4" />
      <svg className="liquid-caustics" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMid slice">
        <defs>
          <linearGradient id="lg-rib-1" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="currentColor" stopOpacity="0.48" />
            <stop offset="50%" stopColor="#818cf8" stopOpacity="0.22" />
            <stop offset="100%" stopColor="#2dd4bf" stopOpacity="0.0" />
          </linearGradient>
          <linearGradient id="lg-rib-2" x1="100%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#fb923c" stopOpacity="0.38" />
            <stop offset="55%" stopColor="currentColor" stopOpacity="0.24" />
            <stop offset="100%" stopColor="#6366f1" stopOpacity="0.0" />
          </linearGradient>
          <pattern id="lg-grid" width="64" height="64" patternUnits="userSpaceOnUse">
            <path d="M 64 0 L 0 0 0 64" fill="none" stroke="currentColor" strokeWidth="0.7" strokeOpacity="0.09" />
            <circle cx="64" cy="64" r="1.1" fill="currentColor" fillOpacity="0.16" />
          </pattern>
        </defs>
        <rect width="1440" height="900" fill="url(#lg-grid)" />
        <path
          d="M-120,240 C260,80 520,420 920,210 C1180,70 1340,260 1560,150"
          fill="none"
          stroke="url(#lg-rib-1)"
          strokeWidth="3.5"
        />
        <path
          d="M-80,620 C320,440 680,780 1060,520 C1260,380 1390,510 1540,460"
          fill="none"
          stroke="url(#lg-rib-2)"
          strokeWidth="3"
        />
        <circle cx="1140" cy="240" r="180" fill="none" stroke="url(#lg-rib-1)" strokeWidth="1.4" strokeDasharray="6 8" />
        <circle cx="1140" cy="240" r="255" fill="none" stroke="url(#lg-rib-2)" strokeWidth="1" opacity="0.6" />
        <circle cx="260" cy="640" r="210" fill="none" stroke="url(#lg-rib-1)" strokeWidth="1.2" opacity="0.5" />
      </svg>
    </div>
  );
}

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
  // приём жалоб и самостоятельная регистрация жителей включаются на сервере; по умолчанию выключены
  const [intake, setIntake] = useState(false);
  useEffect(() => {
    let alive = true;
    api.authOptions().then((o) => alive && setIntake(o.citizen_intake));
    return () => {
      alive = false;
    };
  }, []);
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
  // при входе капча появляется только после трёх неверных паролей; при регистрации — всегда
  const [loginCaptcha, setLoginCaptcha] = useState(false);

  // Восстановление пароля
  const [resetStep, setResetStep] = useState<'email' | 'code'>('email');
  const [resetCode, setResetCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [resetMail, setResetMail] = useState<PortalEmail | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Правовые документы и согласия
  const [legalDoc, setLegalDoc] = useState<LegalDocKey | null>(null);
  const [loginAgree, setLoginAgree] = useState(false);
  const [regPrivacyAgree, setRegPrivacyAgree] = useState(false);
  const [regPdAgree, setRegPdAgree] = useState(false);

  const openDoc = (doc: LegalDocKey) => (e: React.MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setLegalDoc(doc);
  };

  const legalModal = legalDoc ? (
    <LegalModal
      activeDoc={legalDoc}
      onSelectDoc={setLegalDoc}
      onClose={() => setLegalDoc(null)}
      onAcceptAll={
        view === 'auth' && (tab === 'login' || tab === 'register')
          ? () => {
              setLoginAgree(true);
              setRegPrivacyAgree(true);
              setRegPdAgree(true);
            }
          : undefined
      }
    />
  ) : null;

  const loadCaptcha = () => {
    setCaptchaAnswer('');
    api
      .getCaptcha()
      .then((c) => setCaptcha(c))
      .catch(() => {});
  };

  const checkLoginCaptcha = (mail: string) => {
    api
      .loginState(mail)
      .then((st) => {
        setLoginCaptcha(st.captcha);
        if (st.captcha) loadCaptcha();
      })
      .catch(() => {});
  };

  useEffect(() => {
    if (blockedLink) setView('auth');
  }, [blockedLink]);

  useEffect(() => {
    if (view === 'auth' && tab === 'register') loadCaptcha();
    if (view === 'auth' && tab === 'login') checkLoginCaptcha('');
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
    if (!loginAgree) {
      setError('Для входа необходимо принять Политику конфиденциальности и условия обработки персональных данных.');
      return;
    }
    setLoading(true);
    try {
      const res = await api.authLogin({
        email,
        password,
        captcha_id: loginCaptcha ? (captcha?.captcha_id ?? '') : '',
        captcha_answer: loginCaptcha ? captchaAnswer : '',
      });
      setAuthSession(res.token, res.user.view_key);
      onAuth(res.user, null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка входа');
      checkLoginCaptcha(email);
    } finally {
      setLoading(false);
    }
  };

  const handleRegister = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    if (!regPrivacyAgree || !regPdAgree) {
      setError(
        'Для регистрации необходимо принять Политику конфиденциальности и дать согласие на обработку персональных данных (152-ФЗ).',
      );
      return;
    }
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
        <LiquidBackdrop />

        <header className="topbar landing-topbar">
          <div className="brand">
            <div className="brand-Orb">
              <svg viewBox="0 0 28 28" width="22" height="22" aria-hidden="true">
                <path d="M3.5 13.5 14 4l10.5 9.5V24h-21z" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round" />
                <rect x="11.5" y="15" width="5" height="9" className="brand-door" />
              </svg>
            </div>
            <span>Домовой · Умное ЖКХ Калининград</span>
          </div>
          <nav className="nav landing-nav" aria-label="Навигация по сайту">
            <a href="#how-it-works">Архитектура</a>
            <a href="#categories">Направления контроля</a>
          </nav>
          <div className="topbar-right">
            <span className="city">
              <b>г. Калининград</b> · <span className="num">anisim@anisim-site.ru</span>
            </span>
            {intake && (
              <button type="button" className="btn btn-small" onClick={() => openAuth('register')}>
                Регистрация и жалоба
              </button>
            )}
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
              <div className="landing-badge">
                <span className="live-dot" /> Цифровая платформа мониторинга ЖКХ · г. Калининград
              </div>
              <h1 className="landing-title">
                Интеллектуальный контроль жилого фонда и городской портал обращений{' '}
                <span className="text-gradient">Калининграда</span>
              </h1>
              <p className="landing-lead">
                Система «Домовой» объединяет обращения жителей из пяти городских каналов, распознаёт адрес и категорию аварии,
                связывает жалобы в инциденты, ежедневно вычисляет индекс риска каждого из 1 500 домов и маршрутизирует заявки
                работникам ЖКХ с официальными уведомлениями от <b>anisim@anisim-site.ru</b>.
              </p>
              <div className="landing-cta-row">
                <button type="button" className="btn btn-primary landing-btn-lg" onClick={() => openAuth('login')}>
                  Войти в систему →
                </button>
                {intake && (
                  <button type="button" className="btn landing-btn-lg" onClick={() => openAuth('register')}>
                    Подать обращение (Регистрация)
                  </button>
                )}
              </div>
              <div className="landing-stats-grid">
                <div className="landing-stat glass-pill-card">
                  <div className="landing-stat-num num">1 500</div>
                  <div className="landing-stat-label">Многоквартирных домов Калининграда</div>
                </div>
                <div className="landing-stat glass-pill-card">
                  <div className="landing-stat-num num">15</div>
                  <div className="landing-stat-label">Тематических категорий и регламентов</div>
                </div>
                <div className="landing-stat glass-pill-card">
                  <div className="landing-stat-num num">9</div>
                  <div className="landing-stat-label">Математических признаков риска дома</div>
                </div>
                <div className="landing-stat glass-pill-card">
                  <div className="landing-stat-num num">5</div>
                  <div className="landing-stat-label">Каналов, из которых собираются обращения</div>
                </div>
              </div>
            </div>

            <div className="landing-hero-preview card">
              <div className="preview-window-bar">
                <span className="preview-window-title">Как работает система</span>
              </div>

              <div className="preview-telemetry-card">
                <div className="preview-telemetry-top">
                  <div>
                    <div className="preview-telemetry-caption">ИНДЕКС РИСКА И ДИНАМИКА ОБРАЩЕНИЙ</div>
                    <div className="preview-telemetry-addr">г. Калининград · Оперативный свод</div>
                  </div>
                  <div className="preview-gauge num">
                    <span className="preview-gauge-val">86%</span>
                    <span className="preview-gauge-sub">точность ТОП-20</span>
                  </div>
                </div>
                <svg className="preview-spark-svg" viewBox="0 0 360 74" preserveAspectRatio="none">
                  <defs>
                    <linearGradient id="prev-area" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="currentColor" stopOpacity="0.45" />
                      <stop offset="100%" stopColor="currentColor" stopOpacity="0.0" />
                    </linearGradient>
                  </defs>
                  <path
                    d="M0,58 C40,54 65,42 95,46 C130,50 155,26 190,30 C225,34 255,14 295,18 C325,21 345,8 360,10 L360,74 L0,74 Z"
                    fill="url(#prev-area)"
                  />
                  <path
                    d="M0,58 C40,54 65,42 95,46 C130,50 155,26 190,30 C225,34 255,14 295,18 C325,21 345,8 360,10"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.4"
                    strokeLinecap="round"
                  />
                </svg>
              </div>

              <div className="preview-steps">
                <div className="preview-step">
                  <div className="preview-step-num num">01</div>
                  <div>
                    <div className="strong">Приём жалобы жителя на портале</div>
                    <div className="hint">
                      Выбор дома в Калининграде и отправка обращения с мгновенным уведомлением от <b>anisim@anisim-site.ru</b>.
                    </div>
                  </div>
                </div>
                <div className="preview-step">
                  <div className="preview-step-num num">02</div>
                  <div>
                    <div className="strong">NLP-классификация и расчёт риска</div>
                    <div className="hint">
                      Распознавание темы, фактов опасности, склейка в инцидент и пересчёт индекса риска дома.
                    </div>
                  </div>
                </div>
                <div className="preview-step">
                  <div className="preview-step-num num">03</div>
                  <div>
                    <div className="strong">Кабинет работника ЖКХ в реальном времени</div>
                    <div className="hint">
                      Заявка мгновенно прилетает мастеру: принятие в работу, выезд по регламенту и устранение аварии.
                    </div>
                  </div>
                </div>
                <div className="preview-step">
                  <div className="preview-step-num num">04</div>
                  <div>
                    <div className="strong">Закрытие инцидента и отчёт на почту</div>
                    <div className="hint">
                      Отметка «Обращение выполнено», снижение риска дома и письмо жителю с отчётом о выполненных работах.
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section id="how-it-works" className="landing-section">
          <div className="landing-section-inner">
            <div className="section-eyebrow num">АРХИТЕКТУРА ПЛАТФОРМЫ</div>
            <h2 className="landing-h2">Прозрачная математика и оперативный контроль</h2>
            <p className="landing-sub">
              Единая экосистема для жителей, мастеров аварийных служб и городских аналитиков Калининграда.
            </p>
            <div className="landing-features-grid">
              <div className="card landing-feature-card">
                <div className="feature-icon-box" style={{ '--ic': 'currentColor' } as React.CSSProperties}>
                  <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M3 3v18h18M7 14l4-4 4 3 5-6" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </div>
                <div className="landing-feature-tag num">АНАЛИТИЧЕСКОЕ ЯДРО</div>
                <h3>Ранжирование домов по 9 признакам</h3>
                <p>
                  Учёт превышения возрастной нормы дома, охвата квартир и подъездов, повторяемости, доли возвратов после закрытия,
                  длительности, ускорения потока жалоб и предвестников аварий.
                </p>
              </div>
              <div className="card landing-feature-card">
                <div className="feature-icon-box" style={{ '--ic': '#34d399' } as React.CSSProperties}>
                  <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M9 11l3 3L22 4M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </div>
                <div className="landing-feature-tag num">ДИСПЕТЧЕРИЗАЦИЯ В РЕАЛЬНОМ ВРЕМЕНИ</div>
                <h3>Кабинет работника ЖКХ</h3>
                <p>
                  Поток обращений жителей Калининграда обновляется в реальном времени: мастер принимает заявку в работу одним
                  кликом, выполняет работы по чек-листу и переводит в статус «Обращение выполнено».
                </p>
              </div>
              <div className="card landing-feature-card">
                <div className="feature-icon-box" style={{ '--ic': '#a78bfa' } as React.CSSProperties}>
                  <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2">
                    <rect x="3" y="11" width="18" height="10" rx="2" />
                    <path d="M7 11V7a5 5 0 0 1 10 0v4" strokeLinecap="round" />
                  </svg>
                </div>
                <div className="landing-feature-tag num">ЗАЩИТА КОНТУРОВ</div>
                <h3>Разделение ролей и защита ссылок</h3>
                <p>
                  Независимые контуры доступа, защитная капча, восстановление пароля по коду с доменной почты и блокировка
                  пересланных внутренних ссылок.
                </p>
              </div>
            </div>
          </div>
        </section>

        <section id="categories" className="landing-section">
          <div className="landing-section-inner">
            <div className="section-eyebrow num">15 КАТЕГОРИЙ МОНИТОРИНГА</div>
            <h2 className="landing-h2">Направления жилищного контроля г. Калининград</h2>
            <div className="landing-cat-grid">
              {LANDING_CATEGORIES.map((c) => (
                <div key={c.title} className="card landing-cat-card">
                  <div className="cat-card-top">
                    <div className="feature-icon-box" style={{ '--ic': c.color } as React.CSSProperties}>
                      <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d={c.icon} strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    </div>
                    <span className="landing-feature-tag num">{c.tag}</span>
                  </div>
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
            <div className="legal-footer-links">
              <a href="#" className="legal-link" onClick={openDoc('privacy')}>
                Политика конфиденциальности
              </a>
              <a href="#" className="legal-link" onClick={openDoc('pd_policy')}>
                Положение об обработке персональных данных
              </a>
              <a href="#" className="legal-link" onClick={openDoc('pd_consent')}>
                Согласие на обработку ПДн
              </a>
            </div>
          </div>
        </footer>
        {legalModal}
      </div>
    );
  }

  return (
    <div className="auth-wrap">
      <LiquidBackdrop />

      <header className="topbar landing-topbar">
        <div className="brand" style={{ cursor: 'pointer' }} onClick={() => setView('landing')}>
          <div className="brand-Orb">
            <svg viewBox="0 0 28 28" width="22" height="22" aria-hidden="true">
              <path d="M3.5 13.5 14 4l10.5 9.5V24h-21z" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round" />
              <rect x="11.5" y="15" width="5" height="9" className="brand-door" />
            </svg>
          </div>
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
          <div className="auth-card-header">
            <div className="section-eyebrow num">ЕДИНЫЙ КОНТУР АВТОРИЗАЦИИ · КАЛИНИНГРАД</div>
            <h2 className="auth-card-title">
              {tab === 'login'
                ? 'Вход в личный кабинет'
                : tab === 'register'
                  ? 'Регистрация жителя и подача обращения'
                  : 'Восстановление доступа к аккаунту'}
            </h2>
          </div>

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
{intake && (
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
            )}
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
                  <PasswordInput
                    required
                    placeholder="Введите пароль"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="current-password"
                  />
                </div>

                {loginCaptcha && renderCaptchaBox()}

                <div className="consent-box">
                  <label className="checkbox-line consent-line">
                    <input type="checkbox" checked={loginAgree} onChange={(e) => setLoginAgree(e.target.checked)} />
                    <span>
                      Я ознакомлен(а) и принимаю{' '}
                      <a href="#" className="legal-link" onClick={openDoc('privacy')}>
                        Политику конфиденциальности
                      </a>{' '}
                      и{' '}
                      <a href="#" className="legal-link" onClick={openDoc('pd_policy')}>
                        Положение об обработке персональных данных
                      </a>{' '}
                      *
                    </span>
                  </label>
                </div>

                <button type="submit" className="btn btn-primary auth-submit" disabled={loading || !loginAgree}>
                  {loading ? 'Проверка доступа…' : 'Войти в систему'}
                </button>
              </form>
            )}

            {tab === 'register' && (
              <form onSubmit={handleRegister} className="auth-form">
                <div className="hint" style={{ marginBottom: '0.3rem' }}>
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
                    <PasswordInput
                      required
                      minLength={8}
                      placeholder="Придумайте пароль"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      autoComplete="new-password"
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

                <div className="consent-box">
                  <label className="checkbox-line consent-line">
                    <input
                      type="checkbox"
                      checked={regPrivacyAgree}
                      onChange={(e) => setRegPrivacyAgree(e.target.checked)}
                    />
                    <span>
                      Я ознакомлен(а) и принимаю условия{' '}
                      <a href="#" className="legal-link" onClick={openDoc('privacy')}>
                        Политики конфиденциальности
                      </a>{' '}
                      портала «Домовой» *
                    </span>
                  </label>
                  <label className="checkbox-line consent-line">
                    <input type="checkbox" checked={regPdAgree} onChange={(e) => setRegPdAgree(e.target.checked)} />
                    <span>
                      Даю{' '}
                      <a href="#" className="legal-link" onClick={openDoc('pd_consent')}>
                        согласие на обработку персональных данных
                      </a>{' '}
                      в соответствии с{' '}
                      <a href="#" className="legal-link" onClick={openDoc('pd_policy')}>
                        Положением об обработке ПДн
                      </a>{' '}
                      (ФЗ от 27.07.2006 № 152-ФЗ) *
                    </span>
                  </label>
                </div>

                <button
                  type="submit"
                  className="btn btn-primary auth-submit"
                  disabled={loading || !regPrivacyAgree || !regPdAgree}
                >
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
                        <PasswordInput
                          required
                          minLength={8}
                          placeholder="Введите новый пароль"
                          value={newPassword}
                          onChange={(e) => setNewPassword(e.target.value)}
                          autoComplete="new-password"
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
          <div className="auth-legal-footer">
            <a href="#" className="legal-link" onClick={openDoc('privacy')}>
              Политика конфиденциальности
            </a>
            <span>·</span>
            <a href="#" className="legal-link" onClick={openDoc('pd_policy')}>
              Обработка персональных данных
            </a>
            <span>·</span>
            <a href="#" className="legal-link" onClick={openDoc('pd_consent')}>
              Согласие на обработку ПДн
            </a>
          </div>
        </div>
      </div>
      {legalModal}
    </div>
  );
}
