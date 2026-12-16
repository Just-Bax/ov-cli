from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from ov.cli.context import Context, build_client
from ov.cli.dynamic import reset_cache
from ov.cli.output import build_table, emit, note, warn
from ov.core.cache import Cache
from ov.core.config import normalize_base_url
from ov.core.errors import EXIT_AUTH, Forbidden, LoginFailed, NotConfigured, NotLoggedIn, OvError, SessionExpired
from ov.core.paths import config_file
from ov.onevizion import session as session_store
from ov.onevizion.client import Client
from ov.onevizion.service import AUTHORIZE_PATH, OvService
from ov.onevizion.session import Session
from ov.onevizion.tenants import NO_TENANTS, resolve_tenant, tenant_rows

LOGIN_TIMEOUT_SECONDS = 300
BEARER_PREFIX = "bearer "
MS_PER_SECOND = 1000
AUTH_TOKEN_PATH = "/v3/auth_token"
AUTH_TOKEN_TYPE = "API"
AUTH_TOKEN_NAME = "ov-cli"
AUTH_TOKEN_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"
MAX_REMEMBER_DAYS = 365
DEFAULT_REMEMBER_DAYS = 30
SERVER_TIME_ZONE_SLACK = timedelta(days=1)
NO_API_ACCESS = "The API needs the Web Services privilege at Read. Ask an administrator for it."
WEB_SESSION_ENDED = "ended"
NO_WEB_SESSION = "none"
MODE_LABELS = {"session": "web session", "remembered": "remembered API token", "token": "your API token"}
SESSION_LASTS = "until the web session ends"


