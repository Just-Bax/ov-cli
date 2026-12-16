from __future__ import annotations

import httpx

from ov.agent import memory


def test_the_user_can_rewrite_and_delete_a_memory_in_settings(agent_server):
    saved = memory.remember("Old text", None, None, None)
    url = f"{agent_server}/api/memories/{saved['id']}"

    assert [m["text"] for m in httpx.put(url, json={"text": "New text"}).json()] == ["New text"]
    assert httpx.put(url, json={"text": " "}).status_code == 400
    assert httpx.delete(url).json() == []
    assert httpx.get(f"{agent_server}/api/memories").json() == []
