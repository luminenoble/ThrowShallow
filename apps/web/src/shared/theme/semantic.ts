// 语义色：五种 node_type、角色徽章、任务状态——供 MAP 画布 / QA 胶囊 / 状态条统一取用。

export const NODE_TYPE_COLORS: Record<string, string> = {
  chapter: '#2f54eb',
  concept: '#1677ff',
  example: '#13c2c2',
  exam: '#fa8c16',
  qa: '#722ed1',
};

export const NODE_TYPE_LABELS: Record<string, string> = {
  chapter: '章节',
  concept: '知识点',
  example: '例题',
  exam: '往年题',
  qa: '问答沉淀',
};

export const ROLE_COLORS: Record<string, string> = {
  owner: '#fa8c16',
  editor: '#1677ff',
  viewer: '#8c8c8c',
};

export const ROLE_LABELS: Record<string, string> = {
  owner: 'Owner',
  editor: 'Editor',
  viewer: 'Viewer',
};

export const TASK_STATUS_COLORS: Record<string, string> = {
  queued: '#8c8c8c',
  running: '#1677ff',
  done: '#52c41a',
  failed: '#ff4d4f',
};
