import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApiError, ApiNetworkError, apiFetch } from './client';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('ApiError', () => {
  it('从统一错误体解析 code/message', () => {
    const e = new ApiError(403, { error: { code: 'KB_FORBIDDEN', message: '无权访问' } });
    expect(e.status).toBe(403);
    expect(e.code).toBe('KB_FORBIDDEN');
    expect(e.message).toBe('无权访问');
  });

  it('缺省错误体时回退默认值', () => {
    const e = new ApiError(500, undefined);
    expect(e.code).toBe('UNKNOWN');
  });
});

describe('apiFetch', () => {
  it('将网络连接异常转换为统一错误', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')));

    await expect(apiFetch('/kbs')).rejects.toMatchObject({
      name: 'ApiNetworkError',
      code: 'NETWORK_ERROR',
    });
    await expect(apiFetch('/kbs')).rejects.toBeInstanceOf(ApiNetworkError);
  });

  it('保留服务端统一错误体', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            error: { code: 'INTERNAL_ERROR', message: '服务开小差了', detail: {} },
          }),
          { status: 500, headers: { 'Content-Type': 'application/json' } },
        ),
      ),
    );

    const request = apiFetch('/kbs');
    await expect(request).rejects.toBeInstanceOf(ApiError);
    await expect(request).rejects.toMatchObject({ status: 500, code: 'INTERNAL_ERROR' });
  });

  it('拒绝无法解析的响应', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(new Response('<html>error</html>', { status: 502 })),
    );

    await expect(apiFetch('/kbs')).rejects.toMatchObject({
      status: 502,
      code: 'INVALID_RESPONSE',
    });
  });
});
