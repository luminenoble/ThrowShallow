import { describe, expect, it } from 'vitest';

import type { Chunk, DocumentMeta } from '@/shared/api/types';

import {
  filterDocuments,
  formatFileSize,
  getDocumentStatusMeta,
  readableChunk,
  validateDocumentFile,
} from './documentUtils';

const documents: DocumentMeta[] = [
  {
    id: '1',
    kb_id: 'kb',
    filename: '操作系统讲义.pdf',
    type: 'pdf',
    status: 'done',
    page_count: 10,
  },
  {
    id: '2',
    kb_id: 'kb',
    filename: '同步专题.pptx',
    type: 'pptx',
    status: 'processing',
    page_count: 20,
  },
  {
    id: '3',
    kb_id: 'kb',
    filename: '课堂扫描.jpg',
    type: 'image',
    status: 'failed',
    page_count: 0,
  },
];

describe('documentUtils', () => {
  it('同时按关键词和状态筛选资料', () => {
    expect(filterDocuments(documents, 'PPT', 'processing').map((item) => item.id)).toEqual(['2']);
    expect(filterDocuments(documents, '课堂', 'all').map((item) => item.id)).toEqual(['3']);
  });

  it('兼容不同的后端状态命名', () => {
    expect(getDocumentStatusMeta('completed').group).toBe('done');
    expect(getDocumentStatusMeta('running').group).toBe('processing');
    expect(getDocumentStatusMeta('error').group).toBe('failed');
  });

  it('校验上传格式、大小和空文件', () => {
    expect(validateDocumentFile({ name: 'notes.pdf', size: 1024 })).toBeNull();
    expect(validateDocumentFile({ name: 'virus.exe', size: 1024 })).toContain('仅支持');
    expect(validateDocumentFile({ name: 'large.pdf', size: 51 * 1024 * 1024 })).toContain('50 MB');
    expect(validateDocumentFile({ name: 'empty.pdf', size: 0 })).toContain('空文件');
  });

  it('输出易读的文件大小', () => {
    expect(formatFileSize(512)).toBe('512 B');
    expect(formatFileSize(1536)).toBe('1.5 KB');
    expect(formatFileSize(2 * 1024 * 1024)).toBe('2.0 MB');
  });

  it('从 Markdown 内容提取卡片标题与正文', () => {
    const chunk = {
      summary: '进程概念摘要',
      readable_md: '## 进程的概念\n\n进程是正在执行的程序。',
    } as Chunk;
    expect(readableChunk(chunk)).toEqual({
      title: '进程的概念',
      body: '进程是正在执行的程序。',
    });
  });
});
