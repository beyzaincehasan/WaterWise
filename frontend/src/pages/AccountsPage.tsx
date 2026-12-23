import { api } from '../api/client';
import { useAsync } from '../hooks/useAsync';
import { RefreshIcon } from '../components/Icons';

/** Sunucu zamanları UTC'dir; yerel saate çevirerek gösterir. */
function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const date = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
  return date.toLocaleString('tr-TR', { dateStyle: 'short', timeStyle: 'short' });
}

/** Yönetici: tüm giriş hesaplarını ve son giriş zamanlarını listeler. */
export function AccountsPage() {
  const users = useAsync(() => api.users(), []);

  return (
    <div className="page">
      <section className="card">
        <header className="card__head">
          <div>
            <h3>Giriş Hesapları</h3>
            <p className="muted">
              Her daire, daire adıyla (ör. APT_011) giriş yapar. Şifreler sunucuda yalnızca şifrelenmiş
              (hash) olarak tutulur; ilk şifreler <code>backend/kullanici_sifreleri.txt</code> dosyasındadır.
            </p>
          </div>
          <button
            type="button"
            className={`icon-btn ${users.loading ? 'is-spinning' : ''}`}
            onClick={users.reload}
            aria-label="Hesapları yenile"
          >
            <RefreshIcon />
          </button>
        </header>

        {users.error && <div className="error">{users.error}</div>}

        {users.data && (
          <div className="accounts-table-wrap">
            <table className="accounts-table">
              <thead>
                <tr>
                  <th>Kullanıcı adı</th>
                  <th>Tür</th>
                  <th>Daire</th>
                  <th>Son giriş</th>
                </tr>
              </thead>
              <tbody>
                {users.data.map((u) => (
                  <tr key={u.username}>
                    <td>
                      <strong>{u.username}</strong>
                    </td>
                    <td>
                      <span className={`chip ${u.role === 'admin' ? 'chip--alert' : ''}`}>
                        {u.role === 'admin' ? 'Yönetici' : 'Daire'}
                      </span>
                    </td>
                    <td>{u.apartment_id ? u.apartment_id.replace('APT_', 'Daire ') : '—'}</td>
                    <td className="muted">{formatDateTime(u.last_login_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
