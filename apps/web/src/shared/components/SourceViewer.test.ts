import { describe, expect, it } from 'vitest';

import { clampSourcePage, clampSourceZoom, normalizeSourceBbox } from './sourceViewerUtils';

describe('SourceViewer helpers', () => {
  it('将页码约束在文档范围内', () => {
    expect(clampSourcePage(-3, 10)).toBe(1);
    expect(clampSourcePage(4.7, 10)).toBe(5);
    expect(clampSourcePage(99, 10)).toBe(10);
  });

  it('将缩放比例约束为 50% 到 200%', () => {
    expect(clampSourceZoom(25)).toBe(50);
    expect(clampSourceZoom(125)).toBe(125);
    expect(clampSourceZoom(300)).toBe(200);
  });

  it('修正越界和颠倒的引用坐标', () => {
    expect(normalizeSourceBbox([0.8, 1.2, -0.1, 0.25])).toEqual([0, 0.25, 0.8, 1]);
  });

  it('拒绝无效或零面积引用坐标', () => {
    expect(normalizeSourceBbox([0.2, 0.2, 0.2, 0.8])).toBeNull();
    expect(normalizeSourceBbox([0.2, Number.NaN, 0.8, 0.9])).toBeNull();
    expect(normalizeSourceBbox([0.2, 0.3, 0.8])).toBeNull();
  });
});
