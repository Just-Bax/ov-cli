from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer

import pytest

from ov.agent.api.screen import Screen
from ov.agent.tools import browser
from ov.browser.model import DialogOpen
from ov.browser.pilot import BrowserError, Pilot, Target
from ov.onevizion.login import browser_is_installed

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(not browser_is_installed(), reason="chromium is not installed for playwright"),
]

SCREEN = (800, 600)
WAIT_SECONDS = 5
SETTLE_SECONDS = 1
LOCALHOST = "127.0.0.1"


@dataclass
class Site:
    url: str = ""
    pages: dict[str, bytes] = field(default_factory=dict)
    redirects: dict[str, str] = field(default_factory=dict)
    delays: dict[str, float] = field(default_factory=dict)
    hits: list[str] = field(default_factory=list)


class Owner:
    def changed(self, change):
        pass

    def exited(self, pilot):
        pass


def _serve(site: Site) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = self.path.split("?")[0]
            site.hits.append(path)
            if path in site.redirects:
                self.send_response(302)
                self.send_header("Location", site.redirects[path])
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            time.sleep(site.delays.get(path, 0))
            body = site.pages.get(path)
            self.send_response(200 if body is not None else 404)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

    server = ThreadingHTTPServer((LOCALHOST, 0), Handler)
    site.url = f"http://{LOCALHOST}:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind((LOCALHOST, 0))
        return probe.getsockname()[1]


@pytest.fixture
def sites() -> Iterator[tuple[Site, Site]]:
    instance, other = Site(), Site()
    servers = [_serve(instance), _serve(other)]
    instance.pages["/"] = (
        f'<html><body><a href="{other.url}/away">Away</a>'
        '<input type="file" id="pick" multiple '
        "onchange=\"document.getElementById('got').textContent=[...this.files].map(f=>f.name).join(',')\">"
        '<span id="got"></span><button id="plain">Plain</button></body></html>'
    ).encode()
    instance.redirects["/sso"] = f"{other.url}/sso"
    other.redirects["/sso"] = f"{instance.url}/?signed=1"
    other.pages["/away"] = b"<html><body>away</body></html>"
    try:
        yield instance, other
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()


@pytest.fixture
def pilot(sites) -> Iterator[Pilot]:
    instance, _ = sites
    opened = Pilot(instance.url, {}, _free_port(), SCREEN, Owner(), boost=False)
    try:
        yield opened
    finally:
        opened.close()


def test_a_link_to_another_site_keeps_the_page_and_is_reported(sites, pilot):
    instance, other = sites
    pilot.goto(f"{instance.url}/")
    away = Target(locator="text=Away")
    pilot.click(away, pilot.aim(away).point, "left", 1, [])

    assert pilot.where()[1] == f"{instance.url}/"
    assert "/away" not in other.hits
    assert browser.OFF_SITE.format(urls=f"{other.url}/away") in browser._result(pilot, "Clicked.")


def test_going_to_another_site_directly_is_refused(sites, pilot):
    _, other = sites
    with pytest.raises(BrowserError, match="only opens"):
        pilot.goto(f"{other.url}/away")
    assert other.hits == []


def test_a_sign_in_redirect_through_another_site_gets_back(sites, pilot):
    instance, other = sites
    pilot.goto(f"{instance.url}/sso")
    assert pilot.where()[1] == f"{instance.url}/?signed=1"
    assert other.hits == ["/sso"] and pilot.take_blocked() == []


def test_a_file_field_takes_the_uploaded_files(sites, pilot, tmp_path):
    instance, _ = sites
    files = [tmp_path / "report.txt", tmp_path / "notes.txt"]
    for path in files:
        path.write_text("x")

    pilot.goto(f"{instance.url}/")
    field_target = Target(locator="#pick")
    pilot.upload(field_target, pilot.aim(field_target).point, [str(p) for p in files])
    pilot.wait_for("report.txt,notes.txt", "", "", WAIT_SECONDS)


