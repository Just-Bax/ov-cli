from __future__ import annotations

import threading
import time
from typing import Any

from playwright.sync_api import BrowserContext, Frame, Page, Request
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from ov.browser.dialogs import Dialogs
from ov.browser.model import BrowserError, Tab
from ov.browser.scripts import SETTLED_SCRIPT

NAV_TIMEOUT_MS = 45_000
ANSWER_TIMEOUT_MS = 20_000
MS_PER_SECOND = 1000
CLICK_TIMEOUT_MS = 5_000
ACTION_PAUSE_MS = 150
IDLE_LOOP_MS = 40
SETTLE_POLL_MS = 200
QUIET_SECONDS = 0.5
STALE_LOADER_SECONDS = 3
LONG_REQUEST_SECONDS = 10
CHECK_TIMEOUT_MS = 1000
LOADING = "loading"
SCREENSHOT_QUALITY = 70
NAVIGATED = ("Execution context was destroyed", "Cannot find context", "Frame was detached")
CLOSED = "The browser has closed."
ONLY_TAB = "This is the only tab; close the browser instead."
BUSY_PAGE = (
    "The page did not answer within {seconds}s: its scripts are still busy, which happens while the site is slow. "
    "Wait with browser_wait, then look again; opening the page again starts the slow load over."
)


def viewport(page: Page) -> dict[str, int]:
    size = page.viewport_size
    if size is None:
        raise BrowserError("The browser page has no screen size.")
    return size


def busy_page() -> BrowserError:
    return BrowserError(BUSY_PAGE.format(seconds=ANSWER_TIMEOUT_MS // MS_PER_SECOND))


def rest(page: Page, ms: float) -> None:
    try:
        page.wait_for_timeout(ms)
    except PlaywrightError:
        if not page.is_closed():
            raise


def evaluate(frame: Frame, script: str, arg: Any = None) -> Any:
    try:
        return frame.evaluate(script, arg)
    except PlaywrightError as exc:
        if not any(hint in str(exc) for hint in NAVIGATED):
            raise

    frame.page.wait_for_load_state("load", timeout=NAV_TIMEOUT_MS)
    return frame.evaluate(script, arg)


class Pages:
    def __init__(self, context: BrowserContext, size: dict[str, int], dialogs: Dialogs) -> None:
        self._context = context
        self._size = dict(size)
        self._dialogs = dialogs
        self._refs: set[str] = set()
        self._tabs: list[Page] = []
        self._active: Page | None = None
        self._targets: dict[Page, str] = {}
        self._requests: dict[Request, tuple[Page, float, bool]] = {}
        self._activity: dict[Page, float] = {}
        self.changed = True

        context.on("page", self._track)
        context.on("request", self._requested)
        context.on("requestfinished", self._answered)
        context.on("requestfailed", self._answered)

        for page in context.pages:
            self._track(page)

    @property
    def page(self) -> Page:
        if self._active is None:
            self._context.new_page()
        if self._active is None:
            raise BrowserError(CLOSED)
        return self._active

    def _track(self, page: Page) -> None:
        session = self._context.new_cdp_session(page)
        self._targets[page] = session.send("Target.getTargetInfo")["targetInfo"]["targetId"]
        session.detach()

        self._tabs.append(page)
        self._active = page
        self._activity[page] = time.monotonic()
        self.changed = True
        page.on("close", self._forget)
        page.on("load", self._loaded)
        page.on("dialog", self._dialogs.hold)
        if page.viewport_size != self._size:
            page.set_viewport_size(self._size)

    def _loaded(self, _: Page) -> None:
        self.changed = True

    def _requested(self, request: Request) -> None:
        if request.service_worker is not None:
            return

        try:
            frame = request.frame
        except PlaywrightError:
            if request.is_navigation_request():
                return
            raise

        now = time.monotonic()
        navigating = request.is_navigation_request() and frame.parent_frame is None
        self._requests[request] = (frame.page, now, navigating)
        self._activity[frame.page] = now

    def _answered(self, request: Request) -> None:
        found = self._requests.pop(request, None)
        if found is not None:
            self._activity[found[0]] = time.monotonic()

    def _forget(self, page: Page) -> None:
        self._tabs = [t for t in self._tabs if t is not page]
        self._targets.pop(page, None)
        self._activity.pop(page, None)
        self._requests = {request: entry for request, entry in self._requests.items() if entry[0] is not page}
        self.changed = True

        if self._active is not page:
            return

        opener = page.opener()
        self._active = opener if opener in self._tabs else (self._tabs[-1] if self._tabs else None)

    def _tab(self, index: int) -> Page:
        if not 1 <= index <= len(self._tabs):
            raise BrowserError(f"There is no tab {index}; there are {len(self._tabs)}.")
        return self._tabs[index - 1]

    def tabs(self) -> list[Tab]:
        return [
            Tab(index, page.title(), page.url, page is self._active)
            for index, page in enumerate(self._tabs, start=1)
            if not page.is_closed()
        ]

    def switch(self, index: int) -> None:
        self._active = self._tab(index)
        self._refs = set()
        self._active.bring_to_front()
        self.changed = True

    def close_tab(self, index: int) -> None:
        if len(self._tabs) == 1:
            raise BrowserError(ONLY_TAB)
        self._tab(index).close()

    def active_target(self) -> str:
        return self._targets[self.page]

    def screenshot(self) -> bytes:
        try:
            return self.page.screenshot(type="jpeg", quality=SCREENSHOT_QUALITY, timeout=ANSWER_TIMEOUT_MS)
        except PlaywrightTimeout:
            raise busy_page() from None

    def where(self) -> tuple[str, str]:
        page = self.page
        return page.title(), page.url

    def resize(self, width: int, height: int) -> None:
        size = {"width": width, "height": height}
        if size == self._size:
            return

        self._size = size
        for page in self._tabs:
            if not page.is_closed():
                page.set_viewport_size(self._size)

    def idle(self) -> None:
        rest(self.page, IDLE_LOOP_MS)

    def after_dialog(self) -> None:
        self._after()

    def _after(self) -> None:
        rest(self.page, ACTION_PAUSE_MS)

    def settle(self, seconds: float, stop: threading.Event) -> bool:
        deadline = time.monotonic() + seconds
        while not self._settled():
            if stop.is_set() or time.monotonic() >= deadline:
                return False
            rest(self.page, SETTLE_POLL_MS)

        return True

    def _network(self, page: Page) -> tuple[float, bool]:
        now = time.monotonic()
        pending = [(started, navigating) for owner, started, navigating in self._requests.values() if owner is page]
        if any(navigating or now - started < LONG_REQUEST_SECONDS for started, navigating in pending):
            return 0.0, True
        return now - self._activity[page], bool(pending)

    def _state(self, frame: Frame) -> dict[str, Any] | None:
        try:
            handle = frame.wait_for_function(SETTLED_SCRIPT, timeout=CHECK_TIMEOUT_MS)
            state = handle.json_value()
            handle.dispose()
        except PlaywrightTimeout:
            return None
        except PlaywrightError as exc:
            if any(hint in str(exc) for hint in NAVIGATED):
                return None
            raise

        return state

    def _settled(self) -> bool:
        page = self.page
        quiet, pending = self._network(page)
        if quiet < QUIET_SECONDS:
            return False

        main = self._state(page.main_frame)
        if main is None or main["state"] == LOADING:
            return False

        children = [self._state(f) for f in page.frames if f.parent_frame is not None and not f.is_detached()]
        loaders = main["loaders"] or any(child["loaders"] for child in children if child is not None)
        return not loaders or (not pending and quiet >= STALE_LOADER_SECONDS)
