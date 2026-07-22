import {
  BookOutlined,
  CloseOutlined,
  DeleteOutlined,
  FileImageOutlined,
  FilePdfOutlined,
  FilePptOutlined,
  FileSearchOutlined,
  FileTextOutlined,
  FileWordOutlined,
  InboxOutlined,
  LinkOutlined,
  PictureOutlined,
  PlusOutlined,
  ReloadOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Alert,
  App as AntdApp,
  Button,
  Empty,
  Input,
  Modal,
  Progress,
  Select,
  Tag,
  Tooltip,
  Typography,
  Upload,
} from 'antd';
import type { ReactNode } from 'react';
import { useEffect, useMemo, useRef, useState } from 'react';

import { ApiError } from '@/shared/api/client';
import type { Chunk, DocumentMeta, Paginated, SourceAnchor, TaskStatus } from '@/shared/api/types';
import { EmptyState, ErrorState, LoadingState } from '@/shared/components';
import { useApiClient, useKbRole } from '@/shared/hooks';

import {
  CHUNK_KIND_LABELS,
  TASK_STAGE_LABELS,
  type DocumentStatusFilter,
  filterDocuments,
  formatFileSize,
  getDocumentStatusMeta,
  readableChunk,
  validateDocumentFile,
} from './documentUtils';
import './DocumentsPanel.css';

export interface DocumentsPanelProps {
  kbId: string;
  onSourceJump?: (anchor: SourceAnchor) => void;
}

interface UploadJob {
  taskId: string;
  filename: string;
}

interface UploadTaskResponse {
  task_id: string;
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function documentIcon(document: Pick<DocumentMeta, 'filename' | 'type'>): ReactNode {
  const type = `${document.type} ${document.filename.split('.').pop() ?? ''}`.toLowerCase();
  if (type.includes('pdf')) return <FilePdfOutlined />;
  if (type.includes('ppt')) return <FilePptOutlined />;
  if (type.includes('doc')) return <FileWordOutlined />;
  if (/png|jpe?g|image/.test(type)) return <FileImageOutlined />;
  return <FileTextOutlined />;
}

function UploadProgressItem({
  job,
  onSettled,
  onDismiss,
}: {
  job: UploadJob;
  onSettled: (job: UploadJob, status: TaskStatus['status']) => void;
  onDismiss: (taskId: string) => void;
}) {
  const client = useApiClient();
  const notified = useRef(false);
  const task = useQuery({
    queryKey: ['task', job.taskId],
    queryFn: () => client.request<TaskStatus>(`/tasks/${job.taskId}`),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === 'done' || status === 'failed' ? false : 900;
    },
  });
  const status = task.data?.status ?? 'queued';
  const progress = Math.round((task.data?.progress ?? 0) * 100);
  const stage = TASK_STAGE_LABELS[task.data?.stage ?? status] ?? '正在解析';

  useEffect(() => {
    if (!notified.current && (status === 'done' || status === 'failed')) {
      notified.current = true;
      onSettled(job, status);
    }
  }, [job, onSettled, status]);

  return (
    <div className={`ra-upload-job is-${status}`}>
      <span className="ra-upload-job-icon">
        {status === 'done' ? <BookOutlined /> : <FileTextOutlined />}
      </span>
      <div className="ra-upload-job-main">
        <div className="ra-upload-job-copy">
          <Typography.Text strong ellipsis title={job.filename}>
            {job.filename}
          </Typography.Text>
          <Typography.Text type="secondary">
            {task.isError ? '进度读取失败' : stage}
          </Typography.Text>
        </div>
        <Progress
          percent={task.isError ? 0 : progress}
          size="small"
          showInfo={false}
          status={
            status === 'failed' || task.isError
              ? 'exception'
              : status === 'done'
                ? 'success'
                : 'active'
          }
        />
      </div>
      <Tag bordered={false}>{task.isError ? '异常' : `${progress}%`}</Tag>
      {(status === 'done' || status === 'failed' || task.isError) && (
        <Button
          type="text"
          aria-label={`关闭 ${job.filename} 上传状态`}
          icon={<CloseOutlined />}
          onClick={() => onDismiss(job.taskId)}
        />
      )}
    </div>
  );
}

