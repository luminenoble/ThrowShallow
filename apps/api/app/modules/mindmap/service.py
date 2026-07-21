"""MAP stub 存储：进程内可变导图（seed 自 fixtures），支持 CRUD 与乐观锁 409 演示。

正式实现（M2）改为 DB + GraphReader；此处仅供 M0 契约联调。
"""

from __future__ import annotations

from app import demo_data


class MapStore:
    def __init__(self) -> None:
        self.nodes: dict[str, dict] = {}
        self.edges: dict[str, dict] = {}
        self.reset()

    def reset(self) -> None:
        data = demo_data.clone_map()
        self.nodes = {n["id"]: n for n in data["nodes"]}
        self.edges = {e["id"]: {**e, "kb_id": demo_data.DEMO_KB} for e in data["edges"]}
        for nid in self.nodes:
            demo_data.register_kb(nid, demo_data.DEMO_KB)
        for eid in self.edges:
            demo_data.register_kb(eid, demo_data.DEMO_KB)

    # ---- 读 ----
    def nodes_for(self, kb_id: str) -> list[dict]:
        return [n for n in self.nodes.values() if n["kb_id"] == kb_id]

    def edges_for(self, kb_id: str) -> list[dict]:
        return [e for e in self.edges.values() if e["kb_id"] == kb_id]

    def get_node(self, node_id: str) -> dict | None:
        return self.nodes.get(node_id)

    def sources_for(self, node_id: str) -> list[dict]:
        node = self.nodes.get(node_id)
        if node is None:
            return []
        chunk_by_id = {c["id"]: c for c in demo_data.chunks_fixture}
        anchors: list[dict] = []
        for chunk_id in node.get("chunk_refs", []):
            chunk = chunk_by_id.get(chunk_id)
            if chunk:
                anchors.extend(chunk.get("anchors", []))
        return anchors

    # ---- 写 ----
    def create_node(self, kb_id: str, data: dict) -> dict:
        from app.core.db import new_uuid

        node = {
            "id": new_uuid(),
            "kb_id": kb_id,
            "version": 1,
            "title": data["title"],
            "summary_md": data.get("summary_md", ""),
            "node_type": data.get("node_type", "concept"),
            "chunk_refs": data.get("chunk_refs", []),
            "image_refs": data.get("image_refs", []),
            "meta": data.get("meta", {"created_by": "user", "qa_thread_id": None}),
        }
        self.nodes[node["id"]] = node
        demo_data.register_kb(node["id"], kb_id)
        return node

    def update_node(self, node_id: str, version: int, patch: dict) -> dict:
        node = self.nodes[node_id]
        for key in ("title", "summary_md", "node_type", "chunk_refs", "image_refs", "meta"):
            if patch.get(key) is not None:
                node[key] = patch[key]
        node["version"] = version + 1
        return node

    def delete_node(self, node_id: str, cascade: bool = False) -> None:
        self.nodes.pop(node_id, None)
        # 脱挂或级联删除相关边
        for eid, edge in list(self.edges.items()):
            if edge["src"] == node_id or edge["dst"] == node_id:
                self.edges.pop(eid, None)

    def create_edge(self, kb_id: str, data: dict) -> dict:
        from app.core.db import new_uuid

        edge = {
            "id": new_uuid(),
            "kb_id": kb_id,
            "src": data["src"],
            "dst": data["dst"],
            "relation": data.get("relation", "contains"),
        }
        self.edges[edge["id"]] = edge
        demo_data.register_kb(edge["id"], kb_id)
        return edge

    def delete_edge(self, edge_id: str) -> None:
        self.edges.pop(edge_id, None)

    def merge_nodes(self, target_id: str, source_id: str) -> tuple[dict, list[dict]]:
        """将 source 合入 target，并将关联边重定向到保留节点。"""
        target = self.nodes[target_id]
        source = self.nodes[source_id]

        def unique_refs(*ref_lists: list[str]) -> list[str]:
            return list(dict.fromkeys(ref for refs in ref_lists for ref in refs))

        target["chunk_refs"] = unique_refs(target["chunk_refs"], source["chunk_refs"])
        target["image_refs"] = unique_refs(target["image_refs"], source["image_refs"])
        target["meta"] = {
            **target.get("meta", {}),
            "merged_node_ids": unique_refs(target.get("meta", {}).get("merged_node_ids", []), [source_id]),
        }
        target["version"] += 1

        rewritten: dict[tuple[str, str, str], dict] = {}
        for edge in self.edges.values():
            src = target_id if edge["src"] == source_id else edge["src"]
            dst = target_id if edge["dst"] == source_id else edge["dst"]
            # 合并后指向自身的边没有知识表达意义；相同关系只保留一条。
            if src == dst:
                continue
            rewritten.setdefault((src, dst, edge["relation"]), {**edge, "src": src, "dst": dst})

        self.nodes.pop(source_id)
        self.edges = {edge["id"]: edge for edge in rewritten.values()}
        return target, self.edges_for(target["kb_id"])


map_store = MapStore()
