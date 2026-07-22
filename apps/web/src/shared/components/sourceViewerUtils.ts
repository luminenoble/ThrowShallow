export const MIN_SOURCE_ZOOM = 50;
export const MAX_SOURCE_ZOOM = 200;
export const SOURCE_ZOOM_STEP = 25;

export type NormalizedBbox = [number, number, number, number];

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

export function clampSourcePage(page: number, totalPages: number): number {
  const safeTotal = Number.isFinite(totalPages) ? Math.max(1, Math.floor(totalPages)) : 1;
  const safePage = Number.isFinite(page) ? Math.round(page) : 1;
  return clamp(safePage, 1, safeTotal);
}

export function clampSourceZoom(zoom: number): number {
  const safeZoom = Number.isFinite(zoom) ? Math.round(zoom) : 100;
  return clamp(safeZoom, MIN_SOURCE_ZOOM, MAX_SOURCE_ZOOM);
}

/** 将接口传入的坐标修正到 0–1，并兼容起止坐标颠倒的情况。 */
export function normalizeSourceBbox(bbox?: number[] | null): NormalizedBbox | null {
  if (!bbox || bbox.length !== 4 || bbox.some((value) => !Number.isFinite(value))) return null;

  const x0 = clamp(Math.min(bbox[0], bbox[2]), 0, 1);
  const y0 = clamp(Math.min(bbox[1], bbox[3]), 0, 1);
  const x1 = clamp(Math.max(bbox[0], bbox[2]), 0, 1);
  const y1 = clamp(Math.max(bbox[1], bbox[3]), 0, 1);

  if (x1 <= x0 || y1 <= y0) return null;
  return [x0, y0, x1, y1];
}
