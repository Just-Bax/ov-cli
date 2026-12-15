from __future__ import annotations

import base64
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from ov.agent.storage import db
from ov.agent.tools.base import Handler, ToolContext, serial
from ov.browser.model import BrowserError, DialogOpen, Tab, View
from ov.browser.pilot import Pilot

OFF_SITE = "Stayed on this page: the browser only opens this site, so it did not go to {urls}."
TABS_NOTE = "Tabs: the page opened more windows. You see the shown one; switch or close them with browser_tab."
LOADING_NOTE = "The page is still loading; wait or look again if parts are missing."
DIALOG_OPEN = (
    'The page is showing a {kind}: "{message}". It waits until the {kind} is answered: answer it with browser_dialog.'
)
SCREENSHOT_NOTE = "Screenshot attached: {width}x{height}; its pixels are the x and y the browser tools take."
SETTLE_STEP_SECONDS = 1
SHOW_WAIT_SECONDS = 1
WAIT_LIMIT_SECONDS = 120
MS_PER_SECOND = 1000
KEEP_WAITING = "Keep waiting"
STOP_WAITING = "Stop waiting"
WAITED = "Waited {seconds}s for the page to finish loading."
WENT_ON = (
    "After {seconds}s the user stopped waiting and went on with the page as it is; it may still be loading. Look "
    "before you act on it, and do not open it again."
)
USER_SAID = (
    'The page was still loading after {seconds}s. Asked whether to keep waiting, the user said: "{answer}". Do what '
    "they said."
)
NOT_SETTLED = "Could not tell whether the page finished loading: {reason}"
STILL_LOADING = "{host} is still loading after {minutes} minutes. Keep waiting?"


def _tabs(tabs: list[Tab]) -> str:
    if len(tabs) < 2:
        return ""
    lines = [f"[{t.index}] {t.title or '(untitled)'} | {t.url}{' (shown)' if t.active else ''}" for t in tabs]
    return f"\n\n{TABS_NOTE}\n" + "\n".join(lines)


@dataclass(frozen=True)
class Settled:
    go_on: bool
    note: str
    said: bool = False


def _keep_waiting(ctx: ToolContext, pilot: Pilot, waited: float) -> str:
    host = urlsplit(pilot.base_url).hostname
    question = {
        "header": "Page",
        "question": STILL_LOADING.format(host=host, minutes=round(waited / 60)),
        "options": [
            {"label": KEEP_WAITING, "description": "Wait another two minutes for the page"},
            {"label": STOP_WAITING, "description": "Go on with the page as it is"},
        ],
        "multiple": False,
    }
    return ctx.ask_user([question])[0]


def _waited(started: float) -> int:
    return round(time.monotonic() - started)


def settle(ctx: ToolContext, pilot: Pilot) -> Settled:
    stop = ctx.browser.wait_stop()
    started = time.monotonic()
    limit = WAIT_LIMIT_SECONDS
    shown = False
    try:
        while not pilot.settle(SETTLE_STEP_SECONDS, stop):
            ctx.cancel.check()
            if stop.is_set():
                return Settled(True, WENT_ON.format(seconds=_waited(started)))

            if not shown and time.monotonic() - started >= SHOW_WAIT_SECONDS:
                ctx.browser.show_wait(db.now_ms() - _waited(started) * MS_PER_SECOND)
                shown = True

            if time.monotonic() - started >= limit:
                answer = _keep_waiting(ctx, pilot, time.monotonic() - started)
                if answer == STOP_WAITING:
                    return Settled(True, WENT_ON.format(seconds=_waited(started)))
                if answer != KEEP_WAITING:
                    return Settled(False, USER_SAID.format(seconds=_waited(started), answer=answer), said=True)
                limit = time.monotonic() - started + WAIT_LIMIT_SECONDS
    finally:
        if shown:
            ctx.browser.end_wait()

    waited = _waited(started)
    return Settled(True, WAITED.format(seconds=waited) if waited >= SHOW_WAIT_SECONDS else "")


def settle_after(ctx: ToolContext, pilot: Pilot) -> Settled:
    try:
        return settle(ctx, pilot)
    except DialogOpen as exc:
        return Settled(False, dialog_note(exc))
    except BrowserError as exc:
        return Settled(False, NOT_SETTLED.format(reason=exc))


def render(view: View) -> str:
    loading = f"\n{LOADING_NOTE}" if view.loading else ""
    return f"{view.title}\n{view.url}\nScreen {view.width}x{view.height}{loading}{_tabs(view.tabs)}\n\n{view.tree}"


def dialog_note(exc: DialogOpen) -> str:
    return DIALOG_OPEN.format(kind=exc.dialog.kind, message=exc.dialog.message)


def attach(ctx: ToolContext, pilot: Pilot) -> bool:
    if not ctx.vision:
        return False
    data = base64.b64encode(pilot.screenshot()).decode()
    ctx.attach_image(f"browser-{serial()}.jpg", f"data:image/jpeg;base64,{data}")
    return True


def result(pilot: Pilot, done: str) -> str:
    title, url = pilot.where()
    lines = [done, f"Now: {title} | {url}"]
    blocked = pilot.take_blocked()
    if blocked:
        lines.append(OFF_SITE.format(urls=", ".join(blocked)))
    return "\n".join(lines) + _tabs(pilot.tabs())


def look(ctx: ToolContext, pilot: Pilot, screenshot: bool) -> str:
    waited = settle(ctx, pilot)
    view = pilot.snapshot()
    ctx.browser.saw(f"{view.url}\n{view.tree}")
    page = "\n\n".join(part for part in (waited.note, render(view)) if part)
    if not screenshot or not attach(ctx, pilot):
        return page
    return f"{page}\n\n{SCREENSHOT_NOTE.format(width=view.width, height=view.height)}"


def reported(action: Handler) -> Handler:
    def wrapped(args: dict[str, Any], ctx: ToolContext) -> str:
        done = action(args, ctx)
        pilot = ctx.browser.pilot()
        waited = settle_after(ctx, pilot)
        return "\n".join(part for part in (result(pilot, done), waited.note) if part)

    return wrapped


def dialog_aware(handler: Handler) -> Handler:
    def wrapped(args: dict[str, Any], ctx: ToolContext) -> str:
        try:
            return handler(args, ctx)
        except DialogOpen as exc:
            return dialog_note(exc)

    return wrapped
