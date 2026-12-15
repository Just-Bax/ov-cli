from __future__ import annotations

import contextlib
import queue
import socket
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

from ov.agent.engine.cancel import Cancel
from ov.browser.cdp import CdpError, Session, browser_ready, pages
from ov.browser.model import Element
from ov.browser.reader import NAME_CHARS, VALUE_CHARS
from ov.browser.scripts import ASK_SCRIPT, NODE_SCRIPT
from ov.onevizion.login import SCREEN_BOOST_ENV, SCREEN_PORT_ENV, SCREEN_SIZE_ENV

CONNECT_WAIT_SECONDS = 600
CONNECT_RETRY_SECONDS = 0.5
LOOPBACK_HOST = "127.0.0.1"
LOOP_MS = 15
ACTIVE_SECONDS = 1.0
UNWATCHED_PAUSE_SECONDS = 0.25
JPEG_QUALITY = 75
FRAME_INTERVAL_SECONDS = 1 / 15
MIN_SIDE = 320
MAX_WIDTH = 1600
MAX_HEIGHT = 1200
SCREENCAST = {"format": "jpeg", "quality": JPEG_QUALITY, "maxWidth": MAX_WIDTH, "maxHeight": MAX_HEIGHT}
SNAPSHOT = {"format": "jpeg", "quality": JPEG_QUALITY}
MAX_EVENTS = 200
MAX_TEXT_CHARS = 2000
ATTACH_RETRY_SECONDS = 0.25
LIST_SECONDS = 0.25
LIST_ATTEMPTS = 3
NOTE_AFTER_SECONDS = 3
PROBE_SECONDS = 1.0
DESCRIBE_SECONDS = 1.0
PROBE = {"expression": "0"}
ASK_CHECK_SECONDS = 0.5
ASK_TYPING_SECONDS = 0.8
ASK_STILL_SECONDS = 2.5
ASK_CHECK = {"expression": f"({ASK_SCRIPT})()", "returnByValue": True}
BUSY_NOTE = "The page is busy or showing a dialog, so it draws nothing yet. It appears here as soon as it is free."
NOT_STARTED = "The browser did not start."
SCREENCAST_REFUSED = "The page refused to send its picture."
ATTACH_ATTEMPTS = 20

MOUSE_EVENTS = {"mousePressed", "mouseReleased", "mouseMoved"}
KEY_EVENTS = {"keyDown", "keyUp", "rawKeyDown", "char"}
BUTTONS = {"none", "left", "middle", "right"}
COMMANDS = {"selectAll", "undo", "redo"}
NAVIGATION: dict[str, tuple[str, dict[str, Any]]] = {
    "back": ("Runtime.evaluate", {"expression": "history.back()"}),
    "reload": ("Page.reload", {}),
}
NAMED_KEYS = {"Enter", "Escape", "Tab"}
USER_GROUP = "ov-user-action"

CLICKED = "clicked {element}"
CLICKED_EMPTY = "clicked empty space at ({x}, {y})"
CLICKED_UNREAD = "clicked at ({x}, {y}), what is there could not be read: {reason}"
PRESSED_KEY = "pressed {key}"
TYPED = "typed on the keyboard"
PASTED = "pasted text"
SCROLLED = "scrolled"
NAVIGATION_ACTIONS = {"back": "went back a page", "reload": "reloaded the page"}

Key = tuple[str, str]
Follow = Callable[[], str | None]
Watch = Callable[[str], None]
AsksOn = Callable[[str], bool]


class ScreenError(Exception):
    pass


def screen_key(url: str, tenant: str) -> Key:
    return url.strip().rstrip("/").lower(), tenant.strip().lower()


def clamp_size(width: int, height: int) -> tuple[int, int]:
    return max(MIN_SIDE, min(MAX_WIDTH, width)), max(MIN_SIDE, min(MAX_HEIGHT, height))


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind((LOOPBACK_HOST, 0))
        return sock.getsockname()[1]


