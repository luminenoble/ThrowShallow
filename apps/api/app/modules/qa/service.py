"""QA stub 存储：进程内线程/消息（seed 自 fixtures）+ SSE 回放数据。

正式实现（M3）改为 Graph-RAG 编排；此处仅供 M0 契约联调。
"""

from __future__ import annotations

from app import demo_data
from app.core.db import new_uuid


class QaStore:
    def __init__(self) -> None:
        self.threads: dict[str, dict] = {}
        self.messages: dict[str, dict] = {}
        self.reset()

    def reset(self) -> None:
        data = demo_data.clone_qa()
        self.threads = {t["id"]: t for t in data["threads"]}
        self.messages = {m["id"]: m for m in data["messages"]}
        for tid in self.threads:
            demo_data.register_kb(tid, demo_data.DEMO_KB)
        for mid in self.messages:
            demo_data.register_kb(mid, demo_data.DEMO_KB)

    def threads_for(self, kb_id: str) -> list[dict]:
        return [t for t in self.threads.values() if t["kb_id"] == kb_id]

    def messages_for(self, thread_id: str) -> list[dict]:
        msgs = [m for m in self.messages.values() if m["thread_id"] == thread_id]
        return sorted(msgs, key=lambda m: m["id"])

    def get_message(self, message_id: str) -> dict | None:
        return self.messages.get(message_id)

    def create_thread(self, kb_id: str, title: str, created_by: str) -> dict:
        thread = {"id": new_uuid(), "kb_id": kb_id, "title": title, "created_by": created_by}
        self.threads[thread["id"]] = thread
        demo_data.register_kb(thread["id"], kb_id)
        return thread

    def add_message(
        self,
        kb_id: str,
        thread_id: str,
        role: str,
        content_md: str,
        citations: list | None = None,
    ) -> dict:
        msg = {
            "id": new_uuid(),
            "kb_id": kb_id,
            "thread_id": thread_id,
            "role": role,
            "content_md": content_md,
            "citations": citations or [],
            "adopted_node_id": None,
        }
        self.messages[msg["id"]] = msg
        demo_data.register_kb(msg["id"], kb_id)
        return msg


qa_store = QaStore()
