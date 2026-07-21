import type { ApiErrorBody } from './types';

export const API_BASE = import.meta.env.VITE_API_BASE ?? '/api/v1';

export class ApiError extends Error {
  status: number;
  code: string;
  detail: unknown;

  constructor(status: number, body: ApiErrorBody | undefined) {
    super(body?.error?.message ?? (status >= 500 ? '服务暂时不可用，请稍后重试' : '请求失败'));
    this.name = 'ApiError';
    this.status = status;
    this.code = body?.error?.code ?? 'UNKNOWN';
    this.detail = body?.error?.detail;
  }
}

export class ApiNetworkError extends Error {
  code = 'NETWORK_ERROR';
  readonly cause: unknown;

  constructor(cause: unknown) {
    super('无法连接服务器，请检查网络后重试');
    this.name = 'ApiNetworkError';
    this.cause = cause;
  }
}

export interface RequestOptions extends Omit<RequestInit, 'body'> {
  token?: string | null;
  body?: unknown;
}

async function requestResponse(path: string, opts: RequestOptions): Promise<Response> {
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

  try {
    return await fetch(`${API_BASE}${path}`, { ...rest, headers: h, body: payload });
  } catch (error) {
    throw new ApiNetworkError(error);
  }
}

async function readError(res: Response): Promise<ApiError> {
  const text = await res.text();
  let data: ApiErrorBody | undefined;
  try {
    data = text ? (JSON.parse(text) as ApiErrorBody) : undefined;
  } catch {
    data = {
      error: { code: 'INVALID_RESPONSE', message: '服务器返回了无法解析的数据' },
    };
  }
  return new ApiError(res.status, data);
}

export async function apiFetch<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await requestResponse(path, opts);
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: unknown;
  try {
    data = text ? JSON.parse(text) : undefined;
  } catch {
    throw new ApiError(res.status, {
      error: { code: 'INVALID_RESPONSE', message: '服务器返回了无法解析的数据' },
    });
  }
  if (!res.ok) throw new ApiError(res.status, data as ApiErrorBody);
  return data as T;
}

/** 请求受鉴权保护的页面渲染图、导出文件等二进制资源。 */
export async function apiFetchBlob(path: string, opts: RequestOptions = {}): Promise<Blob> {
  const res = await requestResponse(path, opts);
  if (!res.ok) throw await readError(res);
  return res.blob();
}
