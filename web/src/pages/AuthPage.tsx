import { Brand } from '../Brand';
import { useEffect, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { RefreshCw } from 'lucide-react';
import { api, setAuthSession } from '../api';
import type { CaptchaChallenge, HouseDirectoryItem, PortalEmail, PortalUser } from '../api';
import { LegalModal, PasswordInput } from '../LegalDocs';
import type { LegalDocKey } from '../LegalDocs';
import './public-design.css';

const KALININGRAD_IMAGE = `${import.meta.env.BASE_URL}domovoy-kaliningrad.webp`;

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

export function AuthPage({
  onAuth,
  blockedLink,
  cityControl,
}: {
  onAuth: (user: PortalUser, welcomeMail?: PortalEmail | null) => void;
  blockedLink?: string | null;
  cityControl?: ReactNode;
}) {
  const [tab, setTab] = useState<'login' | 'register' | 'reset'>('login');
  const heading = useRef<HTMLHeadingElement>(null);
  const focusHeading = useRef(false);
  // приём жалоб и самостоятельная регистрация жителей включаются на сервере; по умолчанию выключены
  const [intake, setIntake] = useState(false);
  useEffect(() => {
    let alive = true;
    api.authOptions().then((options) => {
      if (alive) setIntake(options.citizen_intake);
    }).catch(() => {});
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
        tab === 'login' || tab === 'register'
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

  useEffect(() => {
    if (focusHeading.current) {
      heading.current?.focus({ preventScroll: true });
      focusHeading.current = false;
    }
  }, [tab, resetStep]);

  useEffect(() => {
    if (blockedLink) setTab('login');
  }, [blockedLink]);

  useEffect(() => {
    if (tab === 'register') {
      loadCaptcha();
    }
  }, [tab]);

  useEffect(() => {
    if (tab !== 'register') return;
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
  }, [tab, houseSearch]);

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
      const res = await api.authLogin({ email, password });
      setAuthSession(res.token, res.user.view_key);
      onAuth(res.user, null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка входа');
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
      focusHeading.current = true;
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
      focusHeading.current = true;
      setTab('login');
      setSuccessMsg('Пароль изменён. Теперь можно войти.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка сброса пароля');
    } finally {
      setLoading(false);
    }
  };

  const openAuth = (targetTab: 'login' | 'register' | 'reset') => {
    focusHeading.current = true;
    setTab(targetTab);
    setError(null);
    setSuccessMsg(null);
    window.scrollTo({ top: 0 });
  };

  const renderCaptchaBox = () => (
    <div className="field public-captcha">
      <label htmlFor="auth-captcha">Введите 6 цифр с картинки</label>
      <div className="public-captcha-row">
        {captcha ? (
          <div
            className="captcha-svg"
            dangerouslySetInnerHTML={{ __html: captcha.svg }}
            role="img"
            aria-label="Защитный код"
          />
        ) : (
          <div className="captcha-svg muted">Загрузка…</div>
        )}
        <button
          type="button"
          className="public-captcha-refresh"
          onClick={loadCaptcha}
          title="Обновить картинку"
          aria-label="Обновить картинку"
        >
          <RefreshCw size={18} aria-hidden="true" />
        </button>
        <input
          id="auth-captcha"
          type="text"
          inputMode="numeric"
          required
          maxLength={8}
          value={captchaAnswer}
          onChange={(e) => setCaptchaAnswer(e.target.value.toUpperCase())}
          autoComplete="off"
        />
      </div>
    </div>
  );

  return (
    <div className="public-site">
      <div className="public-auth-photo" aria-hidden="true">
        <img src={KALININGRAD_IMAGE} alt="" width={1200} height={750} fetchPriority="high" />
      </div>
      <header className="public-topbar">
        <div className="public-frame public-topbar-inner">
          <Brand />
          {cityControl}
        </div>
      </header>
      <main className={`public-frame public-auth-grid${tab === 'register' ? ' public-auth-register' : ''}`}>
        <div className="public-auth-pane">
          {blockedLink && (
            <div className="security-alert" role="alert">
              Войдите, чтобы открыть раздел
            </div>
          )}

          <h1 ref={heading} tabIndex={-1}>
            {tab === 'login'
              ? 'Вход для сотрудников'
              : tab === 'register'
                ? 'Регистрация жителя'
                : 'Восстановление пароля'}
          </h1>
          <div className="public-auth-body">
            {error && (
              <div className="auth-error" role="alert">
                {error}
              </div>
            )}
            {successMsg && (
              <p className="public-auth-status" role="status">{successMsg}</p>
            )}

            {tab === 'login' && (
              <form onSubmit={handleLogin} className="auth-form">
                <div className="field">
                  <label htmlFor="login-email">Электронная почта</label>
                  <input
                    id="login-email"
                    type="email"
                    required
                    autoComplete="username"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="field">
                  <div className="public-field-heading">
                    <label htmlFor="login-password">Пароль</label>
                    <button
                      type="button"
                      className="public-text-button"
                      onClick={() => openAuth('reset')}
                    >
                      Забыли пароль?
                    </button>
                  </div>
                  <PasswordInput
                    id="login-password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="current-password"
                  />
                </div>

                <div className="public-consent">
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
                      </a>
                    </span>
                  </label>
                </div>

                <button type="submit" className="public-primary" disabled={loading || !loginAgree}>
                  {loading ? 'Вход…' : 'Войти'}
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
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label>Телефон</label>
                    <input
                      type="text"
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
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label>Пароль (минимум 8 символов) *</label>
                    <PasswordInput
                      required
                      minLength={8}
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
                      aria-label="Поиск дома по улице или адресу"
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
                          value={complaintText}
                          onChange={(e) => setComplaintText(e.target.value)}
                        />
                      </div>
                    </div>
                  )}
                </div>

                {renderCaptchaBox()}

                <div className="public-consent">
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
                  className="public-primary"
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
                    <div className="field">
                      <label htmlFor="reset-email">Электронная почта</label>
                      <input
                        id="reset-email"
                        type="email"
                        required
                        autoComplete="username"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                      />
                    </div>
                    <button type="submit" className="public-primary" disabled={loading}>
                      {loading ? 'Отправка кода…' : 'Отправить код'}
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
                      <label htmlFor="reset-confirm-email">Электронная почта</label>
                      <input
                        id="reset-confirm-email"
                        type="email"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        autoComplete="username"
                        required
                      />
                    </div>
                    <div className="form-row-2">
                      <div className="field">
                        <label htmlFor="reset-code">Код из письма</label>
                        <input
                          id="reset-code"
                          type="text"
                          inputMode="numeric"
                          autoComplete="one-time-code"
                          required
                          value={resetCode}
                          onChange={(e) => setResetCode(e.target.value)}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="reset-new-password">Новый пароль (от 8 символов)</label>
                        <PasswordInput
                          id="reset-new-password"
                          required
                          minLength={8}
                          value={newPassword}
                          onChange={(e) => setNewPassword(e.target.value)}
                          autoComplete="new-password"
                        />
                      </div>
                    </div>
                    <button type="submit" className="public-primary" disabled={loading}>
                      {loading ? 'Сохранение…' : 'Сохранить пароль'}
                    </button>
                    <button
                      type="button"
                      className="public-text-button"
                      onClick={() => {
                        focusHeading.current = true;
                        setResetStep('email');
                        setResetMail(null);
                      }}
                    >
                      Отправить код повторно
                    </button>
                  </form>
                )}
              </div>
            )}
          </div>
          {tab === 'login' ? (
            intake && (
              <button type="button" className="public-text-button public-auth-switch" onClick={() => openAuth('register')}>
                Зарегистрироваться
              </button>
            )
          ) : (
            <button type="button" className="public-text-button public-auth-switch" onClick={() => openAuth('login')}>
              Вернуться ко входу
            </button>
          )}
        </div>
      </main>
      <footer className="public-footer">
        <div className="public-frame">
          <button type="button" className="public-text-button" onClick={openDoc('privacy')}>
            Документы
          </button>
        </div>
      </footer>
      {legalModal}
    </div>
  );
}
