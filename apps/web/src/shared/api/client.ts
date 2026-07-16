import type { ApiErrorBody } from './types';

export const API_BASE = import.meta.env.VITE_API_BASE ?? '/api/v1';

export class ApiError extends Error {
  status: number;
  code: string;
  detail: unknown;

  constructor(status: number, body: ApiErrorBody | undefined) {
    super(body?.error?.message ?? '请求失败');
    this.status = status;
    this.code = body?.error?.code ?? 'UNKNOWN';
    this.detail = body?.error?.detail;
  }
}

export interface RequestOptions extends Omit<RequestInit, 'body'> {
  token?: string | null;
  body?: unknown;
}

export async function apiFetch<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const { token, headers, body, ...rest } = opts;
  const h = new Headers(headers);
  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    payload = JSON.stringify(body);
    h.set('Content-Type', 'application/json');
  }
  if (token) h.set('Authorization', `Bearer ${token}`);

  const res = await fetch(`${API_BASE}${path}`, { ...rest, headers: h, body: payload });
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  const data = text ? JSON.parse(text) : undefined;
  if (!res.ok) throw new ApiError(res.status, data as ApiErrorBody);
  return data as T;
}
