import { http, HttpResponse } from 'msw';

import { fixtures } from './fixtures';

const BASE = '/api/v1';

interface UserRec {
  id: string;
  email: string;
  display_name: string;
  password: string;
}

const users = new Map<string, UserRec>();
(fixtures.kb.users as any[]).forEach((u) => users.set(u.email, { ...u }));

const kbs = new Map<string, any>();
kbs.set(fixtures.kb.kb.id, { ...fixtures.kb.kb });

const members: { kb_id: string; user_id: string; role: string }[] = (
  fixtures.kb.members as any[]
).map((m) => ({ ...m }));
const qaThreads = (fixtures.qa.threads as any[]).map((thread) => ({ ...thread }));
const qaSequenceByThread = new Map<string, number>();
const qaMessages = (fixtures.qa.messages as any[]).map((message) => {
  const sequenceNo = (qaSequenceByThread.get(message.thread_id) ?? 0) + 1;
  qaSequenceByThread.set(message.thread_id, sequenceNo);
  return { ...message, sequence_no: sequenceNo };
});
const mockDocuments: any[] = [
  { ...fixtures.documents.document },
  {
    id: 'mock-document-processing',
    kb_id: fixtures.kb.kb.id,
    filename: '进程同步专题.pptx',
    type: 'pptx',
    status: 'processing',
    page_count: 28,
  },
  {
    id: 'mock-document-failed',
    kb_id: fixtures.kb.kb.id,
    filename: '损坏的课堂扫描件.pdf',
    type: 'pdf',
    status: 'failed',
    page_count: 0,
  },
];

interface MockUploadTask {
  taskId: string;
  documentId: string;
  kbId: string;
  filename: string;
  type: string;
  polls: number;
}

const mockUploadTasks = new Map<string, MockUploadTask>();

let seq = 1;
const uid = () => `gen-${Date.now()}-${seq++}`;

const token = (id: string) => `demo.${id}`;
const userFromAuth = (req: Request): UserRec | null => {
  const auth = req.headers.get('Authorization');
  if (!auth) return null;
  const id = auth.replace('Bearer ', '').replace('demo.', '');
  return [...users.values()].find((u) => u.id === id) ?? null;
};
const roleOf = (kbId: string, userId: string) =>
  members.find((m) => m.kb_id === kbId && m.user_id === userId)?.role ?? null;

const err = (status: number, code: string, message: string) =>
  HttpResponse.json({ error: { code, message, detail: {} } }, { status });

const userOut = (u: UserRec) => ({ id: u.id, email: u.email, display_name: u.display_name });
const page = <T>(items: T[]) => ({ items, total: items.length, page: 1, size: items.length });
const MAP_NODE_OVERRIDES_KEY = 'reviewagent.mock.map-node-overrides';
const MAP_DELETED_NODE_IDS_KEY = 'reviewagent.mock.map-deleted-node-ids';
const MAP_EDGE_ADDITIONS_KEY = 'reviewagent.mock.map-edge-additions';
const MAP_DELETED_EDGE_IDS_KEY = 'reviewagent.mock.map-deleted-edge-ids';
const mapNodeOverrides = new Map<string, any>();
const mapDeletedNodeIds = new Set<string>();
const mapEdgeAdditions = new Map<string, any>();
const mapDeletedEdgeIds = new Set<string>();
let mapNodeOverridesLoaded = false;

const loadMapNodeOverrides = () => {
  if (mapNodeOverridesLoaded) return;
  mapNodeOverridesLoaded = true;
  try {
    const saved = globalThis.localStorage?.getItem(MAP_NODE_OVERRIDES_KEY);
    if (saved) {
      Object.entries(JSON.parse(saved) as Record<string, unknown>).forEach(([id, node]) => {
        mapNodeOverrides.set(id, node);
      });
    }
    const deleted = globalThis.localStorage?.getItem(MAP_DELETED_NODE_IDS_KEY);
    if (deleted) {
      (JSON.parse(deleted) as string[]).forEach((id) => mapDeletedNodeIds.add(id));
    }
    const savedEdges = globalThis.localStorage?.getItem(MAP_EDGE_ADDITIONS_KEY);
    if (savedEdges) {
      Object.entries(JSON.parse(savedEdges) as Record<string, unknown>).forEach(([id, edge]) => {
        mapEdgeAdditions.set(id, edge);
      });
    }
    const deletedEdges = globalThis.localStorage?.getItem(MAP_DELETED_EDGE_IDS_KEY);
    if (deletedEdges) {
      (JSON.parse(deletedEdges) as string[]).forEach((id) => mapDeletedEdgeIds.add(id));
    }
  } catch {
    /* localStorage 不可用时退化为当前页面生命周期内保存 */
  }
};