class Screen:
    def __init__(self, width: int, height: int, boost: bool) -> None:
        self.port = _free_port()
        self.width, self.height = clamp_size(width, height)
        self.boost = boost
        self.frame: dict[str, Any] | None = None
        self.seq = 0
        self.closed = False
        self.failure: str | None = None
        self.note: str | None = None
        self.cancel = Cancel()
        self.follow: Follow | None = None
        self.watch: Watch | None = None
        self.asks_on: AsksOn | None = None
        self.asking = False
        self._asker = _Asker()
        self._changed = threading.Condition()
        self._input: queue.SimpleQueue[dict[str, Any]] = queue.SimpleQueue()
        self._stop = threading.Event()
        self._viewers = 0
        self._acted_at = 0.0
        self._thread = threading.Thread(target=self._run, name="browser-screen", daemon=True)

    @property
    def env(self) -> dict[str, str]:
        return {
            SCREEN_PORT_ENV: str(self.port),
            SCREEN_SIZE_ENV: f"{self.width}x{self.height}",
            SCREEN_BOOST_ENV: "1" if self.boost else "0",
        }

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def push(self, events: list[dict[str, Any]]) -> None:
        if self.closed:
            raise ScreenError("The sign-in browser has closed.")
        for event in events[:MAX_EVENTS]:
            self._input.put(_checked(event))

    @contextlib.contextmanager
    def viewing(self) -> Iterator[None]:
        with self._changed:
            self._viewers += 1
        try:
            yield
        finally:
            with self._changed:
                self._viewers -= 1

    def wait(self, seen: int, timeout: float) -> bool:
        with self._changed:
            return self._changed.wait_for(lambda: self.seq != seen or self.closed, timeout)

    def _publish(self, frame: dict[str, Any] | None = None) -> None:
        with self._changed:
            if frame is not None:
                self.frame = frame
            self.seq += 1
            self._changed.notify_all()

    def _run(self) -> None:
        try:
            if self._started():
                self._mirror()
            elif not self._stop.is_set():
                self.failure = NOT_STARTED
        except CdpError as exc:
            self.failure = None if self._stop.is_set() else str(exc)
        finally:
            self.closed = True
            self._publish()

    def _started(self) -> bool:
        deadline = time.monotonic() + CONNECT_WAIT_SECONDS
        while not self._stop.is_set() and time.monotonic() < deadline:
            if browser_ready(self.port):
                return True
            self._stop.wait(CONNECT_RETRY_SECONDS)

        return False

    def _mirror(self) -> None:
        view = _View(self._publish)
        order: list[str] = []
        listed: list[dict[str, Any]] = []
        listed_at = 0.0
        failures = 0
        try:
            while not self._stop.is_set():
                if view.session is None or time.monotonic() - listed_at >= LIST_SECONDS:
                    listed, listed_at = self._list(), time.monotonic()
                if not listed:
                    return

                try:
                    self._show(view, self._shown(listed, order, view.target_id))
                    failures = 0
                except CdpError:
                    failures += 1
                    if failures >= ATTACH_ATTEMPTS:
                        raise
                    view.detach()
                    listed_at = 0.0
                    self._stop.wait(ATTACH_RETRY_SECONDS)
                self._set_note(view)
        finally:
            view.detach()

    def _list(self) -> list[dict[str, Any]]:
        attempt = 1
        while True:
            try:
                return pages(self.port)
            except CdpError:
                if attempt >= LIST_ATTEMPTS or self._stop.is_set():
                    raise
            attempt += 1
            self._stop.wait(ATTACH_RETRY_SECONDS)

    def _show(self, view: _View, target: dict[str, Any]) -> None:
        if view.target_id != target["id"]:
            view.attach(target)

        session = view.attach_session()
        view.locate(target["url"])
        view.cast(self._viewers > 0)
        view.probe()
        view.take(session.events(self._pause(view)))
        view.flush()
        self._apply_input(session)
        if self.asks_on is not None and not self.asking and self._asker.asks(session, target["url"], self.asks_on):
            self.asking = True
            self._publish()

    def _pause(self, view: _View) -> float:
        if time.monotonic() - max(self._acted_at, view.framed_at) < ACTIVE_SECONDS:
            return LOOP_MS / 1000
        return FRAME_INTERVAL_SECONDS if self._viewers else UNWATCHED_PAUSE_SECONDS

    def _set_note(self, view: _View) -> None:
        note = BUSY_NOTE if view.stuck(NOTE_AFTER_SECONDS) else None
        if note != self.note:
            self.note = note
            self._publish()

    def _apply_input(self, session: Session) -> None:
        while not self._input.empty():
            event = self._input.get()
            self._report(session, event)
            _apply(session, event)
            self._acted_at = time.monotonic()

    def _report(self, session: Session, event: dict[str, Any]) -> None:
        if self.watch is None:
            return

        action = _user_action(session, event)
        if action is not None:
            self.watch(action)

    def _shown(self, listed: list[dict[str, Any]], order: list[str], current: str | None) -> dict[str, Any]:
        alive = {target["id"]: target for target in listed}
        order[:] = [target_id for target_id in order if target_id in alive]
        order.extend(target_id for target_id in alive if target_id not in order)

        if self.follow is None:
            return alive[order[-1]]

        wanted = self.follow()
        if wanted in alive:
            return alive[wanted]
        return alive[current] if current in alive else alive[order[-1]]


