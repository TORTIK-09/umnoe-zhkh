import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../api';
import type { HouseDirectoryItem, PortalUser } from '../api';
import { PasswordInput } from '../LegalDocs';
import { useTheme } from '../theme';
import { Segmented } from '../ui';
import './account-desk.css';

export function ProfilePage({
  user,
  onUserUpdated,
}: {
  user: PortalUser;
  onUserUpdated: (updated: PortalUser) => void;
}) {
  const { theme, setTheme } = useTheme();
  const staff = user.role === 'worker';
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
    if (staff) return;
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
  }, [houseQuery, staff]);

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
      setSavedToast('Профиль сохранён.');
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
      setSavedToast('Пароль изменён.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка при смене пароля');
    } finally {
      setPwSaving(false);
    }
  };

  const passwordForm = (
    <form onSubmit={handleChangePassword} className="portal-form">
      <div className="field">
        <label htmlFor="profile-current-password">Текущий пароль</label>
        <PasswordInput id="profile-current-password" required autoComplete="current-password" value={currentPassword}
          onChange={(e) => setCurrentPassword(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="profile-new-password">Новый пароль (минимум 8 символов)</label>
        <PasswordInput id="profile-new-password" required minLength={8} autoComplete="new-password" value={newPassword}
          onChange={(e) => setNewPassword(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="profile-confirm-password">Повторите новый пароль</label>
        <PasswordInput id="profile-confirm-password" required minLength={8} autoComplete="new-password" value={confirmPassword}
          onChange={(e) => setConfirmPassword(e.target.value)} />
      </div>
      <div className="form-actions">
        <button type="submit" className="btn btn-primary" disabled={pwSaving}>
          {pwSaving ? 'Сохранение…' : 'Сохранить новый пароль'}
        </button>
      </div>
    </form>
  );

  const territories = staff ? user.district?.split(';').map((part) => part.trim()).filter(Boolean).join(', ') : undefined;

  return (
    <section className={staff ? 'staff-profile' : 'staff-profile workspace-profile'}>
      <header className="staff-profile-heading">
        <h1>Профиль</h1>
        <p>{user.role_label}{territories && ` · ${territories}`}</p>
      </header>
      {error && <div className="auth-error" role="alert">{error}</div>}
      {savedToast && <p className="staff-profile-success" role="status">{savedToast}</p>}

      <section className="staff-profile-panel">
        <h2>Контактные данные</h2>
        <form onSubmit={handleSaveProfile} className="portal-form">
          <label className="field">
            <span>ФИО</span>
            <input required autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} />
          </label>
          <div className="form-row-2">
            <label className="field">
              <span>Электронная почта</span>
              <input required type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <label className="field">
              <span>Телефон</span>
              <input type="tel" autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
            </label>
          </div>
          {emailChanged && (
            <div className="field">
              <label htmlFor="profile-email-password">Текущий пароль для смены почты</label>
              <PasswordInput id="profile-email-password" required autoComplete="current-password" value={emailPassword}
                onChange={(e) => setEmailPassword(e.target.value)} />
            </div>
          )}

          {!staff && (
            <details className="profile-extra">
              <summary>Дополнительные данные</summary>
              <div className="portal-form">
                <div className="form-row-2">
                  <label className="field">
                    <span>Район или подразделение</span>
                    <input value={district} onChange={(e) => setDistrict(e.target.value)} />
                  </label>
                  <label className="field">
                    <span>О себе</span>
                    <input value={bio} onChange={(e) => setBio(e.target.value)} />
                  </label>
                </div>
                <div className="form-row-2">
                  <label className="field">
                    <span>Поиск по улице</span>
                    <input type="search" value={houseQuery} onChange={(e) => setHouseQuery(e.target.value)} />
                  </label>
                  <label className="field">
                    <span>Дом из справочника</span>
                    <select value={houseId ?? ''} onChange={(e) => {
                      const id = e.target.value ? Number(e.target.value) : null;
                      setHouseId(id);
                      const found = houses.find((house) => house.house_id === id);
                      if (found) setAddress(found.address);
                    }}>
                      <option value="">Выберите дом</option>
                      {houses.map((house) => (
                        <option key={house.house_id} value={house.house_id}>
                          {house.address} ({house.district})
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="form-row-3">
                  <label className="field">
                    <span>Адрес</span>
                    <input value={address} onChange={(e) => setAddress(e.target.value)} />
                  </label>
                  <label className="field">
                    <span>Подъезд</span>
                    <input type="number" min={1} max={30} value={entrance} onChange={(e) => setEntrance(e.target.value)} />
                  </label>
                  <label className="field">
                    <span>Квартира</span>
                    <input type="number" min={1} max={1000} value={apartment} onChange={(e) => setApartment(e.target.value)} />
                  </label>
                </div>
              </div>
            </details>
          )}

          {!staff && (
            <label className="checkbox-line profile-notify">
              <input type="checkbox" checked={notifyEmail} onChange={(e) => setNotifyEmail(e.target.checked)} />
              <span>Получать на почту уведомления об обращениях</span>
            </label>
          )}

          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Сохранение…' : 'Сохранить профиль'}
            </button>
          </div>
        </form>
      </section>
      <details className="staff-profile-panel staff-security">
        <summary>Сменить пароль</summary>
        {passwordForm}
      </details>
      <section className="staff-profile-panel staff-profile-appearance">
        <h2>Оформление</h2>
        <Segmented label="Тема оформления" value={theme} onChange={setTheme} options={[
          { value: 'light', label: 'Светлая' },
          { value: 'dark', label: 'Тёмная' },
        ]} />
      </section>
    </section>
  );
}