const persistMapNodeOverrides = () => {
  try {
    globalThis.localStorage?.setItem(
      MAP_NODE_OVERRIDES_KEY,
      JSON.stringify(Object.fromEntries(mapNodeOverrides)),
    );
    globalThis.localStorage?.setItem(
      MAP_DELETED_NODE_IDS_KEY,
      JSON.stringify([...mapDeletedNodeIds]),
    );
    globalThis.localStorage?.setItem(
      MAP_EDGE_ADDITIONS_KEY,
      JSON.stringify(Object.fromEntries(mapEdgeAdditions)),
    );
    globalThis.localStorage?.setItem(
      MAP_DELETED_EDGE_IDS_KEY,
      JSON.stringify([...mapDeletedEdgeIds]),
    );
  } catch {
    /* Mock 持久化失败不影响接口返回 */
  }
};

const mapNodeOut = (node: any) => {
  loadMapNodeOverrides();
  const override = mapNodeOverrides.get(node.id);
  return override ? { ...node, ...override, meta: { ...node.meta, ...override.meta } } : node;
};

const mapNodesFor = (kbId: string) => {
  loadMapNodeOverrides();
  const fixtureNodes = (fixtures.map.nodes as any[]).filter((node) => node.kb_id === kbId);
  const fixtureIds = new Set(fixtureNodes.map((node) => node.id));
  return [
    ...fixtureNodes.map(mapNodeOut),
    ...[...mapNodeOverrides.values()].filter(
      (node) => node.kb_id === kbId && !fixtureIds.has(node.id),
    ),
  ].filter((node) => !mapDeletedNodeIds.has(node.id));
};

const mapEdgesFor = (kbId: string) => {
  loadMapNodeOverrides();
  const nodeIds = new Set(mapNodesFor(kbId).map((node) => node.id));
  const fixtureEdges = kbId === fixtures.kb.kb.id ? (fixtures.map.edges as any[]) : [];
  return [...fixtureEdges, ...[...mapEdgeAdditions.values()].filter((edge) => edge.kb_id === kbId)]
    .filter(
      (edge) => !mapDeletedEdgeIds.has(edge.id) && nodeIds.has(edge.src) && nodeIds.has(edge.dst),
    )
    .map(({ kb_id: _kbId, ...edge }) => edge);
};

const findMapNode = (nodeId: string) => {
  loadMapNodeOverrides();
  if (mapDeletedNodeIds.has(nodeId)) return undefined;
  const fixtureNode = (fixtures.map.nodes as any[]).find((node) => node.id === nodeId);
  return fixtureNode ? mapNodeOut(fixtureNode) : mapNodeOverrides.get(nodeId);
};

const findMapEdge = (edgeId: string) => {
  loadMapNodeOverrides();
  if (mapDeletedEdgeIds.has(edgeId)) return undefined;
  const fixtureEdge = (fixtures.map.edges as any[]).find((edge) => edge.id === edgeId);
  if (fixtureEdge) return { ...fixtureEdge, kb_id: fixtures.kb.kb.id };
  return mapEdgeAdditions.get(edgeId);
};