def _user_action(cdp: Any, event: dict[str, Any]) -> str | None:
    kind = event["type"]
    if kind == "mouse":
        return _clicked(cdp, event["x"], event["y"]) if event["event"] == "mousePressed" else None
    if kind == "key":
        if event["event"] == "keyUp":
            return None
        return PRESSED_KEY.format(key=event["key"]) if event["key"] in NAMED_KEYS else TYPED

    if kind == "wheel":
        return SCROLLED
    if kind == "text":
        return PASTED
    return NAVIGATION_ACTIONS[kind]


def _clicked(cdp: Any, x: float, y: float) -> str:
    at = {"x": round(x), "y": round(y)}
    try:
        found = _element_at(cdp, at)
    except CdpError as exc:
        return CLICKED_UNREAD.format(**at, reason=exc)
    finally:
        cdp.post("Runtime.releaseObjectGroup", {"objectGroup": USER_GROUP})

    if found is None:
        return CLICKED_EMPTY.format(**at)
    return CLICKED.format(element=Element(**found).describe())


def _element_at(cdp: Any, at: dict[str, int]) -> dict[str, Any] | None:
    hit = cdp.send("DOM.getNodeForLocation", {**at, "ignorePointerEventsNone": True}, DESCRIBE_SECONDS)
    node = cdp.send(
        "DOM.resolveNode", {"backendNodeId": hit["backendNodeId"], "objectGroup": USER_GROUP}, DESCRIBE_SECONDS
    )
    found = cdp.send(
        "Runtime.callFunctionOn",
        {
            "objectId": node["object"]["objectId"],
            "functionDeclaration": NODE_SCRIPT,
            "arguments": [{"value": {**at, "nameChars": NAME_CHARS, "valueChars": VALUE_CHARS}}],
            "returnByValue": True,
        },
        DESCRIBE_SECONDS,
    )
    return found["result"].get("value")


class _Asker:
    def __init__(self) -> None:
        self._session: Session | None = None
        self._request: int | None = None
        self._checked_at = 0.0
        self._typing_since: float | None = None
        self._still: tuple[str, float] | None = None

    def asks(self, session: Session, url: str, applies: AsksOn) -> bool:
        if session is not self._session:
            self._session, self._request = session, None

        if self._request is None:
            if time.monotonic() - self._checked_at >= ASK_CHECK_SECONDS:
                self._checked_at = time.monotonic()
                self._request = session.request("Runtime.evaluate", ASK_CHECK)
            return False

        if not session.replied(self._request):
            return False
        found = session.result(self._request)
        self._request = None
        if found is None or "exceptionDetails" in found:
            return False
        return self._judge(url, found["result"]["value"], applies)

    def _judge(self, url: str, page: dict[str, Any], applies: AsksOn) -> bool:
        if not applies(url) or not page["ready"]:
            self._typing_since, self._still = None, None
            return False

        now = time.monotonic()
        if self._still is None or self._still[0] != url:
            self._still = (url, now)
        if not page.get("typing"):
            self._typing_since = None
        elif self._typing_since is None:
            self._typing_since = now
        typing = self._typing_since is not None and now - self._typing_since >= ASK_TYPING_SECONDS
        return typing or now - self._still[1] >= ASK_STILL_SECONDS


