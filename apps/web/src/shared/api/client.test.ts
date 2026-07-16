import { describe, expect, it } from 'vitest';

import { ApiError } from './client';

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
