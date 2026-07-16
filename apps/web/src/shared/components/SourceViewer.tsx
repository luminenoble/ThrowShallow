import { Modal } from 'antd';

import { API_BASE } from '@/shared/api/client';

export interface SourceViewerProps {
  docId: string;
  page: number;
  /** 页面归一化坐标 [x0,y0,x1,y1]，缺省为整页 */
  bbox?: number[] | null;
  /** 可选：直接给出 page 资源 id 以拉取渲染图（PPT/图片路径） */
  pageId?: string;
  onClose: () => void;
}

/**
 * 源文件回跳查看器（M0 占位）：渲染「第 N 页」+ bbox 高亮框占位。
 * 正式版接 pdf.js 渲染并按 bbox 叠加高亮层（见 module-ui）。
 */
export function SourceViewer({ docId, page, bbox, pageId, onClose }: SourceViewerProps) {
  const box = bbox ?? null;
  return (
    <Modal open title={`源文件 · 第 ${page} 页`} footer={null} onCancel={onClose} width={720}>
      <div
        style={{
          position: 'relative',
          height: 420,
          background: '#fafafa',
          border: '1px solid #eee',
          borderRadius: 6,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          color: '#999',
        }}
      >
        {pageId ? (
          <img
            src={`${API_BASE}/pages/${pageId}/render`}
            alt={`第 ${page} 页`}
            style={{ maxHeight: '100%', maxWidth: '100%' }}
          />
        ) : (
          <span>文档 {docId.slice(0, 8)} · 第 {page} 页（pdf.js 渲染占位）</span>
        )}
        {box && (
          <div
            style={{
              position: 'absolute',
              left: `${box[0] * 100}%`,
              top: `${box[1] * 100}%`,
              width: `${(box[2] - box[0]) * 100}%`,
              height: `${(box[3] - box[1]) * 100}%`,
              border: '2px solid #1677ff',
              background: 'rgba(22,119,255,0.12)',
              borderRadius: 4,
            }}
          />
        )}
      </div>
    </Modal>
  );
}
