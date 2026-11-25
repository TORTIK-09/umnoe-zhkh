import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../api';
import type { HouseDirectoryItem, PortalUser } from '../api';
import { Card } from '../ui';

export function ProfilePage({
  user,
  onUserUpdated,
}: {
  user: PortalUser;
  onUserUpdated: (updated: PortalUser) => void;
}) {
  const [fullName, setFullName] = useState(user.full_name || '');
  const [email, setEmail] = useState(user.email || '');
  const [phone, setPhone] = useState(user.phone || '');
  const [bio, setBio] = useState(user.bio || '');
  const [district, setDistrict] = useState(user.district || '');
  const [houseQuery, setHouseQuery] = useState('');
  const [houses, setHouses] = useState<HouseDirectoryItem[]>([]);
  const [houseId, setHouseId] = useState<number | null>(user.house_id ?? null);
  const [address, setAddress] = useState(user.address || '');
  const [entrance, setEntrance] = useState(user.entrance ? String(user.entrance) : '');
  const [apartment, setApartment] = useState(user.apartment ? String(user.apartment) : '');
  const [notifyEmail, setNotifyEmail] = useState(user.notify_email !== false);
  const [emailPassword, setEmailPassword] = useState('');
  const emailChanged = email.trim().toLowerCase() !== (user.email || '').toLowerCase();

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedToast, setSavedToast] = useState<string | null>(null);

  // Смена пароля
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [pwSaving, setPwSaving] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .housesDirectory(houseQuery, 50)
      .then((list) => {
        if (active) setHouses(list);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [houseQuery]);

  useEffect(() => {
    if (!savedToast) return;
    const t = window.setTimeout(() => setSavedToast(null), 4000);
    return () => window.clearTimeout(t);
  }, [savedToast]);

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSavedToast(null);
    setSaving(true);
    try {
      const res = await api.updateProfile({
        full_name: fullName,
        email,
        phone,
        bio,
        house_id: houseId,
        address,
        entrance: entrance ? Number(entrance) : null,
        apartment: apartment ? Number(apartment) : null,
        district,
        notify_email: notifyEmail,
        current_password: emailChanged ? emailPassword : undefined,
      });
      setEmailPassword('');
      onUserUpdated(res.user);
      setSavedToast('Настройки профиля успешно сохранены.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось сохранить профиль');
    } finally {
      setSaving(false);
    }
  };

  const handleChangePassword = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSavedToast(null);
    if (newPassword !== confirmPassword) {
      setError('Новый пароль и подтверждение пароля не совпадают');
      return;
    }
    setPwSaving(true);
    try {
      await api.updateProfilePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setSavedToast('Пароль вашей учётной записи успешно изменён.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка при смене пароля');
    } finally {
      setPwSaving(false);
    }
  };

  return (
    <div className="portal-page">
      {error && (
        <div className="auth-error" role="alert">
          {error}
        </div>
      )}
      {savedToast && (
        <div className="mail-banner card" style={{ padding: '0.85rem 1.15rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <b style={{ color: 'var(--ok)' }}>✓ {savedToast}</b>
            <button type="button" className="btn btn-small" onClick={() => setSavedToast(null)}>
              Закрыть
            </button>
          </div>
        </div>
      )}

      <div className="portal-grid">
        <Card
          title="Личный профиль и настройка данных"
          aside={
            <span className="chip chip-status small" style={{ '--c': 'var(--accent)' } as React.CSSProperties}>
              <i /> {user.role_label} · ID #{user.user_id}
            </span>
          }
        >
          <form onSubmit={handleSaveProfile} className="portal-form">
            <div className="form-row-2">
              <div className="field">
                <label>ФИО / Имя пользователя *</label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Иванов Иван Иванович"
                />
              </div>
              <div className="field">
                <label>Электронная почта (E-mail / Логин) *</label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="user@anisim-site.ru"
                />
              </div>
              {emailChanged && (
                <div className="field">
                  <label>Текущий пароль (нужен для смены почты) *</label>
                  <input
                    type="password"
                    required
                    autoComplete="current-password"
                    value={emailPassword}
                    onChange={(e) => setEmailPassword(e.target.value)}
                  />
                </div>
              )}
            </div>

            <div className="form-row-2">
              <div className="field">
                <label>Контактный телефон</label>
                <input
                  type="text"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+7 (900) 000-00-00"
                />
              </div>
              <div className="field">
                <label>Район / подразделение (г. Калининград)</label>
                <input
                  type="text"
                  value={district}
                  onChange={(e) => setDistrict(e.target.value)}
                  placeholder="Например: Центральный район"
                />
              </div>
            </div>

            <div className="field">
              <label>Должность / О себе / Примечание</label>
              <input
                type="text"
                value={bio}
                onChange={(e) => setBio(e.target.value)}
                placeholder="Например: Собственник квартиры / Инженер аварийной службы"
              />
            </div>

            <div className="field">
              <label>Мой дом в г. Калининград (подставляется по умолчанию при подаче жалоб)</label>
              <div className="form-row-2">
                <input
                  type="text"
                  placeholder="Поиск дома по улице в Калининграде..."
                  value={houseQuery}
                  onChange={(e) => setHouseQuery(e.target.value)}
                />
                <select
                  value={houseId ?? ''}
                  onChange={(e) => {
                    const id = e.target.value ? Number(e.target.value) : null;
                    setHouseId(id);
                    const found = houses.find((h) => h.house_id === id);
                    if (found) setAddress(found.address);
                  }}
                >
                  <option value="">Выберите дом из справочника</option>
                  {houses.map((h) => (
                    <option key={h.house_id} value={h.house_id}>
                      {h.address} ({h.district})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="form-row-3">
              <div className="field">
                <label>Адрес</label>
                <input
                  type="text"
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  placeholder="ул. Ленина, д. 10"
                />
              </div>
              <div className="field">
                <label>Подъезд</label>
                <input
                  type="number"
                  min={1}
                  max={30}
                  value={entrance}
                  onChange={(e) => setEntrance(e.target.value)}
                  placeholder="1"
                />
              </div>
              <div className="field">
                <label>Квартира</label>
                <input
                  type="number"
                  min={1}
                  max={1000}
                  value={apartment}
                  onChange={(e) => setApartment(e.target.value)}
                  placeholder="14"
                />
              </div>
            </div>

            <div className="complaint-reg-box">
              <label className="checkbox-line">
                <input
                  type="checkbox"
                  checked={notifyEmail}
                  onChange={(e) => setNotifyEmail(e.target.checked)}
                />
                <span>Получать почтовые уведомления о статусе заявок с anisim@anisim-site.ru</span>
              </label>
            </div>

            <div className="form-actions">
              <button type="submit" className="btn btn-primary" disabled={saving}>
                {saving ? 'Сохранение…' : 'Сохранить настройки профиля'}
              </button>
            </div>
          </form>
        </Card>

        <Card title="Безопасность и смена пароля" aside={<span className="hint">Защита учётной записи</span>}>
          <form onSubmit={handleChangePassword} className="portal-form">
            <div className="field">
              <label>Текущий пароль *</label>
              <input
                type="password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                placeholder="Введите текущий пароль"
              />
            </div>
            <div className="field">
              <label>Новый пароль (минимум 8 символов) *</label>
              <input
                type="password"
                required
                minLength={8}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Введите новый пароль"
              />
            </div>
            <div className="field">
              <label>Повторите новый пароль *</label>
              <input
                type="password"
                required
                minLength={8}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Повторите новый пароль"
              />
            </div>
            <div className="form-actions">
              <button type="submit" className="btn btn-primary" disabled={pwSaving}>
                {pwSaving ? 'Обновление пароля…' : 'Сохранить новый пароль'}
              </button>
            </div>
          </form>
        </Card>
      </div>
    </div>
  );
}
