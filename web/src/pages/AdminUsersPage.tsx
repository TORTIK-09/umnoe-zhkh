import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../api';
import type { PortalEmail, PortalUser, SmtpConfig, UserRole } from '../api';
import { PasswordInput } from '../LegalDocs';
import { Card, Segmented } from '../ui';
import { useApp } from '../state';
import { DistrictChecks, UserDistrictEditor, districtGroups, useInspectorDistricts } from './tasks/InspectorDistricts';
import { loadApi } from './tasks/loadApi';
import './account-desk.css';

/** Закрепление территорий за инспектором или работником. Пусто — вся область. */
function TerritoryEditor({ user, all, onSaved }: { user: PortalUser; all: string[]; onSaved: (u: PortalUser) => void }) {
  const [picked, setPicked] = useState<string[]>(user.territories ?? []);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const toggle = (t: string) => setPicked((p) => (p.includes(t) ? p.filter((x) => x !== t) : [...p, t]));
  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      onSaved(await api.adminSetTerritories(user.user_id, picked));
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Не удалось сохранить территории.');
    } finally {
      setBusy(false);
    }
  };
  return (
    <details className="territory-editor">
      <summary>Территории: {(user.territories ?? []).length ? (user.territories ?? []).join(', ') : 'вся область'}</summary>
      <div className="territory-list">
        {all.map((t) => (
          <label key={t}>
            <input type="checkbox" checked={picked.includes(t)} onChange={() => toggle(t)} /> {t}
          </label>
        ))}
      </div>
      {err && <div className="auth-error">{err}</div>}
      <button type="button" className="btn btn-small" disabled={busy} onClick={save}>
        {busy ? 'Сохраняем…' : picked.length ? 'Закрепить выбранные' : 'Открыть всю область'}
      </button>
    </details>
  );
}