export const handlers = [
  http.post(`${BASE}/auth/register`, async ({ request }) => {
    const body = (await request.json()) as any;
    if (users.has(body.email)) return err(409, 'AUTH_EMAIL_TAKEN', '邮箱已注册');
    const rec: UserRec = {
      id: uid(),
      email: body.email,
      display_name: body.display_name || body.email.split('@')[0],
      password: body.password,
    };
    users.set(rec.email, rec);
    return HttpResponse.json(
      { access_token: token(rec.id), token_type: 'bearer', user: userOut(rec) },
      { status: 201 },
    );
  }),

  http.post(`${BASE}/auth/login`, async ({ request }) => {
    const body = (await request.json()) as any;
    const u = users.get(body.email);
    if (!u || u.password !== body.password)
      return err(401, 'AUTH_BAD_CREDENTIALS', '邮箱或密码错误');
    return HttpResponse.json({ access_token: token(u.id), token_type: 'bearer', user: userOut(u) });
  }),

  http.get(`${BASE}/auth/me`, ({ request }) => {
    const u = userFromAuth(request);
    if (!u) return err(401, 'AUTH_REQUIRED', '未登录');
    return HttpResponse.json(userOut(u));
  }),

  http.get(`${BASE}/kbs`, ({ request }) => {
    const u = userFromAuth(request);
    if (!u) return err(401, 'AUTH_REQUIRED', '未登录');
    const mine = members.filter((m) => m.user_id === u.id);
    const items = mine.map((m) => ({ ...kbs.get(m.kb_id), role: m.role }));
    return HttpResponse.json(page(items));
  }),

  http.post(`${BASE}/kbs`, async ({ request }) => {
    const u = userFromAuth(request);
    if (!u) return err(401, 'AUTH_REQUIRED', '未登录');
    const body = (await request.json()) as any;
    const kb = {
      id: uid(),
      name: body.name,
      description: body.description ?? null,
      owner_id: u.id,
    };
    kbs.set(kb.id, kb);
    members.push({ kb_id: kb.id, user_id: u.id, role: 'owner' });
    return HttpResponse.json({ ...kb, role: 'owner' }, { status: 201 });
  }),

  http.get(`${BASE}/kbs/:id`, ({ request, params }) => {
    const u = userFromAuth(request);
    if (!u) return err(401, 'AUTH_REQUIRED', '未登录');
    const role = roleOf(params.id as string, u.id);
    if (!role) return err(403, 'KB_FORBIDDEN', '无权访问该知识库');
    const kb = kbs.get(params.id as string);
    if (!kb) return err(404, 'KB_NOT_FOUND', '知识库不存在');
    return HttpResponse.json({ ...kb, role });
  }),

  http.patch(`${BASE}/kbs/:id`, async ({ request, params }) => {
    const u = userFromAuth(request);
    const kbId = params.id as string;
    if (!u || roleOf(kbId, u.id) !== 'owner') return err(403, 'ROLE_REQUIRED', '需要 Owner');
    const kb = kbs.get(kbId);
    if (!kb) return err(404, 'KB_NOT_FOUND', '知识库不存在');
    const body = (await request.json()) as any;
    const updated = { ...kb, name: body.name, description: body.description ?? null };
    kbs.set(kbId, updated);
    return HttpResponse.json({ ...updated, role: 'owner' });
  }),

  http.delete(`${BASE}/kbs/:id`, ({ request, params }) => {
    const u = userFromAuth(request);
    const kbId = params.id as string;
    if (!u || roleOf(kbId, u.id) !== 'owner') return err(403, 'ROLE_REQUIRED', '需要 Owner');
    if (!kbs.has(kbId)) return err(404, 'KB_NOT_FOUND', '知识库不存在');
    kbs.delete(kbId);
    for (let index = members.length - 1; index >= 0; index -= 1) {
      if (members[index].kb_id === kbId) members.splice(index, 1);
    }
    return new HttpResponse(null, { status: 204 });
  }),

  http.get(`${BASE}/kbs/:id/members`, ({ request, params }) => {
    const u = userFromAuth(request);
    if (!u || !roleOf(params.id as string, u.id)) return err(403, 'KB_FORBIDDEN', '无权访问');
    const items = members
      .filter((m) => m.kb_id === params.id)
      .map((m) => {
        const mu = [...users.values()].find((x) => x.id === m.user_id);
        return {
          user_id: m.user_id,
          email: mu?.email ?? '',
          display_name: mu?.display_name ?? '',
          role: m.role,
        };
      });
    return HttpResponse.json(page(items));
  }),

  http.patch(`${BASE}/kbs/:id/members/:userId`, async ({ request, params }) => {
    const u = userFromAuth(request);
    const kbId = params.id as string;
    if (!u || roleOf(kbId, u.id) !== 'owner') return err(403, 'ROLE_REQUIRED', '需要 Owner');
    const member = members.find(
      (item) => item.kb_id === kbId && item.user_id === (params.userId as string),
    );
    if (!member) return err(404, 'MEMBER_NOT_FOUND', '成员不存在');
    if (member.role === 'owner') return err(409, 'OWNER_IMMUTABLE', '知识库所有者的角色不可修改');
    const body = (await request.json()) as any;
    if (!['viewer', 'editor'].includes(body.role)) return err(400, 'VALIDATION_ROLE', '非法角色');
    member.role = body.role;
    const mu = [...users.values()].find((item) => item.id === member.user_id);
    return HttpResponse.json({
      user_id: member.user_id,
      email: mu?.email ?? '',
      display_name: mu?.display_name ?? '',
      role: member.role,
    });
  }),

  http.delete(`${BASE}/kbs/:id/members/:userId`, ({ request, params }) => {
    const u = userFromAuth(request);
    const kbId = params.id as string;
    if (!u || roleOf(kbId, u.id) !== 'owner') return err(403, 'ROLE_REQUIRED', '需要 Owner');
    const index = members.findIndex(
      (item) => item.kb_id === kbId && item.user_id === (params.userId as string),
    );
    if (index < 0) return err(404, 'MEMBER_NOT_FOUND', '成员不存在');
    if (members[index].role === 'owner') {
      return err(409, 'OWNER_IMMUTABLE', '知识库所有者不可被移除');
    }
    members.splice(index, 1);
    return new HttpResponse(null, { status: 204 });
  }),

  http.post(`${BASE}/kbs/:id/invites`, async ({ request, params }) => {
    const u = userFromAuth(request);
    if (!u || roleOf(params.id as string, u.id) !== 'owner')
      return err(403, 'ROLE_REQUIRED', '需要 Owner');
    const body = (await request.json()) as any;
    const tok = `invite.${params.id}.${body.role ?? 'viewer'}`;
    return HttpResponse.json(
      {
        id: uid(),
        kb_id: params.id,
        role: body.role ?? 'viewer',
        token: tok,
        join_url: `/join/${tok}`,
        expires_at: new Date(Date.now() + 7 * 864e5).toISOString(),
      },
      { status: 201 },
    );
  }),

  http.post(`${BASE}/invites/accept`, async ({ request }) => {
    const u = userFromAuth(request);
    if (!u) return err(401, 'AUTH_REQUIRED', '未登录');
    const body = (await request.json()) as any;
    const [, kbId, role] = String(body.token).split('.');
    const kb = kbs.get(kbId);
    if (!kb) return err(404, 'KB_NOT_FOUND', '知识库不存在');
    if (!roleOf(kbId, u.id)) members.push({ kb_id: kbId, user_id: u.id, role: role || 'viewer' });
    return HttpResponse.json({ ...kb, role: roleOf(kbId, u.id) });
  }),

  http.post(`${BASE}/kbs/:id/documents`, async ({ request, params }) => {
    const user = userFromAuth(request);
    const kbId = String(params.id);
    const role = user ? roleOf(kbId, user.id) : null;
    if (!user) return err(401, 'AUTH_REQUIRED', '未登录');
    if (!role || !['owner', 'editor'].includes(role)) {
      return err(403, 'ROLE_REQUIRED', '需要 Editor 或 Owner 权限');
    }
    const formData = await request.formData();
    const file = formData.get('file');
    if (!(file instanceof File)) return err(400, 'FILE_REQUIRED', '请选择需要上传的文件');

    const taskId = uid();
    const documentId = uid();
    mockUploadTasks.set(taskId, {
      taskId,
      documentId,
      kbId,
      filename: file.name,
      type: file.name.split('.').pop()?.toLowerCase() || 'file',
      polls: 0,
    });
    return HttpResponse.json({ task_id: taskId }, { status: 202 });
  }),

  http.get(`${BASE}/tasks/:id`, ({ request, params }) => {
    const user = userFromAuth(request);
    if (!user) return err(401, 'AUTH_REQUIRED', '未登录');
    const task = mockUploadTasks.get(String(params.id));
    if (!task) return err(404, 'TASK_NOT_FOUND', '任务不存在');
    if (!roleOf(task.kbId, user.id)) return err(403, 'KB_FORBIDDEN', '无权查看该任务');

    task.polls += 1;
    if (task.polls >= 3) {
      if (!mockDocuments.some((document) => document.id === task.documentId)) {
        mockDocuments.unshift({
          id: task.documentId,
          kb_id: task.kbId,
          filename: task.filename,
          type: task.type,
          status: 'done',
          page_count: 3,
        });
      }
      return HttpResponse.json({
        status: 'done',
        progress: 1,
        stage: 'done',
        result_ref: { document_id: task.documentId },
        error: null,
      });
    }
    if (task.polls === 2) {
      return HttpResponse.json({
        status: 'running',
        progress: 0.72,
        stage: 'chunking',
        result_ref: null,
        error: null,
      });
    }
    return HttpResponse.json({
      status: 'running',
      progress: 0.3,
      stage: 'ocr',
      result_ref: null,
      error: null,
    });
  }),

  http.get(`${BASE}/kbs/:id/documents`, ({ request, params }) => {
    const user = userFromAuth(request);
    if (!user) return err(401, 'AUTH_REQUIRED', '未登录');
    const kbId = String(params.id);
    if (!roleOf(kbId, user.id)) return err(403, 'KB_FORBIDDEN', '无权访问该知识库');
    const items = mockDocuments.filter((document) => document.kb_id === kbId);
    return HttpResponse.json(page(items));
  }),

  http.get(`${BASE}/documents/:id`, ({ request, params }) => {
    const user = userFromAuth(request);
    if (!user) return err(401, 'AUTH_REQUIRED', '未登录');
    const doc = mockDocuments.find((document) => document.id === params.id);
    if (!doc) return err(404, 'DOCUMENT_NOT_FOUND', '文档不存在');
    if (!roleOf(doc.kb_id, user.id)) return err(403, 'KB_FORBIDDEN', '无权访问该文档');
    return HttpResponse.json({
      ...doc,
      pages: doc.id === fixtures.documents.document.id ? fixtures.documents.pages : [],
    });
  }),

  http.delete(`${BASE}/documents/:id`, ({ request, params }) => {
    const user = userFromAuth(request);
    if (!user) return err(401, 'AUTH_REQUIRED', '未登录');
    const index = mockDocuments.findIndex((document) => document.id === params.id);
    if (index < 0) return err(404, 'DOCUMENT_NOT_FOUND', '文档不存在');
    const role = roleOf(mockDocuments[index].kb_id, user.id);
    if (!role || !['owner', 'editor'].includes(role)) {
      return err(403, 'ROLE_REQUIRED', '需要 Editor 或 Owner 权限');
    }
    mockDocuments.splice(index, 1);
    return new HttpResponse(null, { status: 204 });
  }),

  http.get(`${BASE}/pages/:id/render`, ({ request, params }) => {
    if (!userFromAuth(request)) return err(401, 'AUTH_REQUIRED', '未登录');
    const pageMeta = fixtures.documents.pages.find((item) => item.id === params.id);
    if (!pageMeta) return err(404, 'PAGE_NOT_FOUND', '页面不存在');

    const pageNo = pageMeta.page_no;
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="960" height="1358" viewBox="0 0 960 1358">
      <rect width="960" height="1358" fill="#fffefa"/>
      <rect x="74" y="72" width="8" height="62" rx="4" fill="#5b55d6"/>
      <text x="106" y="98" fill="#77736b" font-family="Arial, Microsoft YaHei, sans-serif" font-size="20" letter-spacing="3">REVIEWAGENT · 操作系统讲义</text>
      <text x="106" y="142" fill="#202124" font-family="Arial, Microsoft YaHei, sans-serif" font-size="34" font-weight="700">第 ${pageNo} 页 · 核心知识讲解</text>
      <line x1="74" y1="184" x2="886" y2="184" stroke="#e5e1d8" stroke-width="2"/>
      <text x="74" y="248" fill="#202124" font-family="Arial, Microsoft YaHei, sans-serif" font-size="27" font-weight="700">${pageMeta.ocr_text}</text>
      <text x="74" y="302" fill="#4d4b46" font-family="Arial, Microsoft YaHei, sans-serif" font-size="21">本页内容由文档解析服务生成，用于知识节点的原文溯源。</text>
      <text x="74" y="350" fill="#4d4b46" font-family="Arial, Microsoft YaHei, sans-serif" font-size="21">查看器会保持页面比例，并将引用坐标准确叠加在原文上。</text>
      <rect x="74" y="420" width="812" height="196" rx="14" fill="#f6f4ef" stroke="#e5e1d8"/>
      <text x="108" y="470" fill="#267a68" font-family="Arial, Microsoft YaHei, sans-serif" font-size="18" font-weight="700" letter-spacing="2">KNOWLEDGE NOTE</text>
      <text x="108" y="522" fill="#202124" font-family="Arial, Microsoft YaHei, sans-serif" font-size="25" font-weight="700">概念、例题与考点都可以回到这一页核验</text>
      <text x="108" y="568" fill="#4d4b46" font-family="Arial, Microsoft YaHei, sans-serif" font-size="20">分页、缩放和高亮定位不会改变知识引用的原始坐标。</text>
      <line x1="74" y1="700" x2="886" y2="700" stroke="#e5e1d8" stroke-width="2"/>
      <rect x="74" y="746" width="560" height="18" rx="9" fill="#d4cec2"/>
      <rect x="74" y="792" width="720" height="14" rx="7" fill="#e5e1d8"/>
      <rect x="74" y="832" width="680" height="14" rx="7" fill="#e5e1d8"/>
      <rect x="74" y="872" width="740" height="14" rx="7" fill="#e5e1d8"/>
      <rect x="74" y="912" width="610" height="14" rx="7" fill="#e5e1d8"/>
      <text x="74" y="1280" fill="#77736b" font-family="Arial, Microsoft YaHei, sans-serif" font-size="18">ReviewAgent · 可追溯知识阅读</text>
      <text x="862" y="1280" text-anchor="end" fill="#77736b" font-family="Arial, sans-serif" font-size="18">${pageNo} / ${fixtures.documents.document.page_count}</text>
    </svg>`;

    return new HttpResponse(svg, {
      headers: { 'Content-Type': 'image/svg+xml; charset=utf-8', 'Cache-Control': 'no-store' },
    });
  }),

  http.get(`${BASE}/documents/:id/chunks`, ({ request, params }) => {
    const user = userFromAuth(request);
    if (!user) return err(401, 'AUTH_REQUIRED', '未登录');
    const document = mockDocuments.find((item) => item.id === params.id);
    if (!document) return err(404, 'DOCUMENT_NOT_FOUND', '文档不存在');
    if (!roleOf(document.kb_id, user.id)) return err(403, 'KB_FORBIDDEN', '无权访问该文档');
    const items = fixtures.chunks.filter((c: any) => c.doc_id === params.id);
    return HttpResponse.json(page(items));
  }),

  http.get(`${BASE}/kbs/:id/chunks/search`, ({ request, params }) => {
    const q = new URL(request.url).searchParams.get('q')?.toLowerCase() ?? '';
    let pool = fixtures.chunks.filter((c: any) => c.kb_id === params.id);
    if (q) pool = pool.filter((c: any) => c.readable_md.toLowerCase().includes(q)) || pool;
    return HttpResponse.json({ items: pool.slice(0, 5), total: pool.length });
  }),

  http.get(`${BASE}/kbs/:id/events`, ({ request }) => {
    if (!userFromAuth(request)) return err(401, 'AUTH_REQUIRED', '未登录');
    return HttpResponse.json({ events: [], cursor: 0 });
  }),

  http.get(`${BASE}/kbs/:id/map`, ({ params }) => {
    const kbId = String(params.id);
    return HttpResponse.json({
      nodes: mapNodesFor(kbId),
      edges: mapEdgesFor(kbId),
    });
  }),

  http.post(`${BASE}/map/nodes`, async ({ request }) => {
    const user = userFromAuth(request);
    if (!user) return err(401, 'AUTH_REQUIRED', '未登录');

    const body = (await request.json()) as any;
    const role = roleOf(body.kb_id, user.id);
    if (role !== 'owner' && role !== 'editor') return err(403, 'ROLE_REQUIRED', '需要 Editor');

    const node = {
      id: uid(),
      kb_id: body.kb_id,
      version: 1,
      title: body.title,
      summary_md: body.summary_md ?? '',
      node_type: body.node_type ?? 'concept',
      chunk_refs: body.chunk_refs ?? [],
      image_refs: body.image_refs ?? [],
      meta: body.meta ?? { created_by: 'user', qa_thread_id: null },
    };
    mapNodeOverrides.set(node.id, node);
    mapDeletedNodeIds.delete(node.id);
    persistMapNodeOverrides();
    return HttpResponse.json(node, { status: 201 });
  }),

  http.post(`${BASE}/map/nodes/:id/merge`, async ({ request, params }) => {
    const user = userFromAuth(request);
    if (!user) return err(401, 'AUTH_REQUIRED', '未登录');

    const target = findMapNode(String(params.id));
    const body = (await request.json()) as any;
    const source = findMapNode(String(body.source_id));
    if (!target || !source) return err(404, 'NODE_NOT_FOUND', '待合并节点不存在');
    if (target.id === source.id || target.kb_id !== source.kb_id) {
      return err(400, 'NODE_MERGE_INVALID', '只能合并同一知识库中的不同节点');
    }
    const role = roleOf(target.kb_id, user.id);
    if (role !== 'owner' && role !== 'editor') return err(403, 'ROLE_REQUIRED', '需要 Editor');
    if (target.version !== body.target_version || source.version !== body.source_version) {
      return HttpResponse.json(
        { error: { code: 'VERSION_CONFLICT', message: '节点已被其他成员修改', detail: { target, source } } },
        { status: 409 },
      );
    }

    const previousMergedIds = Array.isArray(target.meta?.merged_node_ids)
      ? target.meta.merged_node_ids
      : [];
    const merged = {
      ...target,
      version: target.version + 1,
      chunk_refs: [...new Set([...(target.chunk_refs ?? []), ...(source.chunk_refs ?? [])])],
      image_refs: [...new Set([...(target.image_refs ?? []), ...(source.image_refs ?? [])])],
      meta: {
        ...target.meta,
        merged_node_ids: [...new Set([...previousMergedIds, source.id])],
      },
    };
    const allEdges = mapEdgesFor(target.kb_id);
    const unaffectedKeys = new Set(
      allEdges
        .filter((edge) => edge.src !== source.id && edge.dst !== source.id)
        .map((edge) => `${edge.src}:${edge.dst}:${edge.relation}`),
    );
    for (const edge of allEdges.filter((item) => item.src === source.id || item.dst === source.id)) {
      if (mapEdgeAdditions.has(edge.id)) mapEdgeAdditions.delete(edge.id);
      else mapDeletedEdgeIds.add(edge.id);

      const src = edge.src === source.id ? target.id : edge.src;
      const dst = edge.dst === source.id ? target.id : edge.dst;
      const key = `${src}:${dst}:${edge.relation}`;
      if (src !== dst && !unaffectedKeys.has(key)) {
        const edgeId = uid();
        mapEdgeAdditions.set(edgeId, { id: edgeId, kb_id: target.kb_id, src, dst, relation: edge.relation });
        unaffectedKeys.add(key);
      }
    }
    mapNodeOverrides.set(target.id, merged);
    mapDeletedNodeIds.add(source.id);
    persistMapNodeOverrides();
    return HttpResponse.json({ node: merged, removed_node_id: source.id, edges: mapEdgesFor(target.kb_id) });
  }),

  http.patch(`${BASE}/map/nodes/:id`, async ({ request, params }) => {
    const user = userFromAuth(request);
    if (!user) return err(401, 'AUTH_REQUIRED', '未登录');

    const currentNode = findMapNode(String(params.id));
    if (!currentNode) return err(404, 'NODE_NOT_FOUND', '节点不存在');

    const role = roleOf(currentNode.kb_id, user.id);
    if (role !== 'owner' && role !== 'editor') return err(403, 'ROLE_REQUIRED', '需要 Editor');

    const body = (await request.json()) as any;
    if (body.version !== currentNode.version) {
      return HttpResponse.json(
        {
          error: {
            code: 'VERSION_CONFLICT',
            message: '他人已修改该节点',
            detail: { current_version: currentNode.version, node: currentNode },
          },
        },
        { status: 409 },
      );
    }

    const nextNode = {
      ...currentNode,
      ...body,
      id: currentNode.id,
      kb_id: currentNode.kb_id,
      version: currentNode.version + 1,
      meta: body.meta ? { ...currentNode.meta, ...body.meta } : currentNode.meta,
    };
    mapNodeOverrides.set(nextNode.id, nextNode);
    persistMapNodeOverrides();
    return HttpResponse.json(nextNode);
  }),

  http.delete(`${BASE}/map/nodes/:id`, ({ request, params }) => {
    const user = userFromAuth(request);
    if (!user) return err(401, 'AUTH_REQUIRED', '未登录');

    const node = findMapNode(String(params.id));
    if (!node) return err(404, 'NODE_NOT_FOUND', '节点不存在');
    const role = roleOf(node.kb_id, user.id);
    if (role !== 'owner' && role !== 'editor') return err(403, 'ROLE_REQUIRED', '需要 Editor');

    mapDeletedNodeIds.add(node.id);
    for (const [edgeId, edge] of mapEdgeAdditions) {
      if (edge.src === node.id || edge.dst === node.id) mapEdgeAdditions.delete(edgeId);
    }
    persistMapNodeOverrides();
    return new HttpResponse(null, { status: 204 });
  }),

  http.post(`${BASE}/map/edges`, async ({ request }) => {
    const user = userFromAuth(request);
    if (!user) return err(401, 'AUTH_REQUIRED', '未登录');

    const body = (await request.json()) as any;
    const role = roleOf(body.kb_id, user.id);
    if (role !== 'owner' && role !== 'editor') return err(403, 'ROLE_REQUIRED', '需要 Editor');
    if (!findMapNode(body.src) || !findMapNode(body.dst)) {
      return err(404, 'NODE_NOT_FOUND', '边的端点节点不存在');
    }
    if (
      mapEdgesFor(body.kb_id).some(
        (edge) =>
          edge.src === body.src &&
          edge.dst === body.dst &&
          edge.relation === (body.relation ?? 'contains'),
      )
    ) {
      return err(409, 'EDGE_ALREADY_EXISTS', '关系已存在');
    }

    const edge = {
      id: uid(),
      kb_id: body.kb_id,
      src: body.src,
      dst: body.dst,
      relation: body.relation ?? 'contains',
    };
    mapEdgeAdditions.set(edge.id, edge);
    persistMapNodeOverrides();
    return HttpResponse.json(
      { id: edge.id, src: edge.src, dst: edge.dst, relation: edge.relation },
      { status: 201 },
    );
  }),

  http.delete(`${BASE}/map/edges/:id`, ({ request, params }) => {
    const user = userFromAuth(request);
    if (!user) return err(401, 'AUTH_REQUIRED', '未登录');

    const edge = findMapEdge(String(params.id));
    if (!edge) return err(404, 'EDGE_NOT_FOUND', '关系不存在');
    const role = roleOf(edge.kb_id, user.id);
    if (role !== 'owner' && role !== 'editor') return err(403, 'ROLE_REQUIRED', '需要 Editor');

    if (mapEdgeAdditions.has(edge.id)) mapEdgeAdditions.delete(edge.id);
    else mapDeletedEdgeIds.add(edge.id);
    persistMapNodeOverrides();
    return new HttpResponse(null, { status: 204 });
  }),

  http.get(`${BASE}/map/nodes/:id/sources`, ({ params }) => {
    const node = findMapNode(String(params.id));
    const anchors: any[] = [];
    node?.chunk_refs?.forEach((cid: string) => {
      const c = fixtures.chunks.find((x: any) => x.id === cid);
      if (c) anchors.push(...c.anchors);
    });
    return HttpResponse.json({ anchors });
  }),

  http.get(`${BASE}/kbs/:id/qa/threads`, ({ params }) =>
    HttpResponse.json(page(qaThreads.filter((thread) => thread.kb_id === params.id))),
  ),

  http.get(`${BASE}/threads/:id/messages`, ({ params }) => {
    const items = qaMessages
      .filter((message) => message.thread_id === params.id)
      .sort((left, right) => left.sequence_no - right.sequence_no);
    return HttpResponse.json(page(items));
  }),

  http.post(`${BASE}/kbs/:id/qa/ask`, async ({ request, params }) => {
    const body = (await request.json()) as { question: string; thread_id?: string };
    const user = userFromAuth(request) ?? (fixtures.kb.users[0] as UserRec);
    let threadId = body.thread_id;
    if (!threadId || !qaThreads.some((thread) => thread.id === threadId)) {
      threadId = uid();
      qaThreads.unshift({
        id: threadId,
        kb_id: params.id,
        title: body.question.slice(0, 20) || '新对话',
        created_by: user.id,
      });
    }
    const userMessageId = uid();
    const assistantMessageId = uid();
    const nextSequence =
      Math.max(
        0,
        ...qaMessages
          .filter((message) => message.thread_id === threadId)
          .map((message) => message.sequence_no),
      ) + 1;
    const uncovered = /法国|天气|股票|新闻/.test(body.question);
    const streamData: any = fixtures.askStream;
    const answer = uncovered ? '资料中未覆盖。' : streamData.answer_md;
    const citations = uncovered ? [] : streamData.citations;
    const deltas = uncovered ? [answer] : streamData.deltas;
    qaMessages.push({
      id: userMessageId,
      kb_id: params.id,
      thread_id: threadId,
      sequence_no: nextSequence,
      role: 'user',
      content_md: body.question,
      citations: [],
      adopted_node_id: null,
    });
    qaMessages.push({
      id: assistantMessageId,
      kb_id: params.id,
      thread_id: threadId,
      sequence_no: nextSequence + 1,
      role: 'assistant',
      content_md: answer,
      citations,
      adopted_node_id: null,
    });

    const stream = new ReadableStream({
      start(controller) {
        const enc = new TextEncoder();
        const send = (event: string, data: unknown) =>
          controller.enqueue(enc.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
        send('meta', { thread_id: threadId, message_id: assistantMessageId });
        deltas.forEach((delta: string) => send('delta', { text: delta }));
        send('citations', { citations });
        send('done', { message_id: assistantMessageId });
        controller.close();
      },
    });
    return new HttpResponse(stream, { headers: { 'Content-Type': 'text/event-stream' } });
  }),

  http.post(`${BASE}/qa/messages/:id/adopt`, async ({ request, params }) => {
    const message = qaMessages.find((item) => item.id === params.id);
    if (!message) return err(404, 'MESSAGE_NOT_FOUND', '消息不存在');
    if (message.adopted_node_id) {
      return HttpResponse.json({ adopted_node_id: message.adopted_node_id, message });
    }

    const body = (await request.json()) as {
      title?: string;
      summary_md?: string;
      parent_node_id?: string;
    };
    const question = qaMessages
      .filter(
        (item) =>
          item.thread_id === message.thread_id &&
          item.role === 'user' &&
          item.sequence_no < message.sequence_no,
      )
      .sort((left, right) => right.sequence_no - left.sequence_no)[0];
    const nodeId = uid();
    const kbId = message.kb_id;
    const node = {
      id: nodeId,
      kb_id: kbId,
      version: 1,
      title: body.title?.trim() || question?.content_md.slice(0, 80) || '问答节点',
      summary_md: body.summary_md?.trim() || message.content_md,
      node_type: 'qa',
      chunk_refs: [uid()],
      image_refs: [],
      meta: {
        created_by: userFromAuth(request)?.id ?? 'ai',
        qa_thread_id: message.thread_id,
        qa_message_id: message.id,
      },
    };
    mapNodeOverrides.set(nodeId, node);
    const parentNodeId =
      body.parent_node_id || message.citations?.[0]?.node_id || mapNodesFor(kbId)[0]?.id;
    if (parentNodeId) {
      const edgeId = uid();
      mapEdgeAdditions.set(edgeId, {
        id: edgeId,
        kb_id: kbId,
        src: nodeId,
        dst: parentNodeId,
        relation: 'derived_from',
      });
    }
    persistMapNodeOverrides();
    message.adopted_node_id = nodeId;
    return HttpResponse.json({ adopted_node_id: nodeId, message });
  }),

];
