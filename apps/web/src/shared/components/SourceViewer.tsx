import {
  FileSearchOutlined,
  FileTextOutlined,
  FullscreenOutlined,
  LeftOutlined,
  ReloadOutlined,
  RightOutlined,
  ZoomInOutlined,
  ZoomOutOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { Button, InputNumber, Modal, Result, Spin, Tag, Tooltip, Typography } from 'antd';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';

import type { DocumentDetail } from '@/shared/api/types';
import { useApiClient } from '@/shared/hooks';

import {
  MAX_SOURCE_ZOOM,
  MIN_SOURCE_ZOOM,
  SOURCE_ZOOM_STEP,
  clampSourcePage,
  clampSourceZoom,
  normalizeSourceBbox,
} from './sourceViewerUtils';

export interface SourceViewerProps {
  docId: string;
  page: number;
  /** 页面归一化坐标 [x0,y0,x1,y1]，缺省为整页。 */
  bbox?: number[] | null;
  /** 可选：直接给出 page 资源 id，兼容只掌握页面资源的调用方。 */
  pageId?: string;
  onPageChange?: (page: number) => void;
  onClose: () => void;
}

export function SourceViewer({
  docId,
  page,
  bbox,
  pageId,
  onPageChange,
  onClose,
}: SourceViewerProps) {
  const client = useApiClient();
  const navigate = useNavigate();
  const [currentPage, setCurrentPage] = useState(() => clampSourcePage(page, Math.max(page, 1)));
  const [zoom, setZoom] = useState(100);
  const [fitToWindow, setFitToWindow] = useState(true);
  const [imageUrl, setImageUrl] = useState<string | null>(null);

  const documentQuery = useQuery({
    queryKey: ['document', docId],
    queryFn: () => client.request<DocumentDetail>(`/documents/${docId}`),
    staleTime: 5 * 60 * 1000,
  });

  const knownPageCount = Math.max(
    documentQuery.data?.page_count ?? 0,
    documentQuery.data?.pages.length ?? 0,
  );
  const totalPages = knownPageCount > 0 ? knownPageCount : Math.max(page, 1);
  const currentPageMeta = documentQuery.data?.pages.find((item) => item.page_no === currentPage);
  const resolvedPageId = currentPageMeta?.id ?? pageId;

  const renderQuery = useQuery({
    queryKey: ['page-render', resolvedPageId],
    enabled: Boolean(resolvedPageId),
    queryFn: () => client.blob(`/pages/${resolvedPageId}/render`),
    staleTime: 5 * 60 * 1000,
    retry: 1,
  });

  useEffect(() => {
    const nextPage = clampSourcePage(page, totalPages);
    setCurrentPage(nextPage);
    if (nextPage !== page) onPageChange?.(nextPage);
  }, [onPageChange, page, totalPages]);

  useEffect(() => {
    if (!renderQuery.data) {
      setImageUrl(null);
      return;
    }

    const nextUrl = URL.createObjectURL(renderQuery.data);
    setImageUrl(nextUrl);
    return () => URL.revokeObjectURL(nextUrl);
  }, [renderQuery.data]);

  const changePage = useCallback(
    (nextPage: number) => {
      const normalizedPage = clampSourcePage(nextPage, totalPages);
      setCurrentPage(normalizedPage);
      if (normalizedPage !== currentPage) onPageChange?.(normalizedPage);
    },
    [currentPage, onPageChange, totalPages],
  );

  const changeZoom = useCallback(
    (delta: number) => {
      setFitToWindow(false);
      setZoom((currentZoom) => clampSourceZoom((fitToWindow ? 100 : currentZoom) + delta));
    },
    [fitToWindow],
  );

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (
        target?.isContentEditable ||
        target?.tagName === 'INPUT' ||
        target?.tagName === 'TEXTAREA' ||
        target?.tagName === 'SELECT'
      ) {
        return;
      }

      if (event.key === 'ArrowLeft') changePage(currentPage - 1);
      else if (event.key === 'ArrowRight') changePage(currentPage + 1);
      else if (event.key === '+' || event.key === '=') changeZoom(SOURCE_ZOOM_STEP);
      else if (event.key === '-') changeZoom(-SOURCE_ZOOM_STEP);
      else if (event.key === '0') setFitToWindow(true);
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [changePage, changeZoom, currentPage]);

  const sourceBox = useMemo(
    () => (currentPage === clampSourcePage(page, totalPages) ? normalizeSourceBbox(bbox) : null),
    [bbox, currentPage, page, totalPages],
  );
  const filename = documentQuery.data?.filename ?? `文档 ${docId.slice(0, 8)}`;
  const pageType = documentQuery.data?.type?.toUpperCase() ?? 'SOURCE';
  const canRender = Boolean(resolvedPageId);

  const openDocumentsPage = () => {
    const kbId = documentQuery.data?.kb_id;
    if (!kbId) return;
    onClose();
    navigate(`/kb/${kbId}/documents`);
  };

  return (
    <Modal
      open
      footer={null}
      onCancel={onClose}
      width="min(1120px, calc(100vw - 24px))"
      className="ra-source-viewer-modal"
      styles={{ body: { padding: 0 } }}
      title={
        <div className="ra-source-viewer-title">
          <span className="ra-source-viewer-title-icon">
            <FileTextOutlined />
          </span>
          <span className="ra-source-viewer-title-copy">
            <Typography.Text strong ellipsis title={filename}>
              {filename}
            </Typography.Text>
            <Typography.Text type="secondary">原文溯源 · {pageType}</Typography.Text>
          </span>
        </div>
      }
    >
      <div className="ra-source-viewer">
        <div className="ra-source-viewer-toolbar" role="toolbar" aria-label="原文查看工具栏">
          <div className="ra-source-page-tools">
            <Tooltip title="上一页（←）">
              <Button
                aria-label="上一页"
                icon={<LeftOutlined />}
                disabled={currentPage <= 1}
                onClick={() => changePage(currentPage - 1)}
              />
            </Tooltip>
            <span className="ra-source-page-control">
              <InputNumber
                aria-label="当前页码"
                min={1}
                max={totalPages}
                precision={0}
                controls={false}
                value={currentPage}
                onChange={(value) => typeof value === 'number' && changePage(value)}
              />
              <Typography.Text type="secondary">/ {totalPages}</Typography.Text>
            </span>
            <Tooltip title="下一页（→）">
              <Button
                aria-label="下一页"
                icon={<RightOutlined />}
                disabled={currentPage >= totalPages}
                onClick={() => changePage(currentPage + 1)}
              />
            </Tooltip>
          </div>

          <div className="ra-source-zoom-tools">
            <Tooltip title="缩小（-）">
              <Button
                aria-label="缩小"
                icon={<ZoomOutOutlined />}
                disabled={!fitToWindow && zoom <= MIN_SOURCE_ZOOM}
                onClick={() => changeZoom(-SOURCE_ZOOM_STEP)}
              />
            </Tooltip>
            <Typography.Text className="ra-source-zoom-label">
              {fitToWindow ? '适应' : `${zoom}%`}
            </Typography.Text>
            <Tooltip title="放大（+）">
              <Button
                aria-label="放大"
                icon={<ZoomInOutlined />}
                disabled={!fitToWindow && zoom >= MAX_SOURCE_ZOOM}
                onClick={() => changeZoom(SOURCE_ZOOM_STEP)}
              />
            </Tooltip>
            <Tooltip title="适应窗口（0）">
              <Button
                aria-label="适应窗口"
                type={fitToWindow ? 'primary' : 'default'}
                ghost={fitToWindow}
                icon={<FullscreenOutlined />}
                onClick={() => setFitToWindow(true)}
              />
            </Tooltip>
          </div>

          <Button
            className="ra-source-library-link"
            icon={<FileSearchOutlined />}
            disabled={!documentQuery.data?.kb_id}
            onClick={openDocumentsPage}
          >
            在资料页查看
          </Button>
        </div>

        <div className="ra-source-viewer-viewport" aria-live="polite">
          {documentQuery.isPending && !pageId ? (
            <div className="ra-source-viewer-state">
              <Spin size="large" />
              <Typography.Text type="secondary">正在读取文档信息…</Typography.Text>
            </div>
          ) : documentQuery.isError && !pageId ? (
            <Result
              status="warning"
              title="文档信息加载失败"
              subTitle="请检查网络连接或稍后再试。"
              extra={
                <Button icon={<ReloadOutlined />} onClick={() => documentQuery.refetch()}>
                  重新加载
                </Button>
              }
            />
          ) : !canRender ? (
            <Result
              status="info"
              title="这一页暂时没有预览"
              subTitle="页面可能仍在解析中，请稍后重新加载。"
              extra={
                <Button icon={<ReloadOutlined />} onClick={() => documentQuery.refetch()}>
                  刷新页面信息
                </Button>
              }
            />
          ) : renderQuery.isError ? (
            <Result
              status="warning"
              title="页面预览加载失败"
              subTitle="原文没有丢失，可以重新请求这一页。"
              extra={
                <Button icon={<ReloadOutlined />} onClick={() => renderQuery.refetch()}>
                  重试
                </Button>
              }
            />
          ) : renderQuery.isPending || !imageUrl ? (
            <div className="ra-source-viewer-state">
              <Spin size="large" />
              <Typography.Text type="secondary">正在渲染第 {currentPage} 页…</Typography.Text>
            </div>
          ) : (
            <div
              className="ra-source-page-shell"
              style={{ width: fitToWindow ? 'min(100%, 860px)' : `${zoom}%` }}
            >
              <img
                className="ra-source-page-image"
                src={imageUrl}
                alt={`${filename} 第 ${currentPage} 页`}
                draggable={false}
              />
              <div
                className={sourceBox ? 'ra-source-highlight' : 'ra-source-highlight is-whole-page'}
                aria-label={sourceBox ? '引用内容高亮区域' : '整页引用区域'}
                style={
                  sourceBox
                    ? {
                        left: `${sourceBox[0] * 100}%`,
                        top: `${sourceBox[1] * 100}%`,
                        width: `${(sourceBox[2] - sourceBox[0]) * 100}%`,
                        height: `${(sourceBox[3] - sourceBox[1]) * 100}%`,
                      }
                    : undefined
                }
              />
            </div>
          )}
        </div>

        <div className="ra-source-viewer-footer">
          <span>
            <span className="ra-source-reference-dot" />
            {sourceBox ? '绿色区域为知识引用位置' : '当前引用对应整页内容'}
          </span>
          <Tag bordered={false}>第 {currentPage} 页</Tag>
        </div>
      </div>
    </Modal>
  );
}