export function AdminUsersPage({ part }: { part?: 'users' | 'mail' } = {}) {
  const { meta } = useApp();
  const allDistricts = meta.all_districts ?? meta.districts ?? [];
  const [selectedSection, setSection] = useState<'users' | 'mail'>('users');
  const section = part ?? selectedSection;
  const [showCreate, setShowCreate] = useState(false);
  const [roleFilter, setRoleFilter] = useState<'all' | UserRole>('all');
  const [users, setUsers] = useState<PortalUser[]>([]);
  const [emails, setEmails] = useState<PortalEmail[]>([]);
  const [smtp, setSmtp] = useState<SmtpConfig | null>(null);
  const [smtpPass, setSmtpPass] = useState('');
  const [smtpSaved, setSmtpSaved] = useState(false);

  // Форма создания нового пользователя / работника
  const [newName, setNewName] = useState('');
  const [newEmail, setNewEmail] = useState('');
  const [newPass, setNewPass] = useState('');
  const [newRole, setNewRole] = useState<UserRole>('worker');
  const [newPhone, setNewPhone] = useState('');
  const [newDistrict, setNewDistrict] = useState('');
  // район большого города — необязательное поле инспектора (работника)
  const cityDistricts = useInspectorDistricts();
  const [newCityDistricts, setNewCityDistricts] = useState<string[]>([]);
  const newDistrictGroups = newRole === 'worker' ? districtGroups(cityDistricts.names, newDistrict ? [newDistrict] : []) : [];
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [selectedMail, setSelectedMail] = useState<PortalEmail | null>(null);

  // Блокировка с комментарием
  const [blockingUserId, setBlockingUserId] = useState<number | null>(null);
  const [blockComment, setBlockComment] = useState('');

  const loadAll = async () => {
    try {
      const [uRes, eRes, sRes] = await Promise.all([
        api.adminUsers(roleFilter === 'all' ? '' : roleFilter),
        api.myEmails(),
        api.adminGetSmtp(),
      ]);
      setUsers(uRes.items);
      setEmails(eRes.items);
      setSmtp(sRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка загрузки данных администратора');
    }
  };

  useEffect(() => {
    loadAll();
  }, [roleFilter]);

  useEffect(() => {
    if (!successMsg) return;
    const t = window.setTimeout(() => setSuccessMsg(null), 4500);
    return () => window.clearTimeout(t);
  }, [successMsg]);

  const handleCreateUser = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    setCreating(true);
    try {
      const created = await api.adminCreateUser({
        email: newEmail,
        password: newPass,
        full_name: newName,
        role: newRole,
        phone: newPhone,
        district: newDistrict,
      });
      setNewName('');
      setNewEmail('');
      setNewPass('');
      setNewPhone('');
      setNewDistrict('');
      setNewCityDistricts([]);
      const offered = new Set(newDistrictGroups.flatMap((g) => g.districts));
      const picked = newCityDistricts.filter((d) => offered.has(d));
      let districtNote = '';
      if (picked.length) {
        try {
          const res = await loadApi.inspector(created.user_id, { districts: picked });
          cityDistricts.remember(created.user_id, res.districts);
          districtNote = ` Район: ${res.districts.join(', ')}.`;
        } catch (err) {
          setError(`Пользователь создан, но район сохранить не удалось: ${err instanceof Error ? err.message : 'ошибка сервера'}. Укажите район в таблице ниже.`);
        }
      }
      setSuccessMsg(
        `Создан пользователь ${created.full_name} (${created.email}) с ролью «${created.role_label}». Уведомление с anisim@anisim-site.ru отправлено.${districtNote}`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось создать пользователя');
    } finally {
      setCreating(false);
    }
  };

  const handleRoleChange = async (u: PortalUser, nextRole: UserRole, nextActive: boolean, reason = '') => {
    setError(null);
    try {
      await api.adminUpdateUserRole(u.user_id, nextRole, nextActive, reason);
      setBlockingUserId(null);
      setBlockComment('');
      if (!nextActive) {
        setSuccessMsg(`Аккаунт ${u.email} заблокирован. Причина сохранена и отправлена на почту.`);
      } else {
        setSuccessMsg(`Обновлены права пользователя ${u.email}.`);
      }
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось обновить права');
    }
  };

  const handleSaveSmtp = async (e: FormEvent) => {
    e.preventDefault();
    if (!smtp) return;
    setSmtpSaved(false);
    setError(null);
    try {
      await api.adminSaveSmtp({
        smtp_from: smtp.smtp_from,
        smtp_host: smtp.smtp_host,
        smtp_port: Number(smtp.smtp_port) || 465,
        smtp_user: smtp.smtp_user,
        smtp_password: smtpPass,
        smtp_security: smtp.smtp_security,
      });
      setSmtpPass('');
      setSmtpSaved(true);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка сохранения настроек почты');
    }
  };

  return (
    <div className="admin-page">
      {!part && <header className="staff-profile-heading account-desk-header">
        <h1>Пользователи и почта</h1>
        {section === 'users' && (
          <button type="button" className={showCreate ? 'btn' : 'btn btn-primary'} aria-expanded={showCreate}
            aria-controls="admin-new-user" onClick={() => setShowCreate(!showCreate)}>
            {showCreate ? 'Свернуть форму' : 'Добавить пользователя'}
          </button>
        )}
      </header>}
      {!part && <div className="account-desk-tabs">
        <Segmented label="Разделы управления" value={section} onChange={setSection}
          options={[{ value: 'users', label: 'Пользователи' }, { value: 'mail', label: 'Почта' }]} />
      </div>}
      {error && (
        <div className="auth-error" role="alert">
          {error}
        </div>
      )}
      {successMsg && (
        <div className="mail-banner card" style={{ padding: '0.85rem 1.1rem' }}>
          <b style={{ color: 'var(--ok)' }}>{successMsg}</b>
        </div>
      )}

      <section className="account-desk-panel" hidden={section !== 'users'} aria-label="Пользователи">
        <div id="admin-new-user" className="account-desk-form" hidden={!showCreate}>
          <Card
            title="Новая учётная запись"
          >
            <form onSubmit={handleCreateUser} className="portal-form">
              <div className="form-row-2">
                <div className="field">
                  <label htmlFor="create-user-name">Имя и должность</label>
                  <input id="create-user-name"
                    type="text"
                    required
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="create-user-role">Роль</label>
                  <select id="create-user-role" value={newRole} onChange={(e) => setNewRole(e.target.value as UserRole)}>
                    <option value="worker">Работник ЖКХ (исправление жалоб)</option>
                    <option value="administrator">Администратор (аналитика «Домовой» без доступа к пользователям)</option>
                    <option value="admin">Админ (полный доступ: аналитика + управление пользователями)</option>
                    <option value="user">Пользователь / Житель (подача жалоб)</option>
                  </select>
                </div>
              </div>

              <div className="form-row-2">
                <div className="field">
                  <label htmlFor="create-user-email">Электронная почта</label>
                  <input id="create-user-email"
                    type="email"
                    required
                    value={newEmail}
                    onChange={(e) => setNewEmail(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="create-user-password">Пароль</label>
                  <PasswordInput id="create-user-password"
                    required
                    minLength={8}
                    placeholder="Минимум 8 символов"
                    value={newPass}
                    onChange={(e) => setNewPass(e.target.value)}
                  />
                </div>
              </div>

              <div className="form-row-2">
                <div className="field">
                  <label htmlFor="create-user-phone">Телефон</label>
                  <input id="create-user-phone"
                    type="text"
                    value={newPhone}
                    onChange={(e) => setNewPhone(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="create-user-district">Закреплённая территория</label>
                  <select id="create-user-district" value={newDistrict} onChange={(e) => setNewDistrict(e.target.value)}>
                    <option value="">Вся область</option>
                    {allDistricts.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {newDistrictGroups.length > 0 && (
                <div className="field">
                  <label>Район (необязательно)</label>
                  <DistrictChecks groups={newDistrictGroups} value={newCityDistricts} onChange={setNewCityDistricts} className="territory-list" />
                </div>
              )}

              <div className="form-actions">
                <button type="submit" className="btn btn-primary" disabled={creating}>
                  {creating ? 'Создание учётной записи…' : 'Создать пользователя и отправить письмо'}
                </button>
              </div>
            </form>
          </Card>
        </div>
        <Card
          title={`Учётные записи (${users.length})`}
          aside={
            <Segmented
              value={roleFilter}
              onChange={setRoleFilter}
              options={[
                { value: 'all', label: 'Все роли' },
                { value: 'admin', label: 'Админы' },
                { value: 'administrator', label: 'Администраторы' },
                { value: 'worker', label: 'Работники ЖКХ' },
                { value: 'user', label: 'Жители' },
              ]}
            />
          }
          pad={false}
        >
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Имя</th>
                  <th>Электронная почта</th>
                  <th>Роль</th>
                  <th>Контакты и участки</th>
                  <th>Статус</th>
                  <th>Управление правами</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => {
                  const isBlocking = blockingUserId === u.user_id;
                  return (
                    <tr key={u.user_id}>
                      <td className="num">#{u.user_id}</td>
                      <td className="strong">{u.full_name}</td>
                      <td className="admin-user-email">{u.email}</td>
                      <td>
                        <span
                          className="chip chip-status small"
                          style={
                            {
                              '--c':
                                u.role === 'admin'
                                  ? 'var(--crit)'
                                  : u.role === 'administrator'
                                    ? 'var(--risk)'
                                    : u.role === 'worker'
                                      ? 'var(--accent)'
                                      : 'var(--ok)',
                            } as React.CSSProperties
                          }
                        >
                          <i />
                          {u.role_label}
                        </span>
                      </td>
                      <td className="muted">
                        {[u.phone, u.role === 'administrator' || u.role === 'worker' ? null : u.district, u.address].filter(Boolean).join(' · ') || '—'}
                        {(u.role === 'administrator' || u.role === 'worker') && (
                          <TerritoryEditor
                            key={`${u.user_id}:${(u.territories ?? []).join(';')}`}
                            user={u}
                            all={allDistricts}
                            onSaved={(nu) => setUsers((list) => list.map((x) => (x.user_id === nu.user_id ? { ...x, ...nu } : x)))}
                          />
                        )}
                        {u.role === 'worker' &&
                          (() => {
                            const saved = cityDistricts.saved[u.user_id] ?? [];
                            const groups = districtGroups(cityDistricts.names, u.territories ?? [], saved);
                            return groups.length > 0 ? (
                              <UserDistrictEditor
                                key={`d:${u.user_id}:${saved.join(';')}:${(u.territories ?? []).join(';')}`}
                                userId={u.user_id}
                                saved={saved}
                                groups={groups}
                                onSaved={(d) => {
                                  cityDistricts.remember(u.user_id, d);
                                  setSuccessMsg(`Район пользователя ${u.email} сохранён: ${d.length ? d.join(', ') : 'не указан'}.`);
                                }}
                              />
                            ) : null;
                          })()}
                      </td>
                      <td>
                        {u.active !== false ? (
                          <span style={{ color: 'var(--ok)', fontWeight: 600 }}>Активен</span>
                        ) : (
                          <div>
                            <div style={{ color: 'var(--crit)', fontWeight: 700 }}>Заблокирован</div>
                            {u.block_reason && (
                              <div className="hint" style={{ maxWidth: 240 }}>
                                Причина: <b>{u.block_reason}</b>
                              </div>
                            )}
                          </div>
                        )}
                      </td>
                      <td>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.45rem' }}>
                          <div className="admin-user-actions">
                            <select
                              value={u.role}
                              aria-label={`Роль: ${u.full_name}`}
                              onChange={(e) => handleRoleChange(u, e.target.value as UserRole, u.active !== false, u.block_reason || '')}
                            >
                              <option value="admin">Админ (полный доступ)</option>
                              <option value="administrator">Администратор (без пользователей)</option>
                              <option value="worker">Работник ЖКХ</option>
                              <option value="user">Житель</option>
                            </select>
                            {u.active === false ? (
                              <button
                                type="button"
                                className="btn btn-small"
                                onClick={() => handleRoleChange(u, u.role, true, '')}
                              >
                                Разблокировать
                              </button>
                            ) : (
                              <button
                                type="button"
                                className="btn btn-small"
                                onClick={() => {
                                  if (isBlocking) {
                                    setBlockingUserId(null);
                                  } else {
                                    setBlockingUserId(u.user_id);
                                    setBlockComment('');
                                  }
                                }}
                              >
                                {isBlocking ? 'Отмена' : 'Заблокировать'}
                              </button>
                            )}
                          </div>

                          {isBlocking && (
                            <div className="block-comment-box">
                              <input
                                type="text"
                                placeholder="Комментарий к блокировке (причина)..."
                                value={blockComment}
                                onChange={(e) => setBlockComment(e.target.value)}
                                autoFocus
                              />
                              <button
                                type="button"
                                className="btn btn-primary btn-small"
                                onClick={() =>
                                  handleRoleChange(
                                    u,
                                    u.role,
                                    false,
                                    blockComment.trim() || 'Заблокирован администратором портала',
                                  )
                                }
                              >
                                Подтвердить блокировку
                              </button>
                            </div>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      </section>

      <section className="account-desk-panel" hidden={section !== 'mail'} aria-label="Почта">
        <Card
          title="Настройки отправки писем"
        >
          {smtp && (
            <form onSubmit={handleSaveSmtp} className="portal-form">
              <div className="form-row-2">
                <div className="field">
                  <label htmlFor="mail-from">Адрес отправителя</label>
                  <input id="mail-from"
                    type="email"
                    value={smtp.smtp_from}
                    onChange={(e) => setSmtp({ ...smtp, smtp_from: e.target.value })}
                  />
                </div>
                <div className="field">
                  <label htmlFor="mail-host">SMTP-сервер</label>
                  <input id="mail-host"
                    type="text"
                    value={smtp.smtp_host}
                    onChange={(e) => setSmtp({ ...smtp, smtp_host: e.target.value })}
                  />
                </div>
              </div>
              <div className="form-row-3">
                <div className="field">
                  <label htmlFor="mail-port">Порт</label>
                  <input id="mail-port"
                    type="number"
                    value={smtp.smtp_port}
                    onChange={(e) => setSmtp({ ...smtp, smtp_port: Number(e.target.value) })}
                  />
                </div>
                <div className="field">
                  <label htmlFor="mail-login">Логин SMTP</label>
                  <input id="mail-login"
                    type="text"
                    value={smtp.smtp_user}
                    onChange={(e) => setSmtp({ ...smtp, smtp_user: e.target.value })}
                  />
                </div>
                <div className="field">
                  <label htmlFor="mail-password">Пароль SMTP {smtp.has_password ? '(задан)' : '(не задан)'}</label>
                  <PasswordInput id="mail-password"
                    value={smtpPass}
                    onChange={(e) => setSmtpPass(e.target.value)}
                  />
                </div>
              </div>
              <div className="form-actions">
                <button type="submit" className="btn btn-small">
                  Сохранить настройки почты
                </button>
                {smtpSaved && <span style={{ color: 'var(--ok)', fontWeight: 600 }}>Сохранено</span>}
              </div>
            </form>
          )}
        </Card>
        <Card
          title={`Отправленные письма (${emails.length})`}
        >
          {selectedMail && (
            <div className="mail-banner" style={{ marginBottom: '1rem' }}>
              <div className="mail-banner-head">
                <b>{selectedMail.subject}</b>
                <button type="button" className="btn btn-small" onClick={() => setSelectedMail(null)}>
                  Закрыть просмотр
                </button>
              </div>
              <div className="mail-banner-meta num">
                <span>От: {selectedMail.from_email}</span>
                <span>Кому: {selectedMail.to_email}</span>
                <span>Дата: {selectedMail.created_at.replace('T', ' ')}</span>
                <span>{selectedMail.smtp_info}</span>
              </div>
              <pre className="mail-preview-text">{selectedMail.body_text}</pre>
            </div>
          )}

          <div className="email-list">
            {emails.map((m) => (
              <div
                key={m.email_id}
                className={`email-item${selectedMail?.email_id === m.email_id ? ' active' : ''}`}
                onClick={() => setSelectedMail(m)}
              >
                <div className="email-item-top">
                  <span className={`mail-kind kind-${m.kind}`}>
                    {m.kind === 'registration'
                      ? 'Регистрация'
                      : m.kind === 'complaint_resolved'
                        ? 'Жалоба исправлена'
                        : m.kind === 'account_blocked'
                          ? 'Блокировка аккаунта'
                          : m.kind === 'password_reset'
                            ? 'Восстановление пароля'
                            : 'Жалоба подана'}
                  </span>
                  <span className="num muted">{m.created_at.replace('T', ' ')}</span>
                </div>
                <div className="email-item-subj">{m.subject}</div>
                <div className="email-item-from num">
                  От: <b>{m.from_email}</b> → Кому: <b>{m.to_email}</b> · <span className="muted">{m.smtp_info}</span>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </section>
    </div>
  );
}
