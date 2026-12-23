import { useState } from 'react';
import { api } from '../api/client';
import type { AlertStatus, RiskLevel, ServiceRequestStatus } from '../api/types';
import { useAsync } from '../hooks/useAsync';
import { RefreshIcon } from '../components/Icons';
import { formatLiters } from '../utils/format';

const RISK_META: Record<RiskLevel, { label: string; tone: 'ok' | 'warn' | 'alert' }> = {
  low: { label: 'Düşük', tone: 'ok' },
  medium: { label: 'Orta', tone: 'warn' },
  high: { label: 'Yüksek', tone: 'alert' },
};

const ALERT_STATUS_LABELS: Record<AlertStatus, string> = {
  open: 'Açık',
  notified: 'Bildirildi',
  reminded: 'Hatırlatıldı',
  resolved_false_alarm: 'Sorun Yok',
  resolved_by_user: 'Kullanıcı Çözdü',
  resolved_auto_normal: 'Normale Döndü',
  escalated: 'Eskale Edildi',
};

const SR_STATUS_LABELS: Record<ServiceRequestStatus, string> = {
  open: 'Açık',
  assigned: 'Ekip Atandı',
  done: 'Tamamlandı',
};

const SR_REASON_LABELS: Record<string, string> = {
  user_requested: 'Kullanıcı istedi',
  auto_escalated: 'Otomatik (zaman aşımı)',
};

function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  return iso.replace('T', ' ').slice(0, 16);
}

