// 语义色：五种 node_type、角色徽章、任务状态——供 MAP 画布 / QA 胶囊 / 状态条统一取用。

export const NODE_TYPE_COLORS: Record<string, string> = {
  chapter: '#465fd8',
  concept: '#2f80ed',
  example: '#0f9f8f',
  exam: '#f59e0b',
  qa: '#8b5cf6',
};

export const NODE_TYPE_LABELS: Record<string, string> = {
  chapter: '章节',
  concept: '知识点',
  example: '例题',
  exam: '往年题',
  qa: '问答沉淀',
};

export const ROLE_COLORS: Record<string, string> = {
  owner: '#f59e0b',
  editor: '#465fd8',
  viewer: '#7c879b',
};

export const ROLE_LABELS: Record<string, string> = {
  owner: 'Owner',
  editor: 'Editor',
  viewer: 'Viewer',
};

export const TASK_STATUS_COLORS: Record<string, string> = {
  queued: '#7c879b',
  running: '#2f80ed',
  done: '#0f9f8f',
  failed: '#e5484d',
};
