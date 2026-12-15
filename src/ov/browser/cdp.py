from __future__ import annotations

import itertools
import json
import time
from collections import deque
from contextlib import ExitStack
from typing import Any

import httpx
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

LOOPBACK_HOST = "127.0.0.1"
HTTP_TIMEOUT_SECONDS = 2
OPEN_TIMEOUT_SECONDS = 5
CLOSE_TIMEOUT_SECONDS = 1
COMMAND_TIMEOUT_SECONDS = 5
PAGE_TYPE = "page"
SOCKET_ERRORS = (OSError, TimeoutError, WebSocketException)


class CdpError(Exception):
    pass


class CdpTimeout(CdpError):
    pass


def _endpoint(port: int, path: str) -> str:
    return f"http://{LOOPBACK_HOST}:{port}{path}"


def browser_ready(port: int) -> bool:
    try:
        return httpx.get(_endpoint(port, "/json/version"), timeout=HTTP_TIMEOUT_SECONDS).is_success
    except httpx.TransportError:
        return False


def pages(port: int) -> list[dict[str, Any]]:
    try:
        response = httpx.get(_endpoint(port, "/json/list"), timeout=HTTP_TIMEOUT_SECONDS)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise CdpError(f"The browser stopped answering: {exc}") from None
    return [target for target in response.json() if target.get("type") == PAGE_TYPE]


class Session:
    def __init__(self, target: dict[str, Any]) -> None:
        self.target_id: str = target["id"]
        self._ids = itertools.count(1)
        self._events: deque[dict[str, Any]] = deque()
        self._posted: set[int] = set()
        self._replies: dict[int, dict[str, Any]] = {}
        self._stack = ExitStack()
        try:
            self._socket = self._stack.enter_context(
                connect(
                    target["webSocketDebuggerUrl"],
                    proxy=None,
                    compression=None,
                    ping_interval=None,
                    max_size=None,
                    open_timeout=OPEN_TIMEOUT_SECONDS,
                    close_timeout=CLOSE_TIMEOUT_SECONDS,
                )
            )
        except SOCKET_ERRORS as exc:
            raise CdpError(f"Could not attach to the page: {exc}") from None

    def send(self, method: str, params: dict[str, Any] | None = None, timeout: float = COMMAND_TIMEOUT_SECONDS) -> Any:
        message_id = next(self._ids)
        self._write({"id": message_id, "method": method, "params": params or {}})
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CdpTimeout(f"The page did not answer {method} within {timeout:g}s.")

            message = self._read(remaining)
            if message is None or message.get("id") != message_id:
                continue
            if "error" in message:
                raise CdpError(f"{method} failed: {message['error'].get('message')}")
            return message.get("result") or {}

    def post(self, method: str, params: dict[str, Any] | None = None) -> None:
        self._write({"id": next(self._ids), "method": method, "params": params or {}})

    def request(self, method: str, params: dict[str, Any] | None = None) -> int:
        message_id = next(self._ids)
        self._posted.add(message_id)
        self._write({"id": message_id, "method": method, "params": params or {}})
        return message_id

    def replied(self, message_id: int) -> bool:
        return message_id in self._replies

    def forget(self, message_id: int) -> None:
        self._replies.pop(message_id)

    def reply(self, message_id: int) -> Any:
        message = self._replies.pop(message_id)
        if "error" in message:
            raise CdpError(f"The page refused a request: {message['error'].get('message')}")
        return message.get("result") or {}

    def events(self, timeout: float) -> list[dict[str, Any]]:
        self._read(timeout)
        while self._read(0) is not None:
            pass

        drained = list(self._events)
        self._events.clear()
        return drained

    def close(self) -> None:
        self._stack.close()

    def _write(self, message: dict[str, Any]) -> None:
        try:
            self._socket.send(json.dumps(message))
        except SOCKET_ERRORS as exc:
            raise CdpError(f"The page connection closed: {exc}") from None

    def _read(self, timeout: float) -> dict[str, Any] | None:
        try:
            raw = self._socket.recv(timeout=timeout)
        except TimeoutError:
            return None
        except SOCKET_ERRORS as exc:
            raise CdpError(f"The page connection closed: {exc}") from None

        message = json.loads(raw)
        if "method" in message:
            self._events.append(message)
        elif message.get("id") in self._posted:
            self._posted.discard(message["id"])
            self._replies[message["id"]] = message
        return message
