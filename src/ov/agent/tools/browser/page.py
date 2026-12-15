from __future__ import annotations

import base64
import time
from typing import Any
from urllib.parse import urlsplit

from ov.agent.storage import db
from ov.agent.tools.base import Handler, ToolContext, serial
from ov.browser.model import DialogOpen, Tab, View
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
USER_STOPPED = (
    "The user stopped the wait after {seconds}s; the page may still be loading. Look before you act on it, and do "
    "not open it again."
)
USER_ENDED = (
    "The page was still loading after {seconds}s and the user chose not to wait{said}. Do not open it again or try "
    "another way; tell the user what the page shows."
)
STILL_LOADING = "{host} is still loading after {minutes} minutes. Keep waiting?"


def _tabs(tabs: list[Tab]) -> str:
    if len(tabs) < 2:
        return ""
    lines = [f"[{t.index}] {t.title or '(untitled)'} | {t.url}{' (shown)' if t.active else ''}" for t in tabs]
    return f"\n\n{TABS_NOTE}\n" + "\n".join(lines)


def _keep_waiting(ctx: ToolContext, pilot: Pilot, waited: float) -> tuple[bool, str]:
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
    answer = ctx.ask_user([question])[0]
    return answer == KEEP_WAITING, answer


def settle(ctx: ToolContext, pilot: Pilot) -> tuple[bool, str]:
    stop = ctx.browser.wait_stop()
    started = time.monotonic()
    limit = WAIT_LIMIT_SECONDS
    shown = False
    try:
        while not pilot.settle(SETTLE_STEP_SECONDS, stop):
            ctx.cancel.check()
            waited = time.monotonic() - started
            if stop.is_set():
                return False, USER_STOPPED.format(seconds=round(waited))

            if not shown and waited >= SHOW_WAIT_SECONDS:
                ctx.browser.show_wait(db.now_ms() - round(waited * MS_PER_SECOND))
                shown = True

            if waited >= limit:
                keep, answer = _keep_waiting(ctx, pilot, waited)
                if not keep:
                    said = "" if answer == STOP_WAITING else f' and said: "{answer}"'
                    return False, USER_ENDED.format(seconds=round(waited), said=said)
                limit += WAIT_LIMIT_SECONDS
    finally:
        if shown:
            ctx.browser.end_wait()

    waited = time.monotonic() - started
    return True, WAITED.format(seconds=round(waited)) if waited >= SHOW_WAIT_SECONDS else ""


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
    _, waited = settle(ctx, pilot)
    view = pilot.snapshot()
    ctx.browser.saw(f"{view.url}\n{view.tree}")
    page = "\n\n".join(part for part in (waited, render(view)) if part)
    if not screenshot or not attach(ctx, pilot):
        return page
    return f"{page}\n\n{SCREENSHOT_NOTE.format(width=view.width, height=view.height)}"


def reported(action: Handler) -> Handler:
    def wrapped(args: dict[str, Any], ctx: ToolContext) -> str:
        done = action(args, ctx)
        pilot = ctx.browser.pilot()
        _, waited = settle(ctx, pilot)
        return "\n".join(part for part in (result(pilot, done), waited) if part)

    return wrapped


def dialog_aware(handler: Handler) -> Handler:
    def wrapped(args: dict[str, Any], ctx: ToolContext) -> str:
        try:
            return handler(args, ctx)
        except DialogOpen as exc:
            return dialog_note(exc)

    return wrapped