export function AlertsPanel({ apartmentId, isAdmin }: { apartmentId: string; isAdmin: boolean }) {
  const [riskFilter, setRiskFilter] = useState<string>('all');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [onlyThisApt, setOnlyThisApt] = useState<boolean>(false);
  const [srStatusFilter, setSrStatusFilter] = useState<string>('all');
  const [updatingId, setUpdatingId] = useState<number | null>(null);
  const [srActionError, setSrActionError] = useState<string | null>(null);

  const alertsReq = useAsync(
    () =>
      api.alerts({
        apartmentId: onlyThisApt || !isAdmin ? apartmentId : undefined,
        riskLevel: riskFilter === 'all' ? undefined : riskFilter,
        status: statusFilter === 'all' ? undefined : statusFilter,
      }),
    [apartmentId, onlyThisApt, isAdmin, riskFilter, statusFilter],
  );

  const srReq = useAsync(
    () =>
      api.serviceRequests({
        apartmentId: onlyThisApt || !isAdmin ? apartmentId : undefined,
        status: srStatusFilter === 'all' ? undefined : srStatusFilter,
      }),
    [apartmentId, onlyThisApt, isAdmin, srStatusFilter],
  );

  const handleSrStatusChange = async (id: number, nextStatus: ServiceRequestStatus) => {
    setUpdatingId(id);
    setSrActionError(null);
    try {
      await api.updateServiceRequest(id, { status: nextStatus });
      srReq.reload();
    } catch (err) {
      setSrActionError(err instanceof Error ? err.message : 'Durum güncellenemedi.');
    } finally {
      setUpdatingId(null);
    }
  };

  return (
    <div className="page">
      <div className="alerts-grid">
        {/* Uyarılar & Bildirim Geçmişi */}
        <section className="card">
          <header className="card__head">
            <div>
              <h3>Uyarılar ve Bildirim Geçmişi</h3>
              <p className="muted">Anomali uyarıları, risk seviyeleri ve gönderilen e-posta / SMS kayıtları</p>
            </div>
            <button
              type="button"
              className={`icon-btn ${alertsReq.loading ? 'is-spinning' : ''}`}
              onClick={alertsReq.reload}
              aria-label="Uyarıları yenile"
            >
              <RefreshIcon />
            </button>
          </header>

          <div className="feed__filters">
            {(['all', 'high', 'medium', 'low'] as const).map((r) => (
              <button
                key={r}
                type="button"
                className={`pill ${riskFilter === r ? 'is-active' : ''}`}
                onClick={() => setRiskFilter(r)}
              >
                {r === 'all' ? 'Tüm Riskler' : RISK_META[r].label}
              </button>
            ))}

            <select
              className="select-sm"
              aria-label="Durum filtresi"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="all">Tüm Durumlar</option>
              {Object.entries(ALERT_STATUS_LABELS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>

            {isAdmin && (
              <label className="toggle">
                <input
                  type="checkbox"
                  checked={onlyThisApt}
                  onChange={(e) => setOnlyThisApt(e.target.checked)}
                />
                <span className="toggle__track" />
                Sadece {apartmentId.replace('APT_', 'Daire ')}
              </label>
            )}
          </div>

          {alertsReq.error && <div className="error">{alertsReq.error}</div>}

          {alertsReq.loading && !alertsReq.data && (
            <div className="skeleton skeleton--chart" style={{ height: '180px' }} />
          )}

          {!alertsReq.error && alertsReq.data && alertsReq.data.length === 0 && (
            <div className="empty empty--calm">Kriterlere uygun uyarı kaydı bulunamadı.</div>
          )}

          <ul className="feed__list">
            {alertsReq.data?.map((alert) => {
              const risk = RISK_META[alert.risk_level] ?? RISK_META.medium;
              const consumption =
                typeof alert.anomaly_details.consumption_liters === 'number'
                  ? alert.anomaly_details.consumption_liters
                  : null;
              return (
                <li key={alert.id} className={`feed__item tone-${risk.tone}`}>
                  <div className="feed__item-head">
                    <span className={`badge badge--${risk.tone} badge--sm`}>
                      <span className="badge__dot" />
                      {risk.label}
                    </span>
                    <span className="chip">{ALERT_STATUS_LABELS[alert.status] ?? alert.status}</span>
                    <span className="feed__apt">{alert.apartment_id.replace('APT_', 'Daire ')}</span>
                    <span className="muted">{formatDateTime(alert.created_at)}</span>
                    {consumption !== null && (
                      <strong className="feed__liters">{formatLiters(consumption)}</strong>
                    )}
                  </div>

                  <div className="alert-meta-row">
                    <a
                      className="respond-inline-link"
                      href={`/respond/${alert.response_token}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Yanıt linkini aç (/respond/…)
                    </a>
                    {alert.responded_at && (
                      <span className="muted">Yanıt: {formatDateTime(alert.responded_at)}</span>
                    )}
                  </div>

                  {alert.notifications.length > 0 && (
                    <div className="notif-list">
                      <span className="muted">Bildirimler ({alert.notifications.length}):</span>
                      {alert.notifications.map((n) => (
                        <div key={n.id} className="notif-item">
                          <span className="chip">{n.channel.toUpperCase()}</span>
                          <span>{n.recipient}</span>
                          <span className={`chip chip--${n.status === 'failed' ? 'alert' : 'ok'}`}>
                            {n.status}
                          </span>
                          <span className="muted">{formatDateTime(n.sent_at)}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </section>

        {/* Teknik Servis Talepleri */}
        <section className="card">
          <header className="card__head">
            <div>
              <h3>Teknik Servis Talepleri</h3>
              <p className="muted">Kullanıcı talebi veya zaman aşımı ile açılan teknik ekip kayıtları</p>
            </div>
            <button
              type="button"
              className={`icon-btn ${srReq.loading ? 'is-spinning' : ''}`}
              onClick={srReq.reload}
              aria-label="Talepleri yenile"
            >
              <RefreshIcon />
            </button>
          </header>

          <div className="feed__filters">
            {(['all', 'open', 'assigned', 'done'] as const).map((s) => (
              <button
                key={s}
                type="button"
                className={`pill ${srStatusFilter === s ? 'is-active' : ''}`}
                onClick={() => setSrStatusFilter(s)}
              >
                {s === 'all' ? 'Tümü' : SR_STATUS_LABELS[s]}
              </button>
            ))}
          </div>

          {srActionError && <div className="error">{srActionError}</div>}
          {srReq.error && <div className="error">{srReq.error}</div>}

          {srReq.loading && !srReq.data && (
            <div className="skeleton skeleton--chart" style={{ height: '180px' }} />
          )}

          {!srReq.error && srReq.data && srReq.data.length === 0 && (
            <div className="empty empty--calm">Açık veya kayıtlı teknik servis talebi yok.</div>
          )}

          <ul className="feed__list">
            {srReq.data?.map((sr) => (
              <li
                key={sr.id}
                className={`feed__item tone-${sr.status === 'done' ? 'ok' : sr.status === 'assigned' ? 'warn' : 'alert'}`}
              >
                <div className="feed__item-head">
                  <strong>#{sr.id}</strong>
                  <span className="feed__apt">{sr.apartment_id.replace('APT_', 'Daire ')}</span>
                  <span className="chip">{SR_REASON_LABELS[sr.reason] ?? sr.reason}</span>
                  <span className="muted">{formatDateTime(sr.created_at)}</span>
                </div>

                {sr.notes && <p className="sr-notes">{sr.notes}</p>}

                {!isAdmin && (
                  <div className="sr-actions">
                    <span className="muted">Durum:</span>
                    <span className="chip">{SR_STATUS_LABELS[sr.status] ?? sr.status}</span>
                  </div>
                )}

                {isAdmin && (
                <div className="sr-actions">
                  <span className="muted">Durum:</span>
                  {(['open', 'assigned', 'done'] as ServiceRequestStatus[]).map((st) => (
                    <button
                      key={st}
                      type="button"
                      className={`pill ${sr.status === st ? 'is-active' : ''}`}
                      disabled={updatingId === sr.id || sr.status === st}
                      onClick={() => handleSrStatusChange(sr.id, st)}
                    >
                      {SR_STATUS_LABELS[st]}
                    </button>
                  ))}
                </div>
                )}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