def register(subparsers: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    _register_login(subparsers, common)

    logout = subparsers.add_parser("logout", parents=[common], help="end the web session and forget one instance")
    logout.add_argument("instance_ref", nargs="?", metavar="INSTANCE", help="defaults to current")
    logout.add_argument("--all", action="store_true", help="sign out of every instance")
    logout.set_defaults(func=cmd_logout)

    remember = subparsers.add_parser(
        "remember",
        parents=[common],
        help="turn a signed-in web session into an API token in your name, without signing in again",
    )
    remember.add_argument("instance_ref", nargs="?", metavar="INSTANCE", help="defaults to current")
    remember.add_argument(
        "--days",
        type=int,
        default=DEFAULT_REMEMBER_DAYS,
        help=f"how long the token lasts (default {DEFAULT_REMEMBER_DAYS})",
    )
    remember.set_defaults(func=cmd_remember)

    whoami = subparsers.add_parser(
        "whoami", parents=[common], help="show the current instance and whether its token works"
    )
    whoami.add_argument("instance_ref", nargs="?", metavar="INSTANCE", help="defaults to current")
    whoami.set_defaults(func=cmd_whoami)

    instances = subparsers.add_parser("instances", parents=[common], help="list every instance you are signed in to")
    instances.add_argument("--check", action="store_true", help="call each instance to confirm its token still works")
    instances.set_defaults(func=cmd_instances)

    tenants = subparsers.add_parser(
        "tenants",
        parents=[common],
        help="list the tenants your account can reach on an instance",
    )
    tenants.set_defaults(func=cmd_tenants)

    use = subparsers.add_parser("use", parents=[common], help="make one instance the default for later commands")
    use.add_argument("instance_ref", metavar="INSTANCE", help="alias, hostname or URL")
    use.set_defaults(func=cmd_use)


def _register_login(subparsers: argparse._SubParsersAction, common: argparse.ArgumentParser) -> None:
    login = subparsers.add_parser("login", parents=[common], help="sign in to a OneVizion instance through a browser")
    login.add_argument(
        "url",
        nargs="?",
        help="instance URL or hostname, e.g. https://acme.onevizion.com. "
        "Omit to sign in again to the current instance.",
    )
    login.add_argument(
        "--as",
        dest="alias",
        metavar="ALIAS",
        help="name this instance, instead of the first label of its hostname",
    )
    login.add_argument(
        "--token",
        help="skip the browser and use an accessKey:secretKey pair from Admin > Auth Tokens; - reads it from stdin",
    )
    login.add_argument(
        "--timeout",
        type=int,
        default=LOGIN_TIMEOUT_SECONDS,
        help=f"seconds to wait for sign-in (default {LOGIN_TIMEOUT_SECONDS})",
    )
    login.add_argument(
        "--remember",
        type=int,
        metavar="DAYS",
        help="after the browser sign-in, create an API token in your name that lasts DAYS days "
        "and keep that instead of the short session token",
    )
    login.add_argument("--no-spec", action="store_true", help="do not download the OpenAPI schema after signing in")
    login.add_argument(
        "--tenant",
        metavar="NAME",
        help="sign in to this tenant instead of your default one (name or pid); "
        "needs a user with your email address in it",
    )
    login.add_argument(
        "--verbose",
        action="store_true",
        help="print every sign-in poll, for diagnosing a login that never completes",
    )
    login.add_argument(
        "--web-only",
        action="store_true",
        help="sign in through the browser only to renew the web session; the stored API token stays as it is",
    )
    login.add_argument(
        "--keep-current",
        action="store_true",
        help="store the credentials without making this the current instance",
    )
    login.set_defaults(func=cmd_login)


def cmd_login(ctx: Context) -> int:
    args = ctx.args
    if args.web_only:
        return _renew_web_session(ctx)

    current = not args.keep_current
    session = _signed_in_session(ctx)
    if args.remember is not None:
        session = _remember(ctx, session, args.remember)

    note(ctx, "Checking the credentials...")
    _check_credentials(ctx, session)

    session_store.save(session, make_current=current)
    reset_cache()
    ctx.cache.clear()

    fetched = 0
    if not args.no_spec:
        note(ctx, "Downloading the API schema...")
        fetched = _prefetch_spec(ctx, session)

    data = {
        "status": "logged_in",
        "alias": session.alias,
        "base_url": session.base_url,
        "tenant": session.tenant or None,
        "mode": session.mode,
        "access_key": session.access_key,
        "expires": session.expires_text or None,
        "current": current,
        "operations": fetched or None,
        "config_file": str(config_file()),
    }

    emit(ctx, data, text=_login_text(session, fetched, current=current))
    return 0


def _renew_web_session(ctx: Context) -> int:
    if ctx.args.token or ctx.args.remember is not None:
        raise OvError(
            "--web-only signs in through the browser and keeps the stored token: drop --token and --remember."
        )

    signed_in = _signed_in_session(ctx)
    if signed_in.alias not in session_store.aliases():
        raise OvError(f"--web-only renews a stored sign-in, and {signed_in.host} has none. Sign in without it.")

    stored = session_store.load(signed_in.alias)
    stored.cookies = signed_in.cookies
    session_store.save(stored, make_current=not ctx.args.keep_current)

    emit(
        ctx,
        {"status": "web_session_renewed", "alias": stored.alias, "mode": stored.mode},
        text=f"[green]Renewed the web session[/green] for {stored.alias}; its {MODE_LABELS[stored.mode]} is kept.",
    )
    return 0


def _signed_in_session(ctx: Context) -> Session:
    args = ctx.args
    base_url = _target_url(ctx)
    session_store.unique_alias(base_url, args.alias or "")

    session = _token_login(ctx, base_url) if args.token else _browser_login(ctx, base_url)

    if args.tenant:
        _choose_tenant(ctx, session, args.tenant)

    session.alias = session_store.unique_alias(session.base_url, args.alias or "", session.tenant, session.tenant_id)

    if args.tenant:
        note(ctx, f"Switching to tenant [cyan]{session.tenant}[/cyan]...")
        with build_client(ctx.config, session) as client:
            client.refresh_token()

    return session


def cmd_remember(ctx: Context) -> int:
    session = session_store.load(ctx.args.instance_ref or ctx.instance)
    if session.is_static:
        raise OvError(f"{session.alias} already signs in with an API token ({session.mode}).")

    remembered = _remember(ctx, session, ctx.args.days)
    note(ctx, "Checking the credentials...")
    _check_credentials(ctx, remembered)
    session_store.save(remembered, make_current=False)
    reset_cache()

    emit(
        ctx,
        {
            "status": "remembered",
            "alias": remembered.alias,
            "mode": remembered.mode,
            "expires": remembered.expires_text,
        },
        text=f"[green]Stays signed in[/green] to {remembered.alias} until {remembered.expires_text}.",
    )
    return 0


def _remember(ctx: Context, session: Session, days: int) -> Session:
    if session.is_static:
        raise OvError("--remember needs a browser sign-in. An API token already has its own expiry.")
    if not 1 <= days <= MAX_REMEMBER_DAYS:
        raise OvError(f"--remember takes 1 to {MAX_REMEMBER_DAYS} days.")

    note(ctx, f"Creating an API token that lasts {days} days...")
    now = datetime.now(UTC)
    deadline = now + timedelta(days=days)
    params = [
        ("name", f"{AUTH_TOKEN_NAME} {now:%Y-%m-%d %H:%M}"),
        ("token_type", AUTH_TOKEN_TYPE),
        ("expiration_time", (deadline + SERVER_TIME_ZONE_SLACK).strftime(AUTH_TOKEN_TIME_FORMAT)),
    ]
    with build_client(ctx.config, session) as client:
        try:
            created = client.api("POST", AUTH_TOKEN_PATH, params=params).json()
        except Forbidden as exc:
            raise LoginFailed(
                f"Signed in, but this account may not create API tokens: {exc}. "
                "Sign in without --remember to keep a session token instead."
            ) from None

    token = f"{created.get('access_key') or ''}:{created.get('secret_key') or ''}"
    if token.startswith(":") or token.endswith(":"):
        raise LoginFailed("The instance created a token but did not return its keys.")

    return Session(
        base_url=session.base_url,
        alias=session.alias,
        mode="remembered",
        tenant=session.tenant,
        tenant_id=session.tenant_id,
        cookies=session.cookies,
        bearer_token=token,
        expires_text=deadline.astimezone().isoformat(timespec="seconds"),
        expires_at=deadline.timestamp(),
    )


def _check_credentials(ctx: Context, session: Session) -> None:
    with build_client(ctx.config, session) as client:
        try:
            _authorize(client)
        except SessionExpired as exc:
            raise LoginFailed(f"The credentials were not accepted: {exc}") from None
        except Forbidden as exc:
            raise LoginFailed(f"Signed in, but this account may not use the API: {exc}\n{NO_API_ACCESS}") from None


def _authorize(client: Client) -> None:
    client.api("GET", AUTHORIZE_PATH, accept="text/plain")


def _choose_tenant(ctx: Context, session: Session, wanted: str) -> None:
    if session.is_static:
        raise OvError("--tenant needs a browser sign-in. An API token is already tied to one tenant.")
    note(ctx, "Reading the tenant list...")
    with build_client(ctx.config, session) as client:
        session.tenant_id, session.tenant = resolve_tenant(client.tenants(), wanted)


def _login_text(session: Session, fetched: int, current: bool) -> str:
    where = session.base_url
    if session.tenant:
        where += f" tenant [cyan]{session.tenant}[/cyan]"

    lines = [f"[green]Logged in[/green] to {where} as [cyan]{session.alias}[/cyan] ({MODE_LABELS[session.mode]})."]
    lines.append(
        f"Signed in until {session.expires_text}."
        if session.is_static
        else "Signed in until the web session ends. "
        f"Run 'ov remember' to stay signed in for {DEFAULT_REMEMBER_DAYS} days."
    )

    if fetched:
        lines.append(f"{fetched} API operations available. Try 'ov api tags'.")

    lines.append(
        "[dim]Now the default instance. Target another with 'ov -i <alias> ...'.[/dim]"
        if current
        else f"[dim]Stored, but not the default. Use it with 'ov -i {session.alias} ...'.[/dim]"
    )

    return "\n".join(lines)


def _target_url(ctx: Context) -> str:
    if ctx.args.url:
        return normalize_base_url(ctx.args.url)
    try:
        return session_store.find(ctx.instance).base_url
    except NotLoggedIn:
        raise NotConfigured from None


def _browser_login(ctx: Context, base_url: str) -> Session:
    from ov.onevizion.login import interactive_login

    note(
        ctx,
        f"Opening a browser at [cyan]{base_url}/Login.do[/cyan].\n"
        "Sign in there. Single sign-on and MFA are fine: this waits until the instance "
        "itself accepts you, however many redirects that takes.\n"
        "[dim]Your password goes into the real login page, never through this tool. "
        "Only the resulting session token is stored.[/dim]",
    )

    return interactive_login(
        base_url,
        timeout_ms=ctx.args.timeout * MS_PER_SECOND,
        on_progress=_progress(ctx),
        verify=ctx.config.verify_tls,
    )


def _progress(ctx: Context) -> Callable[[str], None]:
    def report(message: str) -> None:
        if ctx.args.verbose:
            warn(ctx, f"[dim]{message}[/dim]")
        else:
            warn(ctx, f"[dim]{message.split(':')[0]}, still waiting for sign-in[/dim]")

    return report


def _token_login(ctx: Context, base_url: str) -> Session:
    token = (sys.stdin.readline() if ctx.args.token == "-" else ctx.args.token).strip()
    if token.lower().startswith(BEARER_PREFIX):
        token = token[len(BEARER_PREFIX) :].strip()
    if token.count(":") != 1 or not all(token.split(":")):
        raise OvError("--token expects accessKey:secretKey, as shown in Admin > Auth Tokens.")
    return Session(base_url=base_url, mode="token", bearer_token=token)


def _prefetch_spec(ctx: Context, session: Session) -> int:
    try:
        with build_client(ctx.config, session) as client:
            service = OvService(
                client,
                cache=Cache(ttl_seconds=0),
                spec_group=ctx.config.spec_group,
                spec_ttl_seconds=ctx.config.spec_ttl_seconds,
            )

            return len(service.fetch_spec().operations)
    except OvError as exc:
        warn(
            ctx,
            f"[yellow]Signed in, but the API schema is unavailable:[/yellow] {exc}\n"
            "[dim]'ov request' still works; 'ov api' needs the schema.[/dim]",
        )
        return 0


def cmd_logout(ctx: Context) -> int:
    if ctx.args.all:
        return _logout_all(ctx)

    try:
        session = session_store.find(ctx.args.instance_ref or ctx.instance)
    except NotLoggedIn:
        emit(ctx, {"status": "not_logged_in"}, text="Not signed in to anything.")
        return 0

    web_session = _end_web_session(ctx, session)
    session_store.remove(session.alias)
    _forget(session)
    reset_cache()
    cleared = ctx.cache.clear()

    remaining = session_store.current_alias()

    emit(
        ctx,
        {
            "status": "logged_out",
            "alias": session.alias,
            "base_url": session.base_url,
            "web_session": web_session,
            "token_valid_until": session.expires_text or None,
            "cache_entries_cleared": cleared,
            "current": remaining,
        },
        text=_logout_text(session, web_session, remaining),
    )
    return 0


def _forget(session: Session) -> None:
    from ov.agent.instances.forget import forget

    forget(session.alias, session.base_url)


def _prune() -> None:
    from ov.agent.instances.forget import prune

    prune()


def _logout_text(session: Session, web_session: str, remaining: str | None) -> str:
    lines = [f"[green]Logged out[/green] of {session.alias} ({session.base_url}). Its credentials are deleted here."]
    if web_session == WEB_SESSION_ENDED:
        lines.append("Ended its web session.")
    elif web_session != NO_WEB_SESSION:
        lines.append(f"[yellow]Its web session was {web_session}[/yellow]")

    lines.append(f"[dim]{_token_lifetime(session)}[/dim]")
    if remaining:
        lines.append(f"Current instance is now [cyan]{remaining}[/cyan].")

    return "\n".join(lines)


def _token_lifetime(session: Session) -> str:
    until = session.expires_text or "it expires"
    if session.mode == "session":
        return f"Its short-lived API token keeps working until {until}; the instance cannot cancel it sooner."
    return f"Its API token keeps working until {until}. Deactivate it in Admin > Auth Tokens to stop it sooner."


def _logout_all(ctx: Context) -> int:
    results = [
        {
            "alias": session.alias,
            "base_url": session.base_url,
            "web_session": _end_web_session(ctx, session),
            "token_valid_until": session.expires_text or None,
        }
        for session in session_store.listed().values()
    ]

    session_store.clear()
    _prune()
    reset_cache()
    ctx.cache.clear()

    emit(
        ctx,
        {"status": "logged_out", "instances": results},
        text=f"[green]Logged out[/green] of {len(results)} instance(s).",
    )
    return 0


def _end_web_session(ctx: Context, session: Session) -> str:
    try:
        stored = session_store.load(session.alias)
        if not stored.cookies:
            return NO_WEB_SESSION

        with build_client(ctx.config, stored) as client:
            client.end_web_session()
    except OvError as exc:
        return f"not ended: {exc}"

    return WEB_SESSION_ENDED


def cmd_whoami(ctx: Context) -> int:
    session = session_store.load(ctx.args.instance_ref or ctx.instance)
    data = session.redacted()
    data["current"] = session.alias == session_store.current_alias()
    data["spec_group"] = ctx.config.spec_group

    try:
        with build_client(ctx.config, session) as client:
            _authorize(client)
        data["authorized"] = True
    except OvError as exc:
        data["authorized"] = False
        data["detail"] = str(exc)

    def table():
        rows = [[k.replace("_", " ").title(), str(v)] for k, v in data.items() if v is not None]
        return build_table("Signed in", [{"header": "Field", "style": "dim"}, {"header": "Value"}], rows)

    emit(ctx, data, table)
    return 0 if data["authorized"] else EXIT_AUTH


def cmd_instances(ctx: Context) -> int:
    sessions = session_store.all_sessions()
    current = session_store.current_alias()

    rows = []
    for alias in sorted(sessions):
        row = sessions[alias].redacted()
        row["current"] = alias == current
        if ctx.args.check:
            row["authorized"] = _authorized(ctx, sessions[alias])
        rows.append(row)

    emit(
        ctx,
        rows,
        lambda: _instances_table(rows, ctx.args.check),
        empty="Not signed in to anything. Run 'ov login <url>'.",
    )
    return 0


def _instances_table(rows: list[dict[str, Any]], check: bool) -> Any:
    columns = [
        {"header": "", "style": "green"},
        {"header": "Alias", "style": "cyan"},
        {"header": "URL", "overflow": "fold"},
        {"header": "Mode"},
        {"header": "Signed in until"},
    ]
    if check:
        columns.append({"header": "OK"})

    body = []
    for row in rows:
        cells = ["*" if row["current"] else "", row["alias"], row["base_url"], MODE_LABELS[row["mode"]], _until(row)]
        if check:
            cells.append("yes" if row["authorized"] else "no")
        body.append(cells)

    return build_table(None, columns, body)


def _until(row: dict[str, Any]) -> str:
    if row["ended"]:
        return "ended, sign in again"
    return row["expires"] or "-" if row["mode"] != "session" else SESSION_LASTS


def _authorized(ctx: Context, session: Session) -> bool:
    try:
        with build_client(ctx.config, session) as client:
            _authorize(client)
    except OvError:
        return False
    return True


def cmd_tenants(ctx: Context) -> int:
    session = ctx.session
    if session.is_static:
        raise OvError("Listing tenants needs a browser sign-in; an API token cannot switch.")

    rows = tenant_rows(ctx.client.tenants(), session.tenant_id)

    def table():
        return build_table(
            f"Tenants on {session.base_url}",
            [
                {"header": "", "style": "green"},
                {"header": "Tenant", "style": "cyan"},
                {"header": "pid"},
            ],
            [["*" if r["current"] else "", r["name"], r["tenant_id"]] for r in rows],
        )

    emit(ctx, rows, table, empty=NO_TENANTS)
    return 0


def cmd_use(ctx: Context) -> int:
    session = session_store.use(ctx.args.instance_ref)
    reset_cache()
    emit(
        ctx,
        {"alias": session.alias, "base_url": session.base_url, "current": True},
        text=f"Now using [cyan]{session.alias}[/cyan] ({session.base_url}).",
    )
    return 0
