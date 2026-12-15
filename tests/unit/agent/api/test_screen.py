from __future__ import annotations

import pytest


def test_bad_sign_in_input_is_refused():
    from ov.agent.api.screen import ScreenError, _checked

    assert _checked({"type": "mouse", "event": "mousePressed", "x": 3, "y": 4, "button": "left"})["x"] == 3.0

    for bad in (
        {"type": "mouse", "event": "mousePressed", "x": "a", "y": 1},
        {"type": "wheel", "x": 1, "y": 1, "dx": None},
        {"type": "key", "event": "keyDown", "keyCode": "13"},
        {"type": "eval"},
    ):
        with pytest.raises(ScreenError):
            _checked(bad)


LOGIN = {"id": "t1", "type": "page", "url": "https://acme.onevizion.test/Login.do", "webSocketDebuggerUrl": "ws://t1"}
HOME = {"id": "t2", "type": "page", "url": "https://acme.onevizion.test/Home.do", "webSocketDebuggerUrl": "ws://t2"}
SNAPSHOT_REPLIES = {
    "Page.startScreencast": {},
    "Page.captureScreenshot": {"data": "c25hcA=="},
    "Page.getLayoutMetrics": {"cssVisualViewport": {"clientWidth": 800, "clientHeight": 600}},
    "Runtime.evaluate": {"result": {"type": "number", "value": 0}},
}


class _Browser:
    def __init__(
        self,
        screen,
        *,
        loops: int = 3,
        busy: bool = False,
        broken: int = 0,
        refused: bool = False,
        no_cast: bool = False,
    ) -> None:
        self.screen = screen
        self.loops = loops
        self.busy = busy
        self.broken = broken
        self.refused = refused
        self.no_cast = no_cast
        self.sessions: list[_Session] = []

    def session(self, target):
        if len(self.sessions) < self.broken:
            from ov.browser.cdp import CdpError

            self.sessions.append(None)
            raise CdpError("Could not attach to the page")

        opened = _Session(target, self)
        self.sessions.append(opened)
        return opened


class _Session:
    def __init__(self, target, browser: _Browser) -> None:
        self.target_id = target["id"]
        self.browser = browser
        self.sent: list[str] = []
        self.replies: dict[int, dict] = {}

    def send(self, method, params=None, timeout=0):
        self.sent.append(method)
        return {}

    def post(self, method, params=None):
        self.sent.append(method)

    def request(self, method, params=None):
        self.sent.append(method)
        refused = (self.browser.refused and method == "Page.captureScreenshot") or (
            self.browser.no_cast and method == "Page.startScreencast"
        )
        if refused or not self.browser.busy:
            self.replies[len(self.sent)] = None if refused else SNAPSHOT_REPLIES[method]
        return len(self.sent)

    def drop(self, message_id):
        self.replies.pop(message_id, None)
        self.dropped = [*getattr(self, "dropped", []), message_id]

    def replied(self, message_id):
        return message_id in self.replies

    def result(self, message_id):
        return self.replies.pop(message_id)

    def events(self, timeout):
        self.browser.loops -= 1
        if self.browser.loops <= 0:
            self.browser.screen.stop()
        return []

    def close(self):
        pass


def _mirrored(monkeypatch, targets=(LOGIN,), viewers: int = 1, follow=None, **browser):
    from ov.agent.api import screen as module

    monkeypatch.setattr(module, "ATTACH_RETRY_SECONDS", 0)
    shown = module.Screen(800, 600, False)
    shown.follow = follow
    fake = _Browser(shown, **browser)
    monkeypatch.setattr(module, "Session", fake.session)
    monkeypatch.setattr(module, "pages", lambda port: list(targets))
    shown._viewers = viewers
    shown._mirror()
    return shown, fake


def test_a_viewer_gets_the_current_picture_at_once(monkeypatch):
    shown, fake = _mirrored(monkeypatch)

    assert fake.sessions[0].sent[:3] == ["Page.startScreencast", "Page.captureScreenshot", "Page.getLayoutMetrics"]
    assert shown.frame == {"data": "c25hcA==", "url": LOGIN["url"], "width": 800, "height": 600}


def test_nothing_is_cast_while_nobody_watches(monkeypatch):
    shown, fake = _mirrored(monkeypatch, viewers=0)

    assert "Page.startScreencast" not in fake.sessions[0].sent
    assert shown.frame is None


