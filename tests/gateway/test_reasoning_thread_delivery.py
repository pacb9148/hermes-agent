from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from gateway.config import Platform
from gateway.run import GatewayRunner
from gateway.session import SessionSource


class FakeAdapter:
    def __init__(self):
        self.calls = []
        self.callbacks = {}
        self._active_sessions = {}
        self._last_self_message_id = {}
        self._client = None

    async def send(self, chat_id, content, reply_to=None, metadata=None):
        self.calls.append(
            {
                "chat_id": chat_id,
                "content": content,
                "reply_to": reply_to,
                "metadata": metadata,
            }
        )
        return SimpleNamespace(success=True)

    def register_post_delivery_callback(self, session_key, callback, *, generation=None):
        self.callbacks[session_key] = (generation, callback)


@pytest.mark.asyncio
async def test_defer_reasoning_after_delivery_uses_existing_thread_metadata():
    runner = GatewayRunner.__new__(GatewayRunner)
    adapter = FakeAdapter()
    runner.adapters = {Platform.DISCORD: adapter}

    source = SessionSource(
        platform=Platform.DISCORD,
        chat_id="parent-channel",
        thread_id="thread-123",
        user_id="user-1",
    )

    await runner._defer_reasoning_delivery_after_response(
        source=source,
        reasoning_block="💭 **Reasoning:**\n```\ntrimmed\n```",
        session_key="discord:parent-channel:thread-123:user-1",
        run_generation=7,
    )

    assert adapter.calls == []
    assert len(adapter.callbacks) == 1

    generation, callback = next(iter(adapter.callbacks.values()))
    assert generation == 7
    result = callback()
    if hasattr(result, "__await__"):
        await result

    assert adapter.calls == [
        {
            "chat_id": "parent-channel",
            "content": "💭 **Reasoning:**\n```\ntrimmed\n```",
            "reply_to": None,
            "metadata": {"thread_id": "thread-123"},
        }
    ]


@pytest.mark.asyncio
async def test_send_reasoning_to_discord_thread_creates_thread_from_final_reply():
    runner = GatewayRunner.__new__(GatewayRunner)
    adapter = FakeAdapter()
    runner.adapters = {Platform.DISCORD: adapter}

    created_thread = SimpleNamespace(id=987654321)
    anchor_message = SimpleNamespace(create_thread=AsyncMock(return_value=created_thread))
    channel = SimpleNamespace(fetch_message=AsyncMock(return_value=anchor_message))
    client = SimpleNamespace(
        get_channel=Mock(return_value=channel),
        fetch_channel=AsyncMock(return_value=channel),
    )
    adapter._client = client
    adapter._last_self_message_id["123456789"] = "555666777"

    source = SessionSource(
        platform=Platform.DISCORD,
        chat_id="123456789",
        user_id="user-1",
    )

    await runner._send_reasoning_to_discord_thread(
        source,
        "💭 **Reasoning:**\n```\ntrimmed\n```",
    )

    channel.fetch_message.assert_awaited_once_with(555666777)
    anchor_message.create_thread.assert_awaited_once()
    assert adapter.calls == [
        {
            "chat_id": "123456789",
            "content": "💭 **Reasoning:**\n```\ntrimmed\n```",
            "reply_to": None,
            "metadata": {"thread_id": "987654321"},
        }
    ]