function DocumentListItem({
  document,
  active,
  onClick,
}: {
  document: DocumentMeta;
  active: boolean;
  onClick: () => void;
}) {
  const status = getDocumentStatusMeta(document.status);
  return (
    <button
      type="button"
      className={`ra-document-item${active ? ' is-active' : ''}`}
      onClick={onClick}
    >
      <span className={`ra-document-icon is-${status.group}`}>{documentIcon(document)}</span>
      <span className="ra-document-item-copy">
        <Typography.Text strong ellipsis title={document.filename}>
          {document.filename}
        </Typography.Text>
        <span>
          <Tag bordered={false} className={`ra-document-status is-${status.group}`}>
            {status.label}
          </Tag>
          <Typography.Text type="secondary">
            {document.page_count > 0 ? `${document.page_count} 页` : '等待页数'}
          </Typography.Text>
        </span>
      </span>
    </button>
  );
}

export function DocumentsPanel({ kbId, onSourceJump }: DocumentsPanelProps) {
  const client = useApiClient();
  const queryClient = useQueryClient();
  const { message, modal } = AntdApp.useApp();
  const { can, loading: roleLoading } = useKbRole(kbId);
  const [docId, setDocId] = useState<string | undefined>();
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<DocumentStatusFilter>('all');
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadJobs, setUploadJobs] = useState<UploadJob[]>([]);

  const docs = useQuery({
    queryKey: ['documents', kbId],
    queryFn: () => client.request<Paginated<DocumentMeta>>(`/kbs/${kbId}/documents`),
  });
  const documents = useMemo(() => docs.data?.items ?? [], [docs.data?.items]);
  const filteredDocuments = useMemo(
    () => filterDocuments(documents, query, statusFilter),
    [documents, query, statusFilter],
  );
  const activeDocument =
    filteredDocuments.find((document) => document.id === docId) ?? filteredDocuments[0];

  const chunks = useQuery({
    queryKey: ['chunks', activeDocument?.id],
    enabled: Boolean(
      activeDocument?.id && getDocumentStatusMeta(activeDocument.status).group === 'done',
    ),
    queryFn: () => client.request<Paginated<Chunk>>(`/documents/${activeDocument?.id}/chunks`),
  });

  const uploadDocument = useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append('file', file);
      return client.request<UploadTaskResponse>(`/kbs/${kbId}/documents`, {
        method: 'POST',
        body: formData,
      });
    },
    onSuccess: (response, file) => {
      setUploadJobs((current) => [
        { taskId: response.task_id, filename: file.name },
        ...current.filter((job) => job.taskId !== response.task_id),
      ]);
      setUploadFile(null);
      setUploadOpen(false);
      message.success('资料已上传，正在解析内容');
    },
    onError: (error) => message.error(errorMessage(error, '资料上传失败')),
  });

  const deleteDocument = useMutation({
    mutationFn: (document: DocumentMeta) =>
      client.request<void>(`/documents/${document.id}`, { method: 'DELETE' }),
    onSuccess: (_data, document) => {
      setDocId(undefined);
      queryClient.removeQueries({ queryKey: ['chunks', document.id] });
      void queryClient.invalidateQueries({ queryKey: ['documents', kbId] });
      message.success('资料已删除');
    },
    onError: (error) => message.error(errorMessage(error, '资料删除失败')),
  });

  const handleUploadSettled = (job: UploadJob, status: TaskStatus['status']) => {
    if (status === 'done') {
      void queryClient.invalidateQueries({ queryKey: ['documents', kbId] });
      message.success(`${job.filename} 已解析完成`);
    } else {
      message.error(`${job.filename} 解析失败，请重新上传`);
    }
  };

  const confirmDelete = (document: DocumentMeta) => {
    modal.confirm({
      title: '删除这份资料？',
      content: `“${document.filename}”的解析内容和引用入口将同时移除，此操作不可撤销。`,
      okText: '确认删除',
      okButtonProps: { danger: true },
      cancelText: '取消',
      onOk: () => deleteDocument.mutateAsync(document),
    });
  };

  const selectUploadFile = (file: File) => {
    const validationError = validateDocumentFile(file);
    if (validationError) {
      message.error(validationError);
      return Upload.LIST_IGNORE;
    }
    setUploadFile(file);
    return Upload.LIST_IGNORE;
  };

  const documentCount = documents.length;
  const readyCount = documents.filter(
    (document) => getDocumentStatusMeta(document.status).group === 'done',
  ).length;
  const totalPages = documents.reduce((sum, document) => sum + document.page_count, 0);
  const activeStatus = activeDocument ? getDocumentStatusMeta(activeDocument.status) : null;

  return (
    <div className="ra-documents-page">
      <header className="ra-documents-hero">
        <div>
          <span className="ra-eyebrow">SOURCE LIBRARY</span>
          <Typography.Title level={2}>资料管理</Typography.Title>
          <Typography.Paragraph>
            上传课程资料，自动生成可阅读知识卡片，并随时回到原文核验。
          </Typography.Paragraph>
        </div>
        <div className="ra-documents-hero-actions">
          <div className="ra-document-metrics" aria-label="资料统计">
            <span>
              <strong>{documentCount}</strong>
              <small>份资料</small>
            </span>
            <span>
              <strong>{readyCount}</strong>
              <small>可阅读</small>
            </span>
            <span>
              <strong>{totalPages}</strong>
              <small>累计页数</small>
            </span>
          </div>
          <Tooltip title={!roleLoading && !can('editor') ? 'Viewer 仅可查看资料' : undefined}>
            <Button
              type="primary"
              className="ra-ink-button"
              icon={<PlusOutlined />}
              disabled={roleLoading || !can('editor')}
              onClick={() => setUploadOpen(true)}
            >
              上传资料
            </Button>
          </Tooltip>
        </div>
      </header>

      {!roleLoading && !can('editor') && (
        <Alert
          className="ra-documents-permission"
          type="info"
          showIcon
          message="当前为只读权限"
          description="你可以阅读资料和查看原文，上传与删除需要 Editor 或 Owner 权限。"
        />
      )}

      {uploadJobs.length > 0 && (
        <section className="ra-upload-jobs" aria-label="资料解析进度">
          {uploadJobs.map((job) => (
            <UploadProgressItem
              key={job.taskId}
              job={job}
              onSettled={handleUploadSettled}
              onDismiss={(taskId) =>
                setUploadJobs((current) => current.filter((item) => item.taskId !== taskId))
              }
            />
          ))}
        </section>
      )}

      <section className="ra-documents-toolbar" aria-label="资料筛选">
        <Input
          allowClear
          prefix={<SearchOutlined />}
          placeholder="搜索文件名或类型"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <Select<DocumentStatusFilter>
          aria-label="按解析状态筛选"
          value={statusFilter}
          onChange={setStatusFilter}
          options={[
            { value: 'all', label: '全部状态' },
            { value: 'done', label: '可阅读' },
            { value: 'processing', label: '解析中' },
            { value: 'failed', label: '解析失败' },
          ]}
        />
        <Button
          aria-label="刷新资料列表"
          icon={<ReloadOutlined />}
          loading={docs.isFetching}
          onClick={() => docs.refetch()}
        >
          刷新
        </Button>
      </section>

      <div className="ra-documents-workspace">
        <aside className="ra-document-sidebar" aria-label="资料列表">
          <div className="ra-document-sidebar-heading">
            <Typography.Text strong>全部资料</Typography.Text>
            <Typography.Text type="secondary">{filteredDocuments.length}</Typography.Text>
          </div>
          <div className="ra-document-list">
            {docs.isLoading ? (
              <LoadingState tip="正在读取资料…" />
            ) : docs.isError ? (
              <ErrorState message="资料列表加载失败" onRetry={() => docs.refetch()} />
            ) : filteredDocuments.length === 0 ? (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={documents.length === 0 ? '还没有上传资料' : '没有符合条件的资料'}
              />
            ) : (
              filteredDocuments.map((document) => (
                <DocumentListItem
                  key={document.id}
                  document={document}
                  active={document.id === activeDocument?.id}
                  onClick={() => setDocId(document.id)}
                />
              ))
            )}
          </div>
        </aside>

        <main className="ra-document-reader">
          {!activeDocument || !activeStatus ? (
            <div className="ra-document-empty-reader">
              <FileSearchOutlined />
              <Typography.Title level={4}>
                {documents.length === 0 ? '上传第一份课程资料' : '选择一份资料开始阅读'}
              </Typography.Title>
              <Typography.Paragraph type="secondary">
                {documents.length === 0
                  ? '系统会自动提取页面文字、知识点和原文引用。'
                  : '可以调整搜索条件，或从左侧资料列表选择文档。'}
              </Typography.Paragraph>
              {can('editor') && documents.length === 0 && (
                <Button type="primary" icon={<PlusOutlined />} onClick={() => setUploadOpen(true)}>
                  上传资料
                </Button>
              )}
            </div>
          ) : (
            <>
              <div className="ra-document-reader-header">
                <span className={`ra-document-reader-icon is-${activeStatus.group}`}>
                  {documentIcon(activeDocument)}
                </span>
                <div className="ra-document-reader-copy">
                  <div>
                    <Typography.Title level={3}>{activeDocument.filename}</Typography.Title>
                    <Tag bordered={false} className={`ra-document-status is-${activeStatus.group}`}>
                      {activeStatus.label}
                    </Tag>
                  </div>
                  <Typography.Text type="secondary">
                    {activeDocument.type.toUpperCase()} · {activeDocument.page_count || '—'} 页 ·{' '}
                    {activeStatus.description}
                  </Typography.Text>
                </div>
                {can('editor') && (
                  <Tooltip title="删除资料">
                    <Button
                      danger
                      type="text"
                      aria-label={`删除 ${activeDocument.filename}`}
                      icon={<DeleteOutlined />}
                      loading={deleteDocument.isPending}
                      onClick={() => confirmDelete(activeDocument)}
                    />
                  </Tooltip>
                )}
              </div>

              {activeStatus.group === 'processing' ? (
                <div className="ra-document-processing-state">
                  <span className="ra-processing-orbit">
                    <FileTextOutlined />
                  </span>
                  <Typography.Title level={4}>正在整理这份资料</Typography.Title>
                  <Typography.Paragraph type="secondary">
                    页面文字识别和知识卡片生成完成后，内容会自动出现在这里。
                  </Typography.Paragraph>
                  <Progress percent={58} showInfo={false} status="active" />
                </div>
              ) : activeStatus.group === 'failed' ? (
                <div className="ra-document-failed-state">
                  <Alert
                    type="error"
                    showIcon
                    message="资料解析失败"
                    description="文件可能损坏或格式暂不兼容。请删除后重新上传，或转换为 PDF 再试。"
                  />
                </div>
              ) : chunks.isLoading ? (
                <LoadingState tip="正在生成阅读卡片…" />
              ) : chunks.isError ? (
                <ErrorState message="知识卡片加载失败" onRetry={() => chunks.refetch()} />
              ) : !chunks.data?.items.length ? (
                <EmptyState description="这份资料暂时没有可阅读卡片" />
              ) : (
                <div className="ra-chunk-feed">
                  <div className="ra-chunk-feed-heading">
                    <div>
                      <span className="ra-eyebrow">READABLE NOTES</span>
                      <Typography.Text strong>可读内容</Typography.Text>
                    </div>
                    <Typography.Text type="secondary">{chunks.data.total} 张卡片</Typography.Text>
                  </div>
                  {chunks.data.items.map((chunk, index) => {
                    const content = readableChunk(chunk);
                    return (
                      <article key={chunk.id} className="ra-chunk-card">
                        <div className="ra-chunk-card-index">
                          {String(index + 1).padStart(2, '0')}
                        </div>
                        <div className="ra-chunk-card-content">
                          <div className="ra-chunk-card-title">
                            <div>
                              <Tag bordered={false} className={`is-${chunk.kind}`}>
                                {CHUNK_KIND_LABELS[chunk.kind] ?? '知识卡片'}
                              </Tag>
                              <Typography.Title level={4}>{content.title}</Typography.Title>
                            </div>
                            {chunk.image_refs.length > 0 && (
                              <span className="ra-chunk-image-count">
                                <PictureOutlined /> {chunk.image_refs.length} 张插图
                              </span>
                            )}
                          </div>
                          <Typography.Paragraph className="ra-chunk-body">
                            {content.body}
                          </Typography.Paragraph>
                          <div className="ra-chunk-sources">
                            <span className="ra-chunk-source-label">
                              <LinkOutlined /> 原文依据
                            </span>
                            {chunk.anchors.map((anchor, anchorIndex) => (
                              <Button
                                key={`${anchor.doc_id}-${anchor.page_no}-${anchorIndex}`}
                                type="text"
                                onClick={() => onSourceJump?.(anchor)}
                              >
                                <strong>第 {anchor.page_no} 页</strong>
                                <span>{anchor.quote || '查看对应原文'}</span>
                              </Button>
                            ))}
                          </div>
                        </div>
                      </article>
                    );
                  })}
                </div>
              )}
            </>
          )}
        </main>
      </div>

      <Modal
        open={uploadOpen}
        title="上传课程资料"
        okText="开始解析"
        cancelText="取消"
        okButtonProps={{ disabled: !uploadFile, loading: uploadDocument.isPending }}
        cancelButtonProps={{ disabled: uploadDocument.isPending }}
        maskClosable={!uploadDocument.isPending}
        onOk={() => uploadFile && uploadDocument.mutate(uploadFile)}
        onCancel={() => {
          if (uploadDocument.isPending) return;
          setUploadOpen(false);
          setUploadFile(null);
        }}
      >
        <Typography.Paragraph type="secondary">
          支持 PDF、PPT、Word、PNG 和 JPG，单个文件不超过 50 MB。
        </Typography.Paragraph>
        <Upload.Dragger
          accept=".pdf,.ppt,.pptx,.doc,.docx,.png,.jpg,.jpeg"
          maxCount={1}
          showUploadList={false}
          beforeUpload={selectUploadFile}
          disabled={uploadDocument.isPending}
        >
          <p className="ant-upload-drag-icon">
            <InboxOutlined />
          </p>
          <p className="ant-upload-text">拖拽文件到这里，或点击选择文件</p>
          <p className="ant-upload-hint">上传后系统会自动识别页面并生成知识卡片</p>
        </Upload.Dragger>
        {uploadFile && (
          <div className="ra-selected-upload">
            <span>{documentIcon({ filename: uploadFile.name, type: uploadFile.type })}</span>
            <div>
              <Typography.Text strong ellipsis title={uploadFile.name}>
                {uploadFile.name}
              </Typography.Text>
              <Typography.Text type="secondary">{formatFileSize(uploadFile.size)}</Typography.Text>
            </div>
            <Button
              type="text"
              aria-label="移除待上传文件"
              icon={<CloseOutlined />}
              onClick={() => setUploadFile(null)}
            />
          </div>
        )}
      </Modal>
    </div>
  );
}
