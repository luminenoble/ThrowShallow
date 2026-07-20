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

  http.get(`${BASE}/kbs/:id/documents`, ({ params }) => {
    const items = params.id === fixtures.kb.kb.id ? [fixtures.documents.document] : [];
    return HttpResponse.json(page(items));
  }),

  http.get(`${BASE}/documents/:id`, ({ params }) => {
    const doc = fixtures.documents.document;
    if (params.id !== doc.id) return err(404, 'DOCUMENT_NOT_FOUND', '文档不存在');
    return HttpResponse.json({ ...doc, pages: fixtures.documents.pages });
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

  http.get(`${BASE}/documents/:id/chunks`, ({ params }) => {
    const items = fixtures.chunks.filter((c: any) => c.doc_id === params.id);
    return HttpResponse.json(page(items));
  }),

  http.get(`${BASE}/kbs/:id/chunks/search`, ({ request, params }) => {
    const q = new URL(request.url).searchParams.get('q')?.toLowerCase() ?? '';
    let pool = fixtures.chunks.filter((c: any) => c.kb_id === params.id);
    if (q) pool = pool.filter((c: any) => c.readable_md.toLowerCase().includes(q)) || pool;
    return HttpResponse.json({ items: pool.slice(0, 5), total: pool.length });
  }),

  http.get(`${BASE}/kbs/:id/map`, ({ params }) => {
    if (params.id !== fixtures.kb.kb.id) return HttpResponse.json({ nodes: [], edges: [] });
    return HttpResponse.json(fixtures.map);
  }),

  http.get(`${BASE}/map/nodes/:id/sources`, ({ params }) => {
    const node = (fixtures.map.nodes as any[]).find((n) => n.id === params.id);
    const anchors: any[] = [];
    node?.chunk_refs?.forEach((cid: string) => {
      const c = fixtures.chunks.find((x: any) => x.id === cid);
      if (c) anchors.push(...c.anchors);
    });
    return HttpResponse.json({ anchors });
  }),

  http.get(`${BASE}/kbs/:id/qa/threads`, () => HttpResponse.json(page(fixtures.qa.threads))),

  http.get(`${BASE}/threads/:id/messages`, ({ params }) => {
    const items = (fixtures.qa.messages as any[]).filter((m) => m.thread_id === params.id);
    return HttpResponse.json(page(items));
  }),

  http.post(`${BASE}/kbs/:id/qa/ask`, async () => {
    const stream = new ReadableStream({
      start(controller) {
        const enc = new TextEncoder();
        const send = (event: string, data: unknown) =>
          controller.enqueue(enc.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
        const s: any = fixtures.askStream;
        send('meta', s.meta);
        s.deltas.forEach((d: string) => send('delta', { text: d }));
        send('citations', { citations: s.citations });
        send('done', { message_id: s.message_id });
        controller.close();
      },
    });
    return new HttpResponse(stream, { headers: { 'Content-Type': 'text/event-stream' } });
  }),

  http.post(`${BASE}/qa/messages/:id/adopt`, ({ params }) => {
    const msg = (fixtures.qa.messages as any[]).find((m) => m.id === params.id);
    return HttpResponse.json({ adopted_node_id: fixtures.ids.QA_NODE, message: msg });
  }),

  http.get(`${BASE}/kbs/:id/events`, () => HttpResponse.json({ events: [], cursor: 0 })),
];
