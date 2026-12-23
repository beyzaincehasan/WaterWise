import type {
  AnomalyDetectRequest,
  AnomalyLogItem,
  AnomalyPredictionResponse,
  ApartmentListItem,
  ApartmentStatsResponse,
  DailyConsumptionItem,
  DemoSimulateRequest,
  DemoSimulateResponse,
  FixtureBreakdownItem,
  HealthResponse,
  RespondInfoResponse,
  RespondRequest,
  RespondResultResponse,
  ServiceRequestItem,
  ServiceRequestUpdate,
  AlertItem,
  LoginResponse,
  UserInfo,
  UserListItem,
} from './types';

const BASE_URL: string =
  // Varsayılan: aynı adres; Vite proxy /api isteklerini backend'e aktarır (localhost, LAN veya tünel)
  (import.meta.env.VITE_API_URL as string | undefined) ?? '';

const TOKEN_KEY = 'waterwise.token';

/** Oturum token'ı tarayıcıda saklanır; sayfa yenilense de giriş korunur. */
export const authStore = {
  get: (): string | null => localStorage.getItem(TOKEN_KEY),
  set: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

let onUnauthorized: (() => void) | null = null;

/** Oturum düşünce (401) çağrılacak fonksiyonu kaydeder (ör. giriş ekranına dön). */
export function setUnauthorizedHandler(handler: (() => void) | null) {
  onUnauthorized = handler;
}

type QueryValue = string | number | boolean | null | undefined;

function buildQuery(params: Record<string, QueryValue>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && value !== '') {
      search.set(key, String(value));
    }
  }
  const text = search.toString();
  return text ? `?${text}` : '';
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  const token = authStore.get();
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(init?.headers ?? {}),
      },
    });
  } catch {
    throw new Error('Backend’e ulaşılamadı. Sunucunun 8000 portunda çalıştığından emin ol.');
  }

  if (response.status === 401 && token && !path.startsWith('/api/v1/auth/login')) {
    authStore.clear();
    onUnauthorized?.();
  }

  if (!response.ok) {
    let message = `İstek başarısız oldu (${response.status})`;
    try {
      const body: unknown = await response.json();
      if (body && typeof body === 'object') {
        const record = body as Record<string, unknown>;
        const detail = record.detail ?? record.error;
        if (typeof detail === 'string') message = detail;
        else if (detail) message = JSON.stringify(detail);
      }
    } catch {
      /* gövde JSON değil, varsayılan mesaj kalsın */
    }
    throw new Error(message);
  }

  return (await response.json()) as T;
}

const apt = (id: string) => `/api/v1/apartments/${encodeURIComponent(id)}`;

export const api = {
  login: (username: string, password: string) =>
    request<LoginResponse>('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),

  me: () => request<UserInfo>('/api/v1/auth/me'),

  changePassword: (currentPassword: string, newPassword: string) =>
    request<UserInfo>('/api/v1/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    }),

  users: () => request<UserListItem[]>('/api/v1/auth/users'),

  health: () => request<HealthResponse>('/health'),

  apartments: () => request<ApartmentListItem[]>('/api/v1/apartments'),

  stats: (id: string) => request<ApartmentStatsResponse>(`${apt(id)}/stats`),

  dailyConsumption: (id: string, startDate?: string, endDate?: string) =>
    request<DailyConsumptionItem[]>(
      `${apt(id)}/daily-consumption${buildQuery({ start_date: startDate, end_date: endDate })}`,
    ),

  fixtureBreakdown: (id: string, startDate?: string, endDate?: string) =>
    request<FixtureBreakdownItem[]>(
      `${apt(id)}/fixture-breakdown${buildQuery({ start_date: startDate, end_date: endDate })}`,
    ),

  evaluateRange: (id: string, startTime: string, endTime: string) =>
    request<AnomalyPredictionResponse[]>(
      `${apt(id)}/evaluate-range${buildQuery({ start_time: startTime, end_time: endTime })}`,
    ),

  anomalies: (params: {
    apartmentId?: string;
    status?: 'Anormal' | 'Şüpheli';
    limit?: number;
  }) =>
    request<AnomalyLogItem[]>(
      `/api/v1/anomalies${buildQuery({
        apartment_id: params.apartmentId,
        status: params.status,
        limit: params.limit ?? 50,
      })}`,
    ),

  detect: (body: AnomalyDetectRequest) =>
    request<AnomalyPredictionResponse>('/api/v1/anomalies/detect', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  simulateDemo: (body: DemoSimulateRequest) =>
    request<DemoSimulateResponse>('/api/v1/anomalies/simulate-demo', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  alerts: (params?: { apartmentId?: string; status?: string; riskLevel?: string; limit?: number }) =>
    request<AlertItem[]>(
      `/api/v1/alerts${buildQuery({
        apartment_id: params?.apartmentId,
        status: params?.status,
        risk_level: params?.riskLevel,
        limit: params?.limit ?? 50,
      })}`,
    ),

  respondInfo: (token: string) =>
    request<RespondInfoResponse>(`/api/v1/respond/${encodeURIComponent(token)}`),

  submitRespond: (token: string, body: RespondRequest) =>
    request<RespondResultResponse>(`/api/v1/respond/${encodeURIComponent(token)}`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  serviceRequests: (params?: { apartmentId?: string; status?: string }) =>
    request<ServiceRequestItem[]>(
      `/api/v1/service-requests${buildQuery({
        apartment_id: params?.apartmentId,
        status: params?.status,
      })}`,
    ),

  updateServiceRequest: (id: number, body: ServiceRequestUpdate) =>
    request<ServiceRequestItem>(`/api/v1/service-requests/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
};
