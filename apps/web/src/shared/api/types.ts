// 前端 API 类型（M0 手写；Phase 7 后可切换为 @reviewagent/contracts 生成类型）。

export interface ApiUser {
  id: string;
  email: string;
  display_name: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: ApiUser;
}

export interface Kb {
  id: string;
  name: string;
  description?: string | null;
  owner_id: string;
  role?: string | null;
}

export interface Member {
  user_id: string;
  email: string;
  display_name: string;
  role: string;
}

export interface Invite {
  id: string;
  kb_id: string;
  role: string;
  token: string;
  join_url: string;
  expires_at: string;
}

export interface SourceAnchor {
  doc_id: string;
  page_no: number;
  bbox?: number[] | null;
  quote?: string | null;
}

export interface Chunk {
  id: string;
  kb_id: string;
  doc_id: string | null;
  readable_md: string;
  summary: string;
  anchors: SourceAnchor[];
  image_refs: string[];
  kind: string;
  token_len: number;
}

export interface MapNode {
  id: string;
  kb_id: string;
  version: number;
  title: string;
  summary_md: string;
  node_type: string;
  chunk_refs: string[];
  image_refs: string[];
  meta: Record<string, unknown>;
}

export interface MapEdge {
  id: string;
  src: string;
  dst: string;
  relation: string;
}

export interface MapGraph {
  nodes: MapNode[];
  edges: MapEdge[];
}

export interface QaThread {
  id: string;
  kb_id: string;
  title: string;
  created_by: string;
  created_by_display_name?: string | null;
  forked_from_thread_id?: string | null;
}

export interface Citation {
  node_id: string;
  anchors: SourceAnchor[];
}

export interface QaMessage {
  id: string;
  thread_id: string;
  role: string;
  content_md: string;
  citations: Citation[];
  adopted_node_id?: string | null;
  request_id?: string | null;
  generation_status?: string;
  snapshot_of_message_id?: string | null;
}

export interface DocumentMeta {
  id: string;
  kb_id: string;
  filename: string;
  type: string;
  status: string;
  page_count: number;
}

export interface DocumentPage {
  id: string;
  doc_id: string;
  kb_id: string;
  page_no: number;
  ocr_text?: string | null;
  render_key?: string | null;
}

export interface DocumentDetail extends DocumentMeta {
  pages: DocumentPage[];
}

export interface TaskStatus {
  status: 'queued' | 'running' | 'done' | 'failed';
  progress: number;
  stage?: string | null;
  result_ref?: Record<string, unknown> | null;
  error?: string | null;
}

export interface SyncEventItem {
  cursor: number;
  kb_id: string;
  actor_id?: string | null;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  size: number;
}

export interface ApiErrorBody {
  error: { code: string; message: string; detail?: unknown };
}
