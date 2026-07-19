// 语义色：五种 node_type、角色徽章、任务状态——供 MAP 画布 / QA 胶囊 / 状态条统一取用。

export const NODE_TYPE_COLORS: Record<string, string> = {
  chapter: '#5b55d6',
  concept: '#4876c7',
  example: '#267a68',
  exam: '#b77718',
  qa: '#9857a8',
};

export const NODE_TYPE_SURFACES: Record<string, string> = {
  chapter: '#eeebff',
  concept: '#e7effd',
  example: '#dff3eb',
  exam: '#fff1c9',
  qa: '#f5e6f5',
};

export const NODE_TYPE_LABELS: Record<string, string> = {
  chapter: '章节',
  concept: '知识点',
  example: '例题',
  exam: '往年题',
  qa: '问答沉淀',
};

export const ROLE_COLORS: Record<string, string> = {
  owner: '#b77718',
  editor: '#5b55d6',
  viewer: '#6f716c',
};

export const ROLE_LABELS: Record<string, string> = {
  owner: 'Owner',
  editor: 'Editor',
  viewer: 'Viewer',
};

export const TASK_STATUS_COLORS: Record<string, string> = {
  queued: '#77736b',
  running: '#4876c7',
  done: '#267a68',
  failed: '#c64242',
};
