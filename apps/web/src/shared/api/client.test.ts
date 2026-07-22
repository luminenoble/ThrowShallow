import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApiError, ApiNetworkError, apiFetch, apiFetchBlob } from './client';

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

describe('apiFetchBlob', () => {
  it('携带登录凭证并返回二进制资源', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(new Blob(['page-image'], { type: 'image/png' }), {
        status: 200,
        headers: { 'Content-Type': 'image/png' },
      }),
    );
    vi.stubGlobal('fetch', fetchMock);

    const blob = await apiFetchBlob('/pages/page-1/render', { token: 'demo-token' });

    expect(await blob.text()).toBe('page-image');
    expect(fetchMock).toHaveBeenCalledOnce();
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer demo-token');
  });

  it('保留二进制接口的统一错误体', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValue(
          HttpResponseJson({ error: { code: 'PAGE_NOT_FOUND', message: '页面不存在' } }, 404),
        ),
    );

    await expect(apiFetchBlob('/pages/missing/render')).rejects.toMatchObject({
      status: 404,
      code: 'PAGE_NOT_FOUND',
    });
  });
});

function HttpResponseJson(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}