def test_a_busy_page_is_explained_instead_of_holding_the_screen(monkeypatch):
    from ov.agent.api import screen as module

    monkeypatch.setattr(module, "NOTE_AFTER_SECONDS", 0)
    shown, fake = _mirrored(monkeypatch, busy=True)

    assert shown.frame is None and shown.note == module.BUSY_NOTE
    assert fake.loops <= 0


def test_a_refused_first_picture_keeps_the_page_attached(monkeypatch):
    shown, fake = _mirrored(monkeypatch, refused=True)

    assert len(fake.sessions) == 1 and shown.frame is None


def test_a_page_that_refuses_its_picture_ends_the_screen_with_the_reason(monkeypatch):
    from ov.agent.api import screen as module
    from ov.browser.cdp import CdpError

    with pytest.raises(CdpError, match="refused to send its picture"):
        _mirrored(monkeypatch, no_cast=True, loops=module.ATTACH_ATTEMPTS * 2)


def test_a_page_that_keeps_refusing_to_attach_ends_the_screen(monkeypatch):
    from ov.agent.api import screen as module
    from ov.browser.cdp import CdpError

    with pytest.raises(CdpError, match="Could not attach"):
        _mirrored(monkeypatch, broken=module.ATTACH_ATTEMPTS)


def test_stopping_the_picture_forgets_the_requests_still_waiting():
    from ov.agent.api.screen import _View

    view = _View(lambda frame=None: None)
    view.session = _Session(LOGIN, _Browser(None, busy=True))

    view.cast(True)
    view.cast(False)

    assert len(view.session.dropped) == 3


def test_a_tab_list_that_fails_once_does_not_close_the_screen(monkeypatch):
    from ov.agent.api import screen as module
    from ov.browser.cdp import CdpError

    answers = iter([CdpError("slow"), [LOGIN]])

    def flaky(port):
        answer = next(answers, [LOGIN])
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(module, "ATTACH_RETRY_SECONDS", 0)
    shown = module.Screen(800, 600, False)
    fake = _Browser(shown)
    monkeypatch.setattr(module, "Session", fake.session)
    monkeypatch.setattr(module, "pages", flaky)
    shown._viewers = 1
    shown._mirror()

    assert shown.frame is not None


def test_a_page_that_cannot_be_attached_is_attached_again(monkeypatch):
    shown, fake = _mirrored(monkeypatch, broken=2)

    assert fake.sessions[:2] == [None, None] and fake.sessions[2].target_id == "t1"
    assert shown.frame is not None


@pytest.mark.parametrize(("follow", "shown_id"), [(None, "t2"), (lambda: "t1", "t1"), (lambda: "gone", "t2")])
def test_the_screen_shows_the_page_the_agent_works_on_or_the_newest(monkeypatch, follow, shown_id):
    _, fake = _mirrored(monkeypatch, targets=(LOGIN, HOME), follow=follow)

    assert fake.sessions[0].target_id == shown_id


def test_casting_stops_when_the_last_viewer_leaves():
    from ov.agent.api.screen import _View

    view = _View(lambda frame=None: None)
    view.session = _Session(LOGIN, _Browser(None))

    view.cast(True)
    view.cast(True)
    view.cast(False)
    assert view.session.sent.count("Page.startScreencast") == 1
    assert view.session.sent[-1] == "Page.stopScreencast"


class _DescribingCdp:
    def __init__(self, found) -> None:
        self.found = found
        self.sent: list[str] = []

    def post(self, method, params=None):
        self.sent.append(method)

    def send(self, method, params=None, timeout=0):
        self.sent.append(method)
        if method == "DOM.getNodeForLocation":
            return {"backendNodeId": 7}
        if method == "DOM.resolveNode":
            return {"object": {"objectId": "o1"}}
        if method == "Runtime.callFunctionOn":
            return {"result": {"value": self.found}}
        return {}


SAVE = {"role": "button", "name": "Save", "value": "", "area": "Edit", "disabled": False, "x": 3, "y": 4}


@pytest.mark.parametrize(
    ("event", "found", "action"),
    [
        ({"type": "mouse", "event": "mousePressed", "x": 3.2, "y": 4.4}, SAVE, 'clicked button "Save" in "Edit"'),
        ({"type": "mouse", "event": "mousePressed", "x": 3, "y": 4}, None, "clicked empty space at (3, 4)"),
        ({"type": "mouse", "event": "mouseMoved", "x": 3, "y": 4}, SAVE, None),
        ({"type": "key", "event": "keyDown", "key": "a"}, None, "typed on the keyboard"),
        ({"type": "key", "event": "rawKeyDown", "key": "Enter"}, None, "pressed Enter"),
        ({"type": "key", "event": "keyUp", "key": "a"}, None, None),
        ({"type": "wheel"}, None, "scrolled"),
        ({"type": "text", "text": "x"}, None, "pasted text"),
        ({"type": "back"}, None, "went back a page"),
        ({"type": "reload"}, None, "reloaded the page"),
    ],
)
def test_what_the_user_does_on_the_screen_is_put_in_words(event, found, action):
    from ov.agent.api.screen import _user_action

    cdp = _DescribingCdp(found)
    assert _user_action(cdp, event) == action
    if event.get("event") == "mousePressed":
        assert cdp.sent[-1] == "Runtime.releaseObjectGroup"


