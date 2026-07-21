import type { Chunk, DocumentMeta } from '@/shared/api/types';

export const MAX_DOCUMENT_SIZE = 50 * 1024 * 1024;
export const ACCEPTED_DOCUMENT_EXTENSIONS = [
  'pdf',
  'ppt',
  'pptx',
  'doc',
  'docx',
  'png',
  'jpg',
  'jpeg',
] as const;

export type DocumentStatusFilter = 'all' | 'done' | 'processing' | 'failed';

export interface DocumentStatusMeta {
  group: Exclude<DocumentStatusFilter, 'all'>;
  label: string;
  description: string;
}

export function getDocumentStatusMeta(status: string): DocumentStatusMeta {
  const normalized = status.toLowerCase();
  if (['done', 'completed', 'ready'].includes(normalized)) {
    return { group: 'done', label: '可阅读', description: '内容已经解析完成' };
  }
  if (['failed', 'error'].includes(normalized)) {
    return { group: 'failed', label: '解析失败', description: '需要重新上传或稍后重试' };
  }
  return { group: 'processing', label: '解析中', description: '正在提取文字和知识卡片' };
}

export function filterDocuments(
  documents: DocumentMeta[],
  query: string,
  status: DocumentStatusFilter,
): DocumentMeta[] {
  const keyword = query.trim().toLocaleLowerCase();
  return documents.filter((document) => {
    const matchesKeyword =
      !keyword ||
      document.filename.toLocaleLowerCase().includes(keyword) ||
      document.type.toLocaleLowerCase().includes(keyword);
    const matchesStatus =
      status === 'all' || getDocumentStatusMeta(document.status).group === status;
    return matchesKeyword && matchesStatus;
  });
}

export function validateDocumentFile(file: Pick<File, 'name' | 'size'>): string | null {
  const extension = file.name.split('.').pop()?.toLowerCase() ?? '';
  if (
    !ACCEPTED_DOCUMENT_EXTENSIONS.includes(
      extension as (typeof ACCEPTED_DOCUMENT_EXTENSIONS)[number],
    )
  ) {
    return '仅支持 PDF、PPT、Word 和常见图片格式';
  }
  if (file.size > MAX_DOCUMENT_SIZE) return '单个文件不能超过 50 MB';
  if (file.size === 0) return '不能上传空文件';
  return null;
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function readableChunk(chunk: Chunk): { title: string; body: string } {
  const lines = chunk.readable_md.split(/\r?\n/);
  const headingIndex = lines.findIndex((line) => /^#{1,6}\s+/.test(line.trim()));
  const heading = headingIndex >= 0 ? lines[headingIndex].replace(/^#{1,6}\s+/, '').trim() : '';
  const body = lines
    .filter((_, index) => index !== headingIndex)
    .join('\n')
    .trim();
  return { title: heading || chunk.summary, body: body || chunk.summary };
}

export const CHUNK_KIND_LABELS: Record<string, string> = {
  concept: '知识点',
  example: '例题',
  exam_question: '考点',
  chapter: '章节',
};

export const TASK_STAGE_LABELS: Record<string, string> = {
  queued: '等待处理',
  upload: '正在上传',
  ocr: '识别页面文字',
  chunking: '生成知识卡片',
  done: '解析完成',
};
