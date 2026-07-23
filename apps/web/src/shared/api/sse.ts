import type { ApiErrorBody } from './types';
import { API_BASE, ApiError, ApiNetworkError } from './client';

export interface SseCallbacks {
  onEvent: (event: string, data: unknown) => void;
  onError?: (err: unknown) => void;
  onDone?: () => void;
}

export interface SseRequestOptions {
  signal?: AbortSignal;
}

export interface ParsedSseEvent {
  event: string;
  data: unknown;
}

export class SseStreamError extends Error {
  code: string;
  detail: unknown;

  constructor(data: unknown) {
    const payload = data as { code?: string; message?: string; detail?: unknown } | undefined;
    super(payload?.message ?? '回答流异常中断');
    this.name = 'SseStreamError';
    this.code = payload?.code ?? 'QA_STREAM_ERROR';
    this.detail = payload?.detail;
  }
}

/** 从累计缓冲区中解析完整 SSE 帧，并保留末尾未完成帧。 */
export function parseSseBuffer(input: string): {
  events: ParsedSseEvent[];
  remainder: string;
} {
  const normalized = input.replace(/\r\n/g, '\n');
  const frames = normalized.split('\n\n');
  const remainder = frames.pop() ?? '';
  const events: ParsedSseEvent[] = [];

  for (const frame of frames) {
    if (!frame.trim()) continue;
    let event = 'message';
    const dataLines: string[] = [];
    for (const line of frame.split('\n')) {
      if (line.startsWith('event:')) event = line.slice(6).trim();
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart());
    }
    if (dataLines.length === 0) continue;
    events.push({ event, data: JSON.parse(dataLines.join('\n')) });
  }
  return { events, remainder };
}

async function responseError(response: Response): Promise<ApiError> {
  const text = await response.text();
  let body: ApiErrorBody | undefined;
  try {
    body = text ? (JSON.parse(text) as ApiErrorBody) : undefined;
  } catch {
    body = { error: { code: 'INVALID_RESPONSE', message: '服务器返回了无法解析的数据' } };
  }
  return new ApiError(response.status, body);
}

/** POST 请求并按 SSE 帧解析回调，用于 QA 流式回答。 */
export async function postSse(
  path: string,
  body: unknown,
  token: string | null | undefined,
  cb: SseCallbacks,
  options: SseRequestOptions = {},
): Promise<void> {
  try {
    let response: Response;
    try {
      response = await fetch(`${API_BASE}${path}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify(body),
        signal: options.signal,
      });
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') throw error;
      throw new ApiNetworkError(error);
    }

    if (!response.ok) throw await responseError(response);
    if (!response.body) throw new Error('服务器没有返回回答流');

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let protocolDone = false;

    const dispatch = (events: ParsedSseEvent[]) => {
      for (const item of events) {
        cb.onEvent(item.event, item.data);
        if (item.event === 'done') protocolDone = true;
        if (item.event === 'error') throw new SseStreamError(item.data);
      }
    };

    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseSseBuffer(buffer);
      buffer = parsed.remainder;
      dispatch(parsed.events);
    }

    buffer += decoder.decode();
    if (buffer.trim()) dispatch(parseSseBuffer(`${buffer}\n\n`).events);
    if (!protocolDone) {
      throw new SseStreamError({
        code: 'QA_STREAM_INTERRUPTED',
        message: '回答连接已中断，已保留接收内容，可使用原请求重试',
      });
    }
    cb.onDone?.();
  } catch (error) {
    cb.onError?.(error);
  }
}