class _View:
    def __init__(self, publish: Callable[[dict[str, Any]], None]) -> None:
        self.session: Session | None = None
        self.target_id: str | None = None
        self.url = ""
        self.casting = False
        self.framed_at = 0.0
        self._publish = publish
        self._cast_at: float | None = None
        self._snapshot: tuple[int, int] | None = None
        self._started: int | None = None
        self._probe: tuple[int, float] | None = None
        self._probed_at = 0.0
        self._acks: list[int] = []
        self._latest: dict[str, Any] | None = None
        self._shown: dict[str, Any] | None = None
        self._shown_at = 0.0

    def attach(self, target: dict[str, Any]) -> None:
        self.detach()
        self.session = Session(target)
        self.target_id = target["id"]

    def attach_session(self) -> Session:
        if self.session is None:
            raise CdpError("No page is attached.")
        return self.session

    def detach(self) -> None:
        if self.session is not None:
            self.session.close()
        self.session = None
        self.target_id = None
        self.casting = False
        self._cast_at = None
        self._snapshot = None
        self._started = None
        self._probe = None
        self._acks.clear()
        self._latest = None
        self._shown = None

    def stuck(self, seconds: float) -> bool:
        now = time.monotonic()
        starved = self._cast_at is not None and now - self._cast_at >= seconds
        unanswered = self._probe is not None and now - self._probe[1] >= seconds
        return self.casting and (starved or unanswered)

    def probe(self) -> None:
        if not self.casting:
            return

        session = self.attach_session()
        if self._probe is not None:
            if not session.replied(self._probe[0]):
                return
            session.result(self._probe[0])
            self._probe = None

        if time.monotonic() - self._probed_at >= PROBE_SECONDS:
            self._probed_at = time.monotonic()
            self._probe = (session.request("Runtime.evaluate", PROBE), self._probed_at)

    def cast(self, wanted: bool) -> None:
        if wanted == self.casting:
            return

        session = self.attach_session()
        if not wanted:
            session.post("Page.stopScreencast")
            self._forget(session)
            self.casting = False
            self._cast_at = None
            self._acks.clear()
            self._latest = None
            return

        self._started = session.request("Page.startScreencast", SCREENCAST)
        self.casting = True
        self._cast_at = time.monotonic()
        self._snapshot = (session.request("Page.captureScreenshot", SNAPSHOT), session.request("Page.getLayoutMetrics"))

    def take(self, events: list[dict[str, Any]]) -> None:
        self._check_started()
        self._take_snapshot()
        for event in events:
            if event["method"] != "Page.screencastFrame":
                continue

            frame = event["params"]
            self._acks.append(frame["sessionId"])
            meta = frame["metadata"]
            self._framed({"data": frame["data"], "width": meta["deviceWidth"], "height": meta["deviceHeight"]})

    def _forget(self, session: Session) -> None:
        if self._snapshot is not None:
            for message_id in self._snapshot:
                session.drop(message_id)
        if self._started is not None:
            session.drop(self._started)
        self._snapshot, self._started = None, None

    def _check_started(self) -> None:
        session = self.attach_session()
        if self._started is None or not session.replied(self._started):
            return

        started, self._started = self._started, None
        if session.result(started) is None:
            raise CdpError(SCREENCAST_REFUSED)

    def _take_snapshot(self) -> None:
        session = self.attach_session()
        if self._snapshot is None or not all(session.replied(message_id) for message_id in self._snapshot):
            return

        shot_id, metrics_id = self._snapshot
        self._snapshot = None
        shot, metrics = session.result(shot_id), session.result(metrics_id)
        if shot is None or metrics is None or self._latest is not None:
            return

        view = metrics["cssVisualViewport"]
        self._framed({"data": shot["data"], "width": view["clientWidth"], "height": view["clientHeight"]})

    def _framed(self, picture: dict[str, Any]) -> None:
        self.framed_at = time.monotonic()
        self._cast_at = None
        self._latest = {**picture, "url": self.url}

    def locate(self, url: str) -> None:
        if url == self.url:
            return

        self.url = url
        if self._latest is not None:
            self._latest["url"] = url
        elif self._shown is not None:
            self._latest = {**self._shown, "url": url}

    def flush(self) -> None:
        if self._latest is None or time.monotonic() - self._shown_at < FRAME_INTERVAL_SECONDS:
            return

        self._publish(self._latest)
        self._shown, self._latest = self._latest, None
        self._shown_at = time.monotonic()
        session = self.attach_session()
        while self._acks:
            session.post("Page.screencastFrameAck", {"sessionId": self._acks.pop(0)})


