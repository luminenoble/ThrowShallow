import { describe, expect, it, vi } from 'vitest';

import { parseSseBuffer, postSse, SseStreamError } from './sse';

describe('parseSseBuffer', () => {
  it('解析多个完整事件并保留未完成帧', () => {
    const parsed = parseSseBuffer(
      'event: meta\r\ndata: {"thread_id":"t1"}\r\n\r\n' +
        'event: delta\ndata: {"text":"回答"}\n\n' +
        'event: citations\ndata: {"citations"',
    );

    expect(parsed.events).toEqual([
      { event: 'meta', data: { thread_id: 't1' } },
      { event: 'delta', data: { text: '回答' } },
    ]);
    expect(parsed.remainder).toContain('event: citations');
  });

  it('没有 event 字段时使用 message 事件', () => {
    expect(parseSseBuffer('data: {"ok":true}\n\n').events).toEqual([
      { event: 'message', data: { ok: true } },
    ]);
  });

  it('连接在 done 前关闭时保留 delta 并报告可重试中断', async () => {
    const encoder = new TextEncoder();
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        new Response(
          new ReadableStream({
            start(controller) {
              controller.enqueue(encoder.encode('event: delta\ndata: {"text":"残片"}\n\n'));
              controller.close();
            },
          }),
          { status: 200 },
        ),
      ),
    );
    const events: string[] = [];
    let receivedError: unknown;
    let completed = false;
    await postSse(
      '/ask',
      {},
      null,
      {
        onEvent: (event) => events.push(event),
        onDone: () => {
          completed = true;
        },
        onError: (error) => {
          receivedError = error;
        },
      },
    );
    expect(events).toEqual(['delta']);
    expect(completed).toBe(false);
    expect(receivedError).toBeInstanceOf(SseStreamError);
    expect((receivedError as SseStreamError).code).toBe('QA_STREAM_INTERRUPTED');
  });
});