def test_reload_is_an_input_the_screen_takes():
    from ov.agent.api.screen import _apply, _checked

    cdp = _DescribingCdp(None)
    _apply(cdp, _checked({"type": "reload"}))
    assert cdp.sent == ["Page.reload"]


LOGIN_URL = "https://acme.onevizion.test/Login.do"
HOME_URL = "https://acme.onevizion.test/Home.do"


def _on_login_page(url):
    return url == LOGIN_URL


def _judged(monkeypatch, checks):
    from ov.agent.api import screen as module

    asker = module._Asker()
    answers = []
    for at, url, page in checks:
        monkeypatch.setattr(module.time, "monotonic", lambda at=at: at)
        answers.append(asker._judge(url, page, _on_login_page))
    return answers


def test_a_login_form_that_stays_asks_for_the_user(monkeypatch):
    form = {"ready": True, "typing": True}

    assert _judged(monkeypatch, [(0.0, LOGIN_URL, form), (0.5, LOGIN_URL, form), (1.0, LOGIN_URL, form)]) == [
        False,
        False,
        True,
    ]


def test_a_form_that_flashes_past_during_single_sign_on_does_not_ask(monkeypatch):
    form, redirecting = {"ready": True, "typing": True}, {"ready": False, "typing": False}

    assert _judged(monkeypatch, [(0.0, LOGIN_URL, form), (0.5, LOGIN_URL, redirecting), (1.0, HOME_URL, form)]) == [
        False,
        False,
        False,
    ]


def test_a_page_that_sits_still_asks_for_the_user(monkeypatch):
    picker = {"ready": True, "typing": False}

    answers = _judged(monkeypatch, [(0.0, LOGIN_URL, picker), (2.0, LOGIN_URL, picker), (2.6, LOGIN_URL, picker)])

    assert answers == [False, False, True]


def test_a_signed_in_page_never_asks(monkeypatch):
    form = {"ready": True, "typing": True}

    assert not any(_judged(monkeypatch, [(t, HOME_URL, form) for t in (0.0, 1.0, 5.0)]))


class _Wire:
    def __init__(self) -> None:
        self.sent = b""

    def write(self, data: bytes) -> None:
        self.sent += data

    def flush(self) -> None:
        pass


class _Handler:
    def __init__(self) -> None:
        self.wfile = _Wire()

    def send_response(self, code) -> None:
        pass

    def send_header(self, name, value) -> None:
        pass

    def end_headers(self) -> None:
        pass


def test_the_sign_in_card_hears_once_that_the_page_needs_the_user():
    from ov.agent.api import screen as module
    from ov.agent.api.streams import stream_asks

    shown = module.Screen(800, 600, False)
    shown.asking = True
    h = _Handler()

    stream_asks(h, shown)

    assert h.wfile.sent.decode().count("event: ask") == 1 and 'data: {"data"' not in h.wfile.sent.decode()


def test_the_sign_in_card_hears_why_the_sign_in_browser_closed():
    from ov.agent.api import screen as module
    from ov.agent.api.streams import stream_asks

    shown = module.Screen(800, 600, False)
    shown.closed, shown.failure = True, "The browser did not start."
    h = _Handler()

    stream_asks(h, shown)

    assert "event: end" in h.wfile.sent.decode() and "did not start" in h.wfile.sent.decode()


def test_a_screen_that_fails_after_showing_a_picture_says_why(monkeypatch):
    from ov.agent.api import screen as module
    from ov.browser.cdp import CdpError

    shown = module.Screen(800, 600, False)
    shown.frame = {"data": "c25hcA==", "url": LOGIN["url"], "width": 800, "height": 600}
    monkeypatch.setattr(shown, "_started", lambda: True)

    def broken():
        raise CdpError("The page refused to send its picture.")

    monkeypatch.setattr(shown, "_mirror", broken)
    shown._run()

    assert shown.closed and shown.failure == "The page refused to send its picture."