def test_clicking_something_that_opens_no_file_picker_is_an_error(sites, pilot, tmp_path):
    instance, _ = sites
    path = tmp_path / "report.txt"
    path.write_text("x")

    pilot.goto(f"{instance.url}/")
    plain = Target(locator="#plain")
    with pytest.raises(BrowserError, match="did not open a file picker"):
        pilot.upload(plain, pilot.aim(plain).point, [str(path)])


def test_a_widget_preview_runs_inside_the_instance_with_its_session(sites, pilot):
    instance, _ = sites
    instance.pages["/home"] = b'<html><head><meta name="_csrf" content="tok-1"></head><body>home</body></html>'
    widget = (
        "<html><body><b id='seen'></b><script>"
        "document.getElementById('seen').textContent = "
        "window.top.document.querySelector('meta[name=_csrf]').getAttribute('content') + '@' + "
        "window.top.location.origin;"
        "</script></body></html>"
    )

    pilot.goto(f"{instance.url}/home")
    url = pilot.preview("sites-board", widget)
    pilot.goto(url)
    pilot.wait_for(f"tok-1@{instance.url}", "", "", WAIT_SECONDS)

    assert url == f"{instance.url}/ov-agent-preview/sites-board"
    assert "/ov-agent-preview/sites-board" not in instance.hits


def test_a_preview_needs_an_instance_page_first(sites, pilot):
    instance, _ = sites
    pilot.goto(f"{instance.url}/")
    with pytest.raises(BrowserError, match="Open a OneVizion page"):
        pilot.preview("w", "<html></html>")


def _open_popup(instance: Site, pilot: Pilot, popup: bytes) -> None:
    instance.pages["/opener"] = (
        b"<html><body><button id='open' onclick=\"window.open('/popup')\">Open</button></body></html>"
    )
    instance.pages["/popup"] = popup
    pilot.goto(f"{instance.url}/opener")
    opener = Target(locator="#open")
    pilot.click(opener, pilot.aim(opener).point, "left", 1, [])
    pilot.wait_for("", "", "/popup", WAIT_SECONDS)


def test_a_popup_that_closes_itself_leaves_the_browser_running(sites, pilot):
    instance, _ = sites
    _open_popup(instance, pilot, b"<html><body><script>setTimeout(() => window.close(), 200)</script></body></html>")
    time.sleep(SETTLE_SECONDS)

    assert pilot.alive
    assert pilot.where()[1] == f"{instance.url}/opener"
    assert len(pilot.tabs()) == 1


def test_clicking_a_popup_button_that_closes_it_is_not_an_error(sites, pilot):
    instance, _ = sites
    _open_popup(instance, pilot, b"<html><body><button id='done' onclick='window.close()'>Done</button></body></html>")
    done = Target(locator="#done")
    pilot.click(done, pilot.aim(done).point, "left", 1, [])

    assert pilot.alive
    assert pilot.where()[1] == f"{instance.url}/opener"


def test_a_user_click_is_described_even_inside_a_frame():
    from playwright.sync_api import sync_playwright

    from ov.agent.api.screen import _clicked
    from ov.browser.cdp import Session, pages
    from ov.onevizion.login import SCREEN_CHANNEL

    page_html = (
        "<div style='height:60px'>top</div><iframe srcdoc=\"<button aria-label='Save order'>Save</button>\"></iframe>"
    )
    port = _free_port()
    with sync_playwright() as p:
        chromium = p.chromium.launch(headless=True, channel=SCREEN_CHANNEL, args=[f"--remote-debugging-port={port}"])
        try:
            page = chromium.new_page()
            page.set_content(page_html)
            page.frames[1].wait_for_selector("button")
            session = Session(next(t for t in pages(port) if t["url"] == "about:blank"))

            assert _clicked(session, 30, 80) == 'clicked button "Save order"'
            assert _clicked(session, 5, 5) == "clicked empty space at (5, 5)"
            session.close()
        finally:
            chromium.close()


CONFIRM_PAGE = (
    b"<html><body><button id='apply' onclick=\"if (confirm('Save the rule?')) document.title='saved'\">"
    b"Apply</button></body></html>"
)
BUSY_SECONDS = 4
BUSY_PAGE = (
    b"<html><body><script>const start = Date.now(); while (Date.now() - start < 4000) {}</script>Report</body></html>"
)
ALERT_PAGE = b"<html><body><script>alert('Your session is about to expire')</script>Dashboard</body></html>"