def _number(event: dict[str, Any], key: str, kind: type = float) -> Any:
    value = event.get(key, 0)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ScreenError(f"Input {key} must be a number.")
    return kind(value)


def _checked(event: dict[str, Any]) -> dict[str, Any]:
    kind = event.get("type")
    if kind == "mouse" and event.get("event") in MOUSE_EVENTS and event.get("button", "none") in BUTTONS:
        return {
            "type": kind,
            "event": event["event"],
            "x": _number(event, "x"),
            "y": _number(event, "y"),
            "button": event.get("button", "none"),
            "buttons": _number(event, "buttons", int),
            "clickCount": _number(event, "clickCount", int),
            "modifiers": _number(event, "modifiers", int),
        }

    if kind == "wheel":
        return {
            "type": kind,
            "x": _number(event, "x"),
            "y": _number(event, "y"),
            "dx": _number(event, "dx"),
            "dy": _number(event, "dy"),
        }

    if kind in NAVIGATION:
        return {"type": kind}
    if kind == "key" and event.get("event") in KEY_EVENTS:
        commands = event.get("commands") or []
        if not isinstance(commands, list):
            raise ScreenError("Input commands must be a list.")

        return {
            "type": kind,
            "event": event["event"],
            "key": str(event.get("key", "")),
            "code": str(event.get("code", "")),
            "keyCode": _number(event, "keyCode", int),
            "modifiers": _number(event, "modifiers", int),
            "text": str(event["text"]) if event.get("text") else None,
            "commands": [c for c in commands if c in COMMANDS],
        }

    if kind == "text" and isinstance(event.get("text"), str):
        return {"type": kind, "text": event["text"][:MAX_TEXT_CHARS]}
    raise ScreenError(f"Unknown input: {kind}")


def _apply(cdp: Any, event: dict[str, Any]) -> None:
    kind = event["type"]
    if kind == "mouse":
        cdp.post(
            "Input.dispatchMouseEvent",
            {**{k: v for k, v in event.items() if k not in ("type", "event")}, "type": event["event"]},
        )
    elif kind == "wheel":
        cdp.post(
            "Input.dispatchMouseEvent",
            {"type": "mouseWheel", "x": event["x"], "y": event["y"], "deltaX": event["dx"], "deltaY": event["dy"]},
        )
    elif kind == "key":
        params: dict[str, Any] = {
            "type": event["event"],
            "key": event["key"],
            "code": event["code"],
            "windowsVirtualKeyCode": event["keyCode"],
            "modifiers": event["modifiers"],
        }
        if event["text"]:
            params["text"] = params["unmodifiedText"] = event["text"]
        if event["commands"]:
            params["commands"] = event["commands"]
        cdp.post("Input.dispatchKeyEvent", params)
    elif kind == "text":
        cdp.post("Input.insertText", {"text": event["text"]})
    elif kind in NAVIGATION:
        cdp.post(*NAVIGATION[kind])


_screens: dict[Key, Screen] = {}
_lock = threading.Lock()


def open_screen(key: Key, width: int, height: int, boost: bool) -> Screen:
    screen = Screen(width, height, boost)
    with _lock:
        _screens[key] = screen
    screen.start()
    return screen


def close_screen(key: Key, screen: Screen) -> None:
    screen.stop()
    with _lock:
        if _screens.get(key) is screen:
            del _screens[key]


def find_screen(key: Key) -> Screen | None:
    with _lock:
        return _screens.get(key)
