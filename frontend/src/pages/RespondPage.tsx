import { useState } from 'react';
import { api } from '../api/client';
import type { RespondAction, RespondResultResponse, RiskLevel } from '../api/types';
import { useAsync } from '../hooks/useAsync';
import { Logo } from '../components/Logo';
import { OceanBackground } from '../components/OceanBackground';
import { formatLiters, formatLocalDateTime } from '../utils/format';

const RISK_META: Record<RiskLevel, { label: string; tone: 'ok' | 'warn' | 'alert' }> = {
  low: { label: 'Düşük Risk', tone: 'ok' },
  medium: { label: 'Orta Risk', tone: 'warn' },
  high: { label: 'Yüksek Risk', tone: 'alert' },
};

const ALERT_STATUS_LABEL: Record<string, string> = {
  open: 'Açık',
  notified: 'Bildirim Gönderildi',
  reminded: 'Hatırlatma Gönderildi',
  resolved_false_alarm: 'Sorun Yok (Yanlış Alarm)',
  resolved_by_user: 'Kullanıcı Çözdü',
  resolved_auto_normal: 'Tüketim Normale Döndü',
  escalated: 'Teknik Ekibe Aktarıldı',
};

function readNumber(val: unknown): number | null {
  return typeof val === 'number' && Number.isFinite(val) ? val : null;
}

function readString(val: unknown): string | null {
  return typeof val === 'string' && val.trim() ? val : null;
}

export function RespondPage({ token }: { token: string }) {
  const { data, loading, error, reload } = useAsync(() => api.respondInfo(token), [token]);
  const [note, setNote] = useState('');
  const [submitting, setSubmitting] = useState<RespondAction | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [result, setResult] = useState<RespondResultResponse | null>(null);

  const handleAction = async (action: RespondAction) => {
    setSubmitting(action);
    setSubmitError(null);
    try {
      const res = await api.submitRespond(token, {
        action,
        note: note.trim() ? note.trim() : undefined,
      });
      setResult(res);
      reload();
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Yanıt gönderilemedi.');
    } finally {
      setSubmitting(null);
    }
  };

  const details = data?.anomaly_details ?? {};
  const consumption = readNumber(details.consumption_liters);
  const normal = readNumber(details.normal_consumption_liters);
  const when = readString(details.timestamp_local) ?? readString(details.timestamp) ?? data?.created_at ?? '';
  const fixture = readString(details.fixture) ?? readString(details.attached_to);
  const room = readString(details.room_type);
  const riskMeta = data ? (RISK_META[data.risk_level] ?? RISK_META.medium) : null;
  const alreadyHandled = Boolean(data?.already_responded || result);

  return (
    <>
      <OceanBackground />
      <div className="respond-shell">
        <header className="respond-header">
          <div className="brand">
            <Logo size={38} />
            <div>
              <span className="brand__name">WaterWise</span>
              <span className="brand__tag">Su Tüketim Uyarı Yanıtı</span>
            </div>
          </div>
          <a href="/" className="pill respond-home-link">
            Panele Git
          </a>
        </header>

        <main className="card respond-card">
          {loading && !data && (
            <div className="respond-loading">
              <span className="skeleton skeleton--text" style={{ width: '60%', height: '1.6rem' }} />
              <span className="skeleton skeleton--chart" style={{ height: '140px' }} />
            </div>
          )}

          {error && (
            <div className="error error--big">
              <strong>Uyarı bilgisi yüklenemedi.</strong>
              <p>{error}</p>
            </div>
          )}

          {data && (
            <>
              <div className="respond-card__top">
                <div>
                  <span className="muted">Daire</span>
                  <h1 className="respond-apt">{data.apartment_id.replace('APT_', 'Daire ')}</h1>
                </div>
                {riskMeta && (
                  <span className={`badge badge--${riskMeta.tone} badge--lg`}>
                    <span className="badge__dot" />
                    {riskMeta.label}
                  </span>
                )}
              </div>

              <div className="respond-summary">
                <div className="respond-stat">
                  <span className="muted">Zaman</span>
                  <strong>{when ? formatLocalDateTime(when) : '—'}</strong>
                </div>
                <div className="respond-stat">
                  <span className="muted">Ölçülen Tüketim</span>
                  <strong>{formatLiters(consumption)}</strong>
                </div>
                <div className="respond-stat">
                  <span className="muted">Normal Ortalama</span>
                  <strong>{formatLiters(normal)}</strong>
                </div>
                <div className="respond-stat">
                  <span className="muted">Konum / Cihaz</span>
                  <strong>{[room, fixture].filter(Boolean).join(' · ') || 'Genel Hat'}</strong>
                </div>
              </div>

              {readString(details.message) && (
                <p className="respond-message">{readString(details.message)}</p>
              )}

              {result && (
                <div className="respond-notice respond-notice--ok">
                  <strong>{result.message}</strong>
                  {result.service_request && (
                    <p className="muted">
                      Teknik Servis Talep No: #{result.service_request.id} (Durum: {result.service_request.status})
                    </p>
                  )}
                </div>
              )}

              {!result && data.already_responded && (
                <div className="respond-notice respond-notice--info">
                  <strong>Bu yanıt bağlantısı daha önce kullanılmış.</strong>
                  <p className="muted">
                    Mevcut durum: {ALERT_STATUS_LABEL[data.status] ?? data.status}
                  </p>
                </div>
              )}

              {!result && !data.already_responded && data.status === 'resolved_auto_normal' && (
                <div className="respond-notice respond-notice--info">
                  <strong>Son taramada tüketim normale dönmüş görünüyor.</strong>
                  <p className="muted">
                    Yine de aşağıdan kontrol sonucunuzu veya teknik ekip talebinizi bildirebilirsiniz.
                  </p>
                </div>
              )}

              {submitError && <div className="error">{submitError}</div>}

              {!alreadyHandled && (
                <div className="respond-form">
                  <label className="respond-label" htmlFor="respond-note">
                    Eklemek istediğiniz not (isteğe bağlı)
                  </label>
                  <textarea
                    id="respond-note"
                    className="respond-textarea"
                    rows={3}
                    maxLength={1000}
                    placeholder="Örn. Bahçe sulama açıktı veya tesisatta sızıntı gördüm..."
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    disabled={submitting !== null}
                  />

                  <div className="respond-actions">
                    <button
                      type="button"
                      className="respond-btn respond-btn--ok"
                      disabled={submitting !== null}
                      onClick={() => handleAction('no_issue')}
                    >
                      {submitting === 'no_issue' ? 'Gönderiliyor…' : 'Kontrol ettim, sorun yok'}
                    </button>
                    <button
                      type="button"
                      className="respond-btn respond-btn--aqua"
                      disabled={submitting !== null}
                      onClick={() => handleAction('resolved')}
                    >
                      {submitting === 'resolved' ? 'Gönderiliyor…' : 'Kendim çözdüm'}
                    </button>
                    <button
                      type="button"
                      className="respond-btn respond-btn--alert"
                      disabled={submitting !== null}
                      onClick={() => handleAction('need_technician')}
                    >
                      {submitting === 'need_technician'
                        ? 'Talep açılıyor…'
                        : 'Çözemedim, teknik ekip gelsin'}
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
        </main>
      </div>
    </>
  );
}