@pytest.fixture
def watched(sites, monkeypatch) -> Iterator[tuple[Screen, Pilot]]:
    from ov.agent.api import screen as module

    monkeypatch.setattr(module, "NOTE_AFTER_SECONDS", 0.5)
    instance, _ = sites
    screen = module.open_screen(("test", instance.url), *SCREEN, False)
    pilot = Pilot(instance.url, {}, screen.port, SCREEN, Owner(), boost=False)
    screen.follow = lambda: pilot.active_target
    try:
        with screen.viewing():
            yield screen, pilot
    finally:
        pilot.close()
        module.close_screen(("test", instance.url), screen)


def _until(check, seconds: float = WAIT_SECONDS) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return False


def test_a_dialog_does_not_stop_the_screen(sites, watched):
    instance, _ = sites
    screen, pilot = watched
    instance.pages["/alert"] = ALERT_PAGE

    pilot.goto(f"{instance.url}/alert")
    with pytest.raises(DialogOpen):
        pilot.settle(WAIT_SECONDS, threading.Event())
    pilot.answer(True, "")

    assert _until(lambda: screen.frame is not None and screen.frame["url"].endswith("/alert"))


def test_a_busy_page_is_explained_on_the_screen_and_shown_once_it_is_free(sites, watched):
    instance, _ = sites
    screen, pilot = watched
    instance.pages["/busy"] = BUSY_PAGE
    threading.Thread(target=lambda: pilot.goto(f"{instance.url}/busy"), daemon=True).start()

    assert _until(lambda: screen.note is not None)
    assert _until(lambda: screen.frame is not None and screen.frame["url"].endswith("/busy"), BUSY_SECONDS * 2)
    assert _until(lambda: screen.note is None)


def test_accepting_a_confirm_after_the_click_gave_up_waiting_is_not_an_error(sites, pilot, monkeypatch):
    monkeypatch.setattr("ov.browser.hands.CLICK_TIMEOUT_MS", 300)
    instance, _ = sites
    instance.pages["/rule"] = CONFIRM_PAGE
    pilot.goto(f"{instance.url}/rule")
    apply = Target(locator="#apply")

    with pytest.raises(DialogOpen):
        pilot.click(apply, pilot.aim(apply).point, "left", 1, [])
    time.sleep(SETTLE_SECONDS)
    pilot.answer(True, "")

    assert pilot.where()[0] == "saved"


LOADER_GONE_SECONDS = 1.5
LOADER_PAGE = (
    b"<html><body>Grid<div class='fml_list_loader' style='width:40px;height:40px'>Loading data</div>"
    b"<script>setTimeout(() => document.querySelector('.fml_list_loader').remove(), 1500)</script></body></html>"
)
SPINNER_PAGE = b"<html><body>Dashboard<div class='pl_spinner' style='width:20px;height:20px'></div></body></html>"
SLOW_DATA_SECONDS = 2
SLOW_DATA_PAGE = b"<html><body>Report<script>fetch('/data').then(r => r.text())</script></body></html>"


def _settled_after(pilot: Pilot, url: str, stop: threading.Event | None = None) -> tuple[bool, float]:
    pilot.goto(url)
    started = time.monotonic()
    ready = pilot.settle(WAIT_SECONDS * 2, stop or threading.Event())
    return ready, time.monotonic() - started


def test_settling_waits_for_a_visible_loader_to_go(sites, pilot):
    instance, _ = sites
    instance.pages["/grid"] = LOADER_PAGE

    ready, took = _settled_after(pilot, f"{instance.url}/grid")

    assert ready and LOADER_GONE_SECONDS - 0.5 < took < LOADER_GONE_SECONDS + 2


