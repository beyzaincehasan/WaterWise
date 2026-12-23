import { useState, type FormEvent } from 'react';
import { api } from '../api/client';
import { CloseIcon } from './Icons';

export function ChangePasswordDialog({ onClose }: { onClose: () => void }) {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [repeat, setRepeat] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (next.length < 6) {
      setError('Yeni şifre en az 6 karakter olmalı.');
      return;
    }
    if (next !== repeat) {
      setError('Yeni şifreler birbiriyle aynı değil.');
      return;
    }
    setSubmitting(true);
    try {
      await api.changePassword(current, next);
      setDone(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Şifre değiştirilemedi.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <form className="card login-card modal" onClick={(e) => e.stopPropagation()} onSubmit={handleSubmit}>
        <header className="card__head">
          <h3>Şifre Değiştir</h3>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Kapat">
            <CloseIcon />
          </button>
        </header>

        {done ? (
          <>
            <div className="respond-notice respond-notice--ok">Şifreniz güncellendi.</div>
            <button type="button" className="btn" onClick={onClose}>
              Tamam
            </button>
          </>
        ) : (
          <>
            <label className="login-field">
              <span>Mevcut şifre</span>
              <input
                type="password"
                autoComplete="current-password"
                value={current}
                onChange={(e) => setCurrent(e.target.value)}
                required
              />
            </label>
            <label className="login-field">
              <span>Yeni şifre</span>
              <input
                type="password"
                autoComplete="new-password"
                placeholder="En az 6 karakter"
                value={next}
                onChange={(e) => setNext(e.target.value)}
                required
              />
            </label>
            <label className="login-field">
              <span>Yeni şifre (tekrar)</span>
              <input
                type="password"
                autoComplete="new-password"
                value={repeat}
                onChange={(e) => setRepeat(e.target.value)}
                required
              />
            </label>
            {error && <div className="error">{error}</div>}
            <button type="submit" className="btn" disabled={submitting}>
              {submitting ? 'Kaydediliyor…' : 'Kaydet'}
            </button>
          </>
        )}
      </form>
    </div>
  );
}
