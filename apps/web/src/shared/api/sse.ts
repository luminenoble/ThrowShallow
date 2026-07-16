import { API_BASE } from './client';

export interface SseCallbacks {
  onEvent: (event: string, data: unknown) => void;
  onError?: (err: unknown) => void;
  onDone?: () => void;
}

/** POST 一个请求并按 SSE 帧（event:/data:）解析回调，用于 /qa/ask 流式回答。 */
export async function postSse(
  path: string,
  body: unknown,
  token: string | null | undefined,
  cb: SseCallbacks,
): Promise<void> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(body),
  });
  if (!res.body) {
    cb.onError?.(new Error('无响应流'));
    return;
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split('\n\n');
      buffer = frames.pop() ?? '';
      for (const frame of frames) {
        let event = 'message';
        let dataRaw = '';
        for (const line of frame.split('\n')) {
          if (line.startsWith('event:')) event = line.slice(6).trim();
          else if (line.startsWith('data:')) dataRaw += line.slice(5).trim();
        }
        if (dataRaw) {
          cb.onEvent(event, JSON.parse(dataRaw));
        }
      }
    }
    cb.onDone?.();
  } catch (err) {
    cb.onError?.(err);
  }
}