def test_a_spinner_that_never_goes_does_not_hold_settling_forever(sites, pilot):
    from ov.browser.pages import STALE_LOADER_SECONDS

    instance, _ = sites
    instance.pages["/dashboard"] = SPINNER_PAGE

    ready, took = _settled_after(pilot, f"{instance.url}/dashboard")

    assert ready and took < STALE_LOADER_SECONDS + 2


def test_settling_waits_for_the_page_data_to_arrive(sites, pilot):
    instance, _ = sites
    instance.pages["/report"] = SLOW_DATA_PAGE
    instance.pages["/data"] = b"rows"
    instance.delays["/data"] = SLOW_DATA_SECONDS

    ready, took = _settled_after(pilot, f"{instance.url}/report")

    assert ready and took > SLOW_DATA_SECONDS - 0.5


def test_settling_stops_when_asked(sites, pilot):
    instance, _ = sites
    instance.pages["/report"] = SLOW_DATA_PAGE
    instance.pages["/data"] = b"rows"
    instance.delays["/data"] = WAIT_SECONDS * 2
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()

    ready, took = _settled_after(pilot, f"{instance.url}/report", stop)

    assert not ready and took < WAIT_SECONDS


LOGIN_FORM = b"<html><body><form><input name='un'><input type='password' name='pw'></form></body></html>"
SSO_LOGIN = (
    b"<html><body><form><input name='un'></form>"
    b"<script>setTimeout(() => location.replace('/Home.do'), 300)</script></body></html>"
)
HOME_PAGE = b"<html><body>Home</body></html>"
SSO_SETTLE_SECONDS = 4


def _sign_in_page(url: str) -> bool:
    return "/Login.do" in url


def test_a_login_form_asks_for_the_user(sites, watched):
    instance, _ = sites
    screen, pilot = watched
    screen.asks_on = _sign_in_page
    instance.pages["/Login.do"] = LOGIN_FORM

    pilot.goto(f"{instance.url}/Login.do")

    assert _until(lambda: screen.asking)


def test_single_sign_on_that_finishes_by_itself_never_asks(sites, watched):
    instance, _ = sites
    screen, pilot = watched
    screen.asks_on = _sign_in_page
    instance.pages["/Login.do"] = SSO_LOGIN
    instance.pages["/Home.do"] = HOME_PAGE

    pilot.goto(f"{instance.url}/Login.do")

    assert _until(lambda: screen.frame is not None and screen.frame["url"].endswith("/Home.do"))
    time.sleep(SSO_SETTLE_SECONDS)
    assert not screen.asking


SAVE_SECONDS = 12
SAVING_PAGE = (
    b"<html><body>Rule<div class='loading_strobe' style='width:30px;height:30px'></div>"
    b"<script>fetch('/save').then(() => document.querySelector('.loading_strobe').remove())</script></body></html>"
)


def test_a_save_that_takes_longer_than_a_poll_is_still_waited_for(sites, pilot):
    from ov.browser.pages import LONG_REQUEST_SECONDS

    instance, _ = sites
    instance.pages["/rule"] = SAVING_PAGE
    instance.pages["/save"] = b"ok"
    instance.delays["/save"] = SAVE_SECONDS

    pilot.goto(f"{instance.url}/rule")
    started = time.monotonic()
    ready = pilot.settle(SAVE_SECONDS * 2, threading.Event())

    assert ready and time.monotonic() - started > LONG_REQUEST_SECONDS + 1


STUCK_FRAME_PAGE = b"<html><body>Form<iframe src='/ad'></iframe></body></html>"
STUCK_FRAME_SECONDS = 60


def test_an_inner_frame_that_never_loads_does_not_hold_the_page_forever(sites, pilot):
    from ov.browser.pages import LONG_REQUEST_SECONDS

    instance, _ = sites
    instance.pages["/form"] = STUCK_FRAME_PAGE
    instance.pages["/ad"] = b"ad"
    instance.delays["/ad"] = STUCK_FRAME_SECONDS

    pilot.goto(f"{instance.url}/form")
    started = time.monotonic()
    ready = pilot.settle(LONG_REQUEST_SECONDS * 2, threading.Event())

    assert ready and time.monotonic() - started < LONG_REQUEST_SECONDS + 3
