import { useState, type FormEvent } from 'react';
import { api, authStore } from '../api/client';
import type { UserInfo, UserRole } from '../api/types';
import { Logo } from '../components/Logo';
import { OceanBackground } from '../components/OceanBackground';
import { ChartIcon, HomeIcon, KeyIcon, ShieldIcon, WaveIcon } from '../components/Icons';

const ROLE_META: Record<UserRole, { title: string; desc: string }> = {
  resident: {
    title: 'Daire Girişi',
    desc: 'Dairenizin su tüketimini, uyarılarını ve tasarruf durumunu görün.',
  },
  admin: {
    title: 'Yönetici Girişi',
    desc: 'Tüm daireleri, uyarıları ve teknik servis taleplerini yönetin.',
  },
};

export function HomePage({ onLogin }: { onLogin: (user: UserInfo) => void }) {
  const [role, setRole] = useState<UserRole | null>(null);

  return (
    <>
      <OceanBackground />
      <div className="home-shell">
        <header className="home-hero">
          <Logo size={72} />
          <h1 className="home-hero__title">WaterWise</h1>
          <p className="home-hero__tag">
            Yapay zekâ destekli su tüketimi analizi. Kaçakları erken fark edin, suyu birlikte koruyalım.
          </p>
        </header>

        {role === null ? (
          <>
            <ul className="home-features">
              <li>
                <WaveIcon />
                <span>Saatlik tüketim takibi</span>
              </li>
              <li>
                <ShieldIcon />
                <span>Olağandışı kullanımda anında uyarı</span>
              </li>
              <li>
                <ChartIcon />
                <span>Armatür bazında tüketim analizi</span>
              </li>
            </ul>

            <div className="home-roles">
              {(['resident', 'admin'] as const).map((r, i) => (
                <button
                  key={r}
                  type="button"
                  className="card home-role"
                  style={{ ['--i' as string]: i }}
                  onClick={() => setRole(r)}
                >
                  <span className="home-role__icon">{r === 'resident' ? <HomeIcon /> : <KeyIcon />}</span>
                  <strong>{ROLE_META[r].title}</strong>
                  <span className="muted">{ROLE_META[r].desc}</span>
                  <span className="home-role__cta">Giriş yap →</span>
                </button>
              ))}
            </div>
          </>
        ) : (
          <LoginForm role={role} onBack={() => setRole(null)} onLogin={onLogin} />
        )}

        <footer className="footer">
          <span>💧 WaterWise · Sosyal sorumluluk projesi</span>
        </footer>
      </div>
    </>
  );
}

function LoginForm({
  role,
  onBack,
  onLogin,
}: {
  role: UserRole;
  onBack: () => void;
  onLogin: (user: UserInfo) => void;
}) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isResident = role === 'resident';

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.login(username.trim(), password);
      if (res.user.role !== role) {
        setError(
          isResident
            ? 'Bu bir yönetici hesabı. Lütfen “Yönetici Girişi”ni kullanın.'
            : 'Bu hesap yönetici hesabı değil. Lütfen “Daire Girişi”ni kullanın.',
        );
        return;
      }
      authStore.set(res.access_token);
      onLogin(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Giriş yapılamadı.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <form className="card login-card" onSubmit={handleSubmit}>
      <button type="button" className="login-back" onClick={onBack}>
        ← Geri
      </button>
      <div className="login-card__head">
        <span className="home-role__icon">{isResident ? <HomeIcon /> : <KeyIcon />}</span>
        <div>
          <h2>{ROLE_META[role].title}</h2>
          <p className="muted">{ROLE_META[role].desc}</p>
        </div>
      </div>

      <label className="login-field">
        <span>Kullanıcı adı</span>
        <input
          type="text"
          autoFocus
          autoComplete="username"
          autoCapitalize="characters"
          spellCheck={false}
          placeholder={isResident ? 'Apartman adınız (ör. APT_011)' : 'Yönetici kullanıcı adı'}
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          required
        />
      </label>

      <label className="login-field">
        <span>Şifre</span>
        <input
          type="password"
          autoComplete="current-password"
          placeholder="Şifreniz"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
      </label>

      {error && <div className="error">{error}</div>}

      <button type="submit" className="btn login-submit" disabled={submitting}>
        {submitting ? 'Giriş yapılıyor…' : 'Giriş Yap'}
      </button>

      {isResident && (
        <p className="muted login-help">Şifrenizi bilmiyorsanız apartman yöneticinize başvurun.</p>
      )}
    </form>
  );
}
