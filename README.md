![OV CLI](assets/banner.jpg)

[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)](#install)

[Install](#install) | [Sign in](#sign-in) | [Full API coverage](#full-api-coverage) | [Sending data](#sending-data) | [Settings](#settings) | [Read-only mode](#read-only-mode) | [The agent](#the-agent) | [Exit codes](#exit-codes) | [Use from an AI agent](#use-from-an-ai-agent) | [Contributing](#contributing)

Command line client for the [OneVizion](https://onevizion.com) API.

Installs as the package `ov-cli` and gives you an `ov` command.

You sign in through a browser window, exactly as you would to use the app. From then on
every endpoint your account can reach is a command, generated from your own instance's
OpenAPI schema, so the coverage matches the server you are actually pointed at rather
than a list someone wrote down. Every command takes `--json`.

```console
$ ov login https://acme.onevizion.com
Logged in to https://acme.onevizion.com as acme (session credential).
Token expires 2026-08-25T13:56:23.
214 API operations available. Try 'ov api tags'.
Now the default instance. Target another with 'ov -i <alias> ...'.

$ ov api tags
OneVizion API (214 operations)
┏━━━━━━━━━━━━━━━━━┳━━━━━┓
┃ Tag             ┃ Ops ┃
┡━━━━━━━━━━━━━━━━━╇━━━━━┩
│ auth-token      │   1 │
│ schema          │   2 │
│ trackor-types   │  14 │
│ users           │   5 │
│ ...             │     │
└─────────────────┴─────┘

$ ov schema get-trackor-types --table
$ ov trackor-types read-trackor CONTRACT 12345
$ ov users get-user-by-id 42 --json | jq .email
$ ov -i globex users get-user-by-id 42     # a different OneVizion system
```

## Install

You do not need Python or anything else installed first.

**Windows** (PowerShell):

```powershell
irm https://raw.githubusercontent.com/Just-Bax/ov-cli/master/install.ps1 | iex
```

**macOS / Linux**:

```bash
curl -fsSL https://raw.githubusercontent.com/Just-Bax/ov-cli/master/install.sh | sh
```

Then open a **new** terminal and run `ov login https://yours.onevizion.com`, or `ov agent`
to do everything from the browser.

The installer fetches [uv](https://docs.astral.sh/uv/), which supplies its own Python, then
installs `ov` into an isolated environment and downloads the browser used for signing in
(about 150MB, once).

If that step is skipped or interrupted, `ov setup` does it, and `ov login`
fetches it itself rather than failing.

<details>
<summary>Already have Python tooling?</summary>

```bash
uv tool install --force --reinstall-package ov-cli \
  "ov-cli @ https://github.com/Just-Bax/ov-cli/archive/refs/heads/master.zip"
ov setup
```

Or from a clone, for development:

```bash
pip install -e .
ov setup
```
</details>

### Updating

```bash
ov update           # fetch and install the latest version
ov update --check   # only say whether one is available
```

`ov update` uses git with your own GitHub access, so it also works while the repo is
private. From a clone (`pip install -e` or `uv tool install --editable`) it fast-forwards
the clone, and stops without touching your work if your local changes conflict; it
reinstalls when dependencies changed or a required package is missing. Otherwise it fetches
only the latest commit (a shallow copy kept in `~/.ov/cache/source`) and reinstalls just
`ov`; dependencies are installed only when that commit changes them. The install upgrades `ov` in place, in the same terminal, with uv showing its
progress; if it is interrupted, the old environment stays and `ov update` again finishes the job.
Settings, sign-ins and agent history in `~/.ov` are kept.

After installing, `ov update` upgrades the agent database (`ov agent --migrate` does the
same by hand), keeping a copy of the old one next to it as `agent.<revision>.bak.db`. A
running `ov agent` still uses the old layout, so the upgrade waits while one is open:
stop it and start `ov agent` again, and it upgrades the database on start. An older
`ov agent` and a newer one never share the database during an upgrade.

Re-running the install command works too.

### Uninstalling

```bash
uv tool uninstall ov-cli
```

Your settings in `~/.ov` are left alone; delete that folder to remove them.

## Sign in

```bash
ov login https://acme.onevizion.com
```

A browser window opens on the real OneVizion login page. Sign in there and it closes on
its own once you are through.

Single sign-on works unchanged. The wait does not watch the address bar, because with an
external identity provider most of the login happens on someone else's domain and comes
back through a redirect chain. Instead it asks your instance for a token once a second,
from every open tab that is on your host, until one says yes. Microsoft Entra, Okta, SAML
and MFA prompts all just take however long they take, up to `--timeout` seconds
(default 300).

If the instance refuses to issue a token even though you are signed in, the command says
so within a few seconds instead of waiting out the timeout, and names the likely cause.
`ov login <url> --verbose` prints each attempt: which tabs are open, and exactly what each
of the three token requests got back.

A 403 means the account lacks the **Widget** module at Read, which is what the token
endpoint requires. A 5xx means the instance itself failed; the error shows what the server
said, and the instance's log has the rest.

Your password is typed into the real login page. This tool never reads it, never asks for
it, and never writes it anywhere. Token requests only ever go to the host you named, never
to the identity provider.

What gets stored is a **web session token**: the CLI asks the app for one the same way
the built-in widgets do, and it carries exactly your privileges. On current OneVizion
versions it lasts 30 minutes and the instance cannot cancel it early: `ov logout` ends
the web session and deletes the token here, and the token stops working when it expires.

Tokens are short-lived. The CLI re-mints one automatically from your session whenever the
old one is close to expiry or the server rejects it, so you rarely see this. Once the web
session itself ends, commands exit 3 and you run `ov login` again.

### Staying signed in

```bash
ov login https://acme.onevizion.com --remember 30
```

With `--remember DAYS` you still sign in through the browser. Then the CLI uses that session
to create a regular API token in your name (the same kind as Admin > Auth Tokens) that
expires after DAYS days, and stores it instead of the web session token. You are not asked
to sign in again until it expires, even after the web session ends. It shows as mode
`remembered`. The agent's sign-in window has the same option, "Stay signed in for 30
days", which is on by default.

The token carries your privileges and the tenant you signed in to. OneVizion has no API to
revoke it, so `ov logout` ends the web session and deletes the token here, but the token
itself keeps working until it expires. Deactivate it in Admin > Auth Tokens
(named `ov-cli <date>`) if you need it gone sooner. If your account may not create API
tokens, sign-in stops with that message: sign in without `--remember` instead.

Already signed in with a web session? `ov remember` turns it into the same 30-day token
without opening the browser again, as long as the web session still works. Settings in the
agent has the same "Stay signed in 30 days" button on each web-session instance.

### The three ways to be signed in

|                          | Web session                                  | Remembered API token (30 days)                     | Your API token                           |
| ------------------------ | -------------------------------------------- | -------------------------------------------------- | ---------------------------------------- |
| How you get it           | `ov login` in the browser                    | `ov login --remember 30`, or `ov remember`         | `ov login --token`                       |
| When you are asked again | When the instance ends the web session       | On its expiry date, never sooner                   | When it expires or is deactivated        |
| Creates anything         | No                                           | One token per sign-in, in Admin > Auth Tokens      | No, you created it                       |
| `ov logout`              | Ends the web session; token lapses in 30 min | Ends the web session; token works until expiry     | Deletes it here; it works until expiry   |

ov cannot keep a web session alive past the instance's own timeout. When a session ends or a
token is rejected, ov records it, so `ov instances` and Settings say "ended" instead of
guessing.

### More than one system

Sign in to as many instances as you like. Each is stored separately, named after the
first label of its hostname, and the most recent login becomes the default.

```bash
ov login https://acme.onevizion.com          # -> alias "acme"
ov login https://globex.onevizion.com        # -> alias "globex", now the default
ov login https://qa.acme.onevizion.com --as qa
```

```console
$ ov instances
┏━━━┳━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━┓
┃   ┃ Alias  ┃ URL                           ┃ Mode    ┃ Expires             ┃
┡━━━╇━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━┩
│   │ acme   │ https://acme.onevizion.com    │ session │ 2026-08-25T13:56:23 │
│ * │ globex │ https://globex.onevizion.com  │ session │ 2026-08-25T14:02:11 │
│   │ qa     │ https://qa.acme.onevizion.com │ token   │ -                   │
└───┴────────┴───────────────────────────────┴─────────┴─────────────────────┘
```

Pick one per command with `-i`, before or after the subcommand:

```bash
ov -i acme api tags
ov users get-user-by-id 42 -i qa
OV_INSTANCE=acme ov schema get-trackor-types
```

Or change the default:

```bash
ov use acme
```

`-i` accepts the alias, the hostname, the full URL, or any unambiguous prefix of them, so
`-i acme`, `-i acme.onevizion.com` and `-i https://acme.onevizion.com` are the same
instance. If a prefix matches two, the error lists both.

Each instance keeps its **own** cached schema, so the generated commands reflect the
system you are actually pointed at. A group that exists on one and not another is
reported as such rather than as a bare "invalid choice".

```bash
ov tenants               # tenants reachable on the current instance
ov instances --check     # call each one to see whose token still works
ov whoami qa             # detail for one instance
ov logout acme           # end the web session and forget one
ov logout --all          # all of them
```

Logging out of an instance also deletes everything kept for it on this computer: its
secrets, cached schema, Map and Datadog servers. Agent threads are kept. `ov agent` does the
same on start for anything left over from instances you are no longer signed in to.

### Instances with several tenants

A OneVizion host can run many tenants, and a tenant is a Program. Your account
belongs to exactly one of them; what spans tenants is your **email**, with a separate user
in each. Signing in always lands you in your own tenant, and the token you get is scoped
to it, so the others are only reachable by switching first.

```bash
ov tenants                                        # what this account can reach here
ov login https://acme.onevizion.com --tenant North
ov -i acme/north api tags
```

Each tenant is stored separately and aliased `host/tenant`. The bare host alias keeps
meaning the tenant you sign in to, so nothing changes on single-tenant instances:

```console
$ ov instances
┏━━━┳━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━┓
┃   ┃ Alias              ┃ URL                               ┃ Mode    ┃
┡━━━╇━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━┩
│ * │ acme       │ https://acme.onevizion.com │ session │
│   │ acme/north │ https://acme.onevizion.com │ session │
└───┴────────────────────┴───────────────────────────────────┴─────────┘
```

`-i` takes the tenant name on its own too, so `-i north` is enough when it is unambiguous.

`--tenant` only works where a user with your email already exists in the target tenant,
and only with a browser sign-in: an API token is issued inside one tenant and cannot move.

### Without a browser

If you have an API token from **Admin > Auth Tokens** (type API), use it instead:

```bash
ov login https://acme.onevizion.com --token AbCdEf1234GhIjKl5678:MnOpQr90StUvWx...
```

Pass `--token -` to read it from stdin instead, so it stays out of your shell history and
the process list. That token does not expire, so nothing is re-minted and `ov logout` only
deletes the local copy. Invalidate it in the admin page when you are done with it. Session-mode and
token-mode instances can be signed in at the same time.

```bash
ov setup      # re-download the sign-in browser if it goes missing
```

## Full API coverage

`ov` does not ship a hand-written list of endpoints. On login it downloads
`/api/docs/openapi` from your instance and caches it, then builds commands from it. An
instance on a newer release, or with an endpoint yours does not have, gets the commands
it actually serves.

There are three ways into the same set of operations.

### Generated commands

```bash
ov api tags                       # the groups
ov users                          # the commands in one group
ov users get-user-by-id --help    # its real parameters, from the schema
ov users get-user-by-id 42
```

Path parameters are positional, in the order the endpoint declares them. Everything else
is a flag named after the parameter:

```bash
ov trackor-types search-trackors CONTRACT --fields "TRACKOR_KEY,STATUS" --page 1
```

### By reference

```bash
ov api list                       # every operation
ov api list trackor               # search name, path and summary
ov api show trackor-types:read-trackor
ov api schema users:create-user   # the request body's shape
ov api call users:get-user-by-id -p user_id=42
```

`ov api call` is the same machinery with `-p`, `-q` and `-H` instead of generated flags.
It is what to use in a script, since its spelling does not change with the schema.

### Raw

```bash
ov request GET /v3/schema/trackor_types
ov request POST /v3/trackor_types/CONTRACT/trackors -d @new.json
```

`ov request` skips the schema entirely. Use it for endpoints the schema does not describe,
such as the internal API, or when the schema cannot be read at all.

In Git Bash on Windows, an argument that starts with `/` is turned into a folder path before
ov sees it, so `/v3/users` arrives as `C:/Program Files/Git/v3/users`. ov stops with a message
when that happens. Write the path without the leading slash (`ov request GET v3/users`), or
set `MSYS_NO_PATHCONV=1`.

## Sending data

Bodies come from `--data`, or are built up from `--field`:

```bash
ov api call users:create-user -d '{"user_name": "jsmith", "email": "j@acme.com"}'
ov api call users:create-user -d @user.json
cat user.json | ov api call users:create-user -d -

ov api call users:create-user -f user_name=jsmith -f email=j@acme.com
ov api call users:create-user -f 'user_name=jsmith' -f 'roles:=["ADMIN"]'
ov api call trackor-types:create-trackor -p trackor_type=CONTRACT -f fields.STATUS=Open
```

`NAME=VALUE` stores a string, `NAME:=VALUE` parses the value as JSON, and a dotted name
nests. Files upload with `--file field=@path`.

Nothing is sent until you say so:

```bash
ov users get-user-by-id 42 --dry-run
```

## Reading responses

```bash
ov schema get-trackor-types              # highlighted JSON
ov schema get-trackor-types --json       # plain JSON, pipe-safe
ov schema get-trackor-types --table      # a table, when the response is a flat list
ov api call reports:export-report -p report_id=7 --out ./report.xlsx
ov request GET /v3/server_info --raw     # the body exactly as it arrived
```

`--json` never colours or wraps, so `ov ... --json | jq` is always safe.

### Following a run

Imports, exports and reports start a process and answer with its `process_id`. Add
`--wait` and `ov` follows that process until it finishes, then prints the final run:

```bash
ov api call "POST /v3/imports/{import_id}/run" -p import_id=1042 --file file=@sites.csv --wait
ov api call "POST /v3/reports/{report_id}/run" -p report_id=7 --wait --json | jq .status
```

The same flag works on the generated commands for those operations.

The status endpoint comes from the schema: for `POST .../{id}/run` it polls
`GET .../runs/{process_id}` every few seconds. A run that ends with errors, is interrupted
or hits a limit exits 1. An operation that starts no run, or whose API has no matching
status endpoint, is refused before anything is sent. `ov request` does not offer `--wait`.

## Settings

```bash
ov config                                    # show settings, paths and signed-in instances
ov config set spec_ttl_seconds 3600
ov config clear-cache
ov spec fetch                                # re-read the API schema now
```

| Setting | Default | Purpose |
|---|---|---|
| `spec_group` | `v3` | which OpenAPI group to generate commands from |
| `download_dir` | `~/.ov/downloads` | where `--out` lands when given a bare name |
| `cache_ttl_seconds` | `0` (off) | how long GET responses are reused |
| `spec_ttl_seconds` | `86400` | how long the schema is reused before refetching |
| `timeout_seconds` | `60` | HTTP timeout |
| `color` | `true` | coloured output |
| `verify_tls` | `true` | verify TLS certificates |

Response caching is off by default, because a stale trackor is worse than a second
request. Turn it on with `ov config set cache_ttl_seconds 600`; only bodiless GETs are
cached, and entries are keyed per instance. Pass `--refresh` to any command to ignore both
the response cache and the schema cache for that run.

## Read-only mode

Set `OV_READONLY=1` to make `ov` refuse anything that could change data:

```bash
OV_READONLY=1 ov request GET /v3/server_info      # allowed
OV_READONLY=1 ov request DELETE /v3/users/7       # exit 7
```

Allowed: every GET, trackor searches, `POST /v3/sql/test` (SELECT only) and component
exports. Web UI requests are limited to the API schema and sign-out. Everything else stops
with exit 7 before a request is sent. Useful when handing `ov` to an AI agent.

## The agent

```bash
ov agent          # or: ov ui
```

Starts a local web app at http://127.0.0.1:5180 and opens it in your browser: OV Agent,
a chat with an AI OneVizion engineer that works on your OneVizion instances through `ov`.
It is useful with nothing more than one instance sign-in: it checks what your account can
use on each instance and works with that.

- **Questions and lists:** "which imports failed this week?", "show me every Site without a
  permit date". Lists come back as a grid you can sort, filter and re-run.
- **Data changes:** "put those sites on hold". You see every old and new value in a grid
  before anything is written, approve it, and can revert it afterwards.
- **Support cases:** type a case number or paste a trackor link. It reads the whole case
  from trackor.onevizion.com (fields, chat, attachments, emails), moves to the affected
  instance, finds the root cause with evidence, checks existing Issues, proposes fixes as
  diffs, and writes the reply for the case chat.
- **Anything else:** ask a question ("which rules failed in the last 24 hours?"), paste
  errors, attach screenshots, emails or logs.

It shows each API call and SQL query it makes, and ends an investigation with findings and
the evidence it checked.

The first screen walks you through setup:

1. Pick who runs the agent:
   - **Claude**: your Claude Pro or Max plan. OV Agent drives your installed, unmodified
     Claude Code (through Anthropic's Agent SDK), which keeps its own sign-in: run `claude`
     once and sign in with `/login`. OV Agent never reads or stores your Claude credentials,
     and requests count against your plan's usage limits.
   - **GitHub Copilot**: sign in to GitHub; the account needs a Copilot subscription, and
     each request costs Copilot credits.
   - **vLLM**: your own model server. Any other server with the same chat completions API
     and tool calls (LM Studio, llama.cpp and so on) works too. Enter its base URL (for example
     `http://gpu-box:8000/v1`) and an API key if it needs one. See
     [Your own model server](#your-own-model-server).
2. Sign in to at least one instance (the same browser sign-in as `ov login`).
3. Pick a main model. It can be changed per thread. In Settings you can also pick a fast
   model (Haiku, for example) for small chores such as naming threads.

Setup stays open until the last step, so signing in does not skip the others, and it only
shows while no instance is signed in or no provider is set up at all. Switch the provider any time in Settings > Provider and
set it up right there: new threads use it, and existing threads keep the provider they
started with. Until the new provider is ready, Home says so instead of starting threads. Everything in a thread runs on its provider, including
thread titles and the command judge.

Each thread has an access mode, picked in the composer and changeable at any time:

- **Read-only** (the default): every call runs with `OV_READONLY=1`; the agent proposes
  changes instead of making them.
- **Always ask**: instance writes and imports, PagerDuty changes, browser actions that
  change something, workspace edits and commands are possible, and instance, PagerDuty and
  browser changes, pushes and other outside effects show you the exact command and wait for
  your **Approve**.
- **Auto**: changes run without asking, except risky ones such as deletes, force pushes or
  bulk changes. Fixed, safe actions (turning rules and modules on or off, compile checks) always
  run without asking here.
- **Full access**: every change runs without any check or question. It is offered only when
  the agent was started with `ov agent --full-access`.

**PL/SQL** in Settings (off by default) gives the agent `ov_plsql`, which runs anonymous
PL/SQL blocks the way Admin > PL/SQL Block does. Every block waits for your approval, in
every access mode.

The agent agrees a plan with you before it changes anything.

Slow tool calls can run in the background: the agent passes `background`, or you click
**Move to background** on a running call. The thread keeps working (or ends its turn) and
the result arrives as a message that wakes the agent. **Stop** on a running call stops just
that call; the thread's Stop stops everything. Test SQL gives up after 300 seconds, but
Oracle may still run a query the agent gave up on, so the agent is told to keep queries
narrow.

In **Settings**:

- **Skills** are guides for the agent. Core skills (Working Style, Writing for People,
  OneVizion Basics, OV CLI and Workspace) are always in the system prompt and kept short. The rest are listed
  by name and when to read them, and the agent loads one with `skill_read` when a task
  needs it, so reviewing an incident reads PagerDuty and Datadog first. A skill becomes
  core with `core: true` in its front matter. Thirteen ship with `ov`: Working Style (look
  first, ask, verify, time zones, changes), Writing for People (case comments, emails,
  tickets and documents: short, plain, facts only), OneVizion Basics (the data model), OV CLI (the tools,
  which source to use for what depending on your privileges, API pitfalls, and how to
  query without loading an instance), Workspace, OneVizion Reference (tables, logs, forms,
  grids and rule bind variables), PL/SQL Best Practices (platform APIs instead of raw DML,
  rules and DB packages, naming, layout), External Widgets (building single-file widgets
  that read live data, previewed with `browser_preview`), OneTeam Basics (cases, issues and error reports on trackor.onevizion.com),
  Issue Life Cycle (statuses, issue tasks, versions and backports), TCE Best Practices
  (working a case and the case reply style), Datadog and PagerDuty (the last three tool
  skills only while set up). These bundled skills are read-only and update with `ov`;
  switch any off, or **Clone to edit** one (the copy is yours to change and the original
  turns off), or write your own. The agent never changes skills itself.
- **Memory** holds what the agent saved with `memory_save` to keep across threads: your
  corrections and preferences (tied to the skill they refine) and facts about an instance.
  Every memory is in the system prompt; edit or forget any of them here.
- **Workspace** is one folder with your code (for example the platform repo and your
  Vizion Hub modules side by side). The agent searches, reads, edits and creates files and
  runs commands (git, builds, tests) only inside it. Add notes so it knows where things
  are. See [Coding in the workspace](#coding-in-the-workspace).
- **Instances** lists your `ov` sign-ins and signs in to new ones, on the instance's own
  login page shown inside the app once it needs you (single sign-on that finishes by itself
  shows no window at all), in a separate window, or with an API token (access
  key and secret key from Admin > Auth Tokens). Right after a sign-in it checks what your
  account can use there and shows it under the instance: the platform version and edition,
  and Test SQL, component export and import, schema metadata, the platform DB source and
  the MCP server. The check reads `/v3/privs` and `/v3/server_info`; the edition comes from
  the instance's main page while the web session is fresh, so a sign-in older than its web
  session keeps the edition it read before. Press the refresh icon to check again. The agent
  is told this for every instance and picks its sources from it: Test SQL where allowed,
  otherwise component exports, the platform DB source and the API.
- **Cost** shows Claude usage as an estimated dollar value from Claude Code (not billed per
  request), Copilot usage in credits, and usage of your own server in tokens: for Copilot,
  your plan and the credits used this billing cycle across all your Copilot use, then OV
  Agent's own usage, requests and tokens per day, per model and per thread. The Copilot
  numbers are the credits Copilot reports for each request; threads from before usage was
  recorded show "Not tracked".
- **Profile** holds your name and standing instructions, added to every thread.

Settings > Provider holds everything about who runs the agent: the provider, its sign-in
or connection, the main and fast models, and the **Reasoning** level (how hard models think;
each model gets the nearest level it supports). Preferences hold notifications, the tab
badge and the step limit.

A message sent while the agent works is **queued** above the composer and sent after the turn.
Each queued message can be edited, removed, or sent with **Steer** so the agent picks it up at
its next step.

The composer understands a few triggers. Arrow keys move through the menu, Enter or Tab
picks, Escape closes it:

- **/** at the start of a message runs a command: `/compact`, `/branch`, `/find`, `/export`,
  `/settle`, `/stop`, `/new`, `/access <mode>`, and on Home `/instance <alias>`. Skills are
  listed there too.
- **$** picks a skill. Its text is sent along with the message.
- **@** mentions an attached file, an object on the thread's instance (trackor types, fields,
  rules, imports and so on, once its map is built), another thread, or a workspace file or folder.
- Pasted, dropped and attached files go in as chips where the cursor is, so the agent knows
  which file you mean. Deleting the chip removes the file, and the other way around.
- With the instance map built, object references you type (`id.site.tt`, a quoted field name,
  `PKG.proc`) are underlined.
- Arrow up in an empty composer brings back your earlier messages in the thread.

In a thread:

- The header shows its credits (hover for tokens and models), its findings, and a **...**
  menu: pin, snooze, findings, branch, continue in a new thread, export as Markdown, settle,
  and delete (removes its messages and files for good). Click the instance in the
  subtitle for its sign-in state and to check its platform version and response time.
- Mentions like "rule 123" link to their page on the instance when that ID appeared in the
  agent's tool results; links to IDs it never looked up get a warning.
- Ctrl+F finds text anywhere in the thread, including turns not loaded yet.

Each sidebar thread has the same **...** menu. Snooze offers in 1 hour, in 3 hours, tomorrow,
next week or a custom time; snoozed and settled threads wait in their own shelves at the
bottom. Undo any of these from the toast or with Ctrl+Z for five seconds. Ctrl+K opens the
command palette; it finds threads by title and by what was said in them. Press ? for every
keyboard shortcut.

### Branches, asides and findings

A thread that already knows an instance and what was checked there does not have to take
every side question. Start a new thread from it instead:

- **Branch from here** (on an answer) makes a new thread with exactly the context up to that
  answer: the same messages, model, instance and access, and the files in the run folder. The
  branch shows the turns it came with, collapsed and dimmed, and the parent stays as it was.
  With Claude the session itself is forked, so the cached context carries over.
- **Retry as branch** (on one of your messages) reruns that message in a new branch and keeps
  the original answer in the parent. **Retry from here** still rewinds the thread itself.
- **Aside** (next to the access picker) sends the message to a new branch from the latest
  answer, so several unrelated questions can run at once with the same context while the
  main thread stays on topic. Asides work while the main thread is busy; they start from its
  last finished turn.
- **Bring back** (in a branch's header) drafts a short note of what the branch found, which
  you edit and send. The parent gets it as a card and as context with its next message; it
  never starts a turn there.
- **Continue in a new thread** carries over a summary instead of the exact context.

Branches sit under their parent in the sidebar, and the parent lists the threads started
from it. Data changes made before a branch stay with the parent: a branch cannot revert them
and cannot rerun the messages it came with, so nothing is undone or applied twice.

**Findings** are facts verified in a thread, like a confirmed cause, a count or a setting. The
agent saves them with `finding_save`, and you can add, edit or delete them from the header
(or from **...** > Findings while there are none yet).
Branches carry the findings made before them, and **New thread from findings** starts a clean
thread that knows only those facts, the instance and the files: much smaller than a branch.
The agent can also look for earlier work with `thread_search` and open it with `thread_read`.

The agent can work with threads the way you do from the sidebar, when you ask it to: start a
thread that works on its own prompt in parallel (`thread_create`, with at most this thread's
access), message another thread (`thread_send`), wait for its reply (`thread_wait`), stop it
(`thread_stop`), and rename, pin, snooze, wake, settle or reopen any thread, this one included
(`thread_update`). Messages it sends end with a link back to the thread they came from. A
message to a thread with more access than the sender waits for your approval.

The agent's tools come in groups, and the system prompt lists the ones a thread has:

| Group | Tools |
| --- | --- |
| OV CLI | `ov` (any ov command), `ov_sql`, `ov_export` (component export to workspace files), `ov_import` (component import from an export file; dry run first, then approval), `ov_search` (trackor search), `ov_map` (Map lookup), `ov_update` (field values on many trackors, shown as an old and new grid, then approval), `ov_case` (a trackor support case), `ov_propose` (a proposed change shown as a diff card; nothing is applied); on AI Enabled instances where your account may use them, `ov_mcp` (the instance's MCP server) and `ov_ddl` (the platform's table DDL and package source) |
| Browser | `browser_open` (a signed-in instance in the live browser beside the chat), `browser_preview` (runs a widget file inside the instance, the way an External Widget runs; needs approval), `browser_run` (hands one task to the fast model, which clicks and types while you watch), `browser_close` |
| Workspace | `ws_list`, `ws_search`, `ws_read`, `ws_edit`, `ws_write`, `ws_run` (only while a workspace folder is set) |
| Datadog | `dd_logs`, `dd_metrics`, `dd_monitors`, `dd_events`, `dd_apm` |
| PagerDuty | `pd_incidents`, `pd_incident`, `pd_oncall`, `pd_directory`; with changes allowed also `pd_note`, `pd_ack`, `pd_resolve`, `pd_escalate`, `pd_reassign`, `pd_snooze` |
| Skills | `skill_read` |
| Threads | `thread_list`, `thread_read` (another thread), `thread_search` (every other thread, by title and messages), `thread_create`, `thread_send`, `thread_update` (rename, pin, snooze, settle), `thread_stop`, `thread_wait` |
| Run | `run_read` (attachments, exports and long output in the run folder), `run_grid` (records as a grid in the thread), `run_wait` (wait for a job or a value to change), `run_ask`, `run_report` |

The browser beside the chat is the one you and the agent share. While it is open, the agent
changes things only through the page, and closing the browser itself does not lift that
until you write again. Every browser step waits until the page has really finished
loading: no request still running and no loader on screen. The pane shows how long it has
waited, with **Stop waiting**, and after two minutes you choose whether to keep waiting; a
slow page is never counted as a failure. When a page is busy or showing a dialog, the pane
says so instead of going blank.

### Grids and data changes

When the answer is a list of records, the agent shows it as a grid in the thread: typed
columns (trackor keys link to their trackor, other columns to their form, statuses as
colored chips, numbers right-aligned), click a header to sort, type to filter. A grid made
from a query or an API call has **Re-run**, which runs it again on the instance, read-only.
Up to 1000 rows per grid.

`ov_update` changes field values on many trackors at once. It reads the current values
itself and shows a grid with the old and new value of every cell; trackors that already
have the new values are greyed out and skipped. Nothing is written until you approve it
like any other change (a Read-only thread only shows the grid). It then writes each trackor
through the API, with a progress bar, and the grid shows which rows failed and why, for
example a rule that rejected the change. **Revert** asks the agent to put the old values
back, which needs your approval again.

Nothing leaves your machine except calls to your instances and to the provider that runs
the agent (Claude through Claude Code, GitHub Copilot, or your own server). The server listens on 127.0.0.1
only. History and uploads live in `~/.ov/agent`; the GitHub token is kept in the vault with
your other credentials. Claude Code keeps its own sign-in and transcripts under `~/.claude`.

### Coding in the workspace

1. Settings > Workspace: enter the folder, for example `C:\Projects\OneVizion`, and a few
   notes ("ov/ is the platform repo, Modules/ holds Vizion Hub modules; clone new ones
   there"). Save.
2. Ask for code work in a normal thread: "Clone the sftp module into Modules and add retry to
   the upload", "Why does TestSqlApiControllerV3 reject this query?", "Fix the failing rule
   package and run its tests". The agent finds files with `ws_search`, reads them with
   `ws_read`, changes them with `ws_edit` and `ws_write`, and runs `git`, builds and tests
   with `ws_run`. Every step shows up in the thread.
3. Every command is judged by the fast model before it runs. Commands that only read run
   straight away. Commands that change anything (commits, installs, builds, tests) need an
   access mode other than Read-only. In Always ask, pushes, pull request actions, remote
   writes, deletes, scripts it cannot see into and paths outside the workspace also wait for
   your Approve, showing the exact command, folder and reason. The judgement shows on the
   command's row. Edits with `ws_edit` and `ws_write` need a mode other than Read-only too.

GitHub work (pull requests, their diffs, review comments, checks, issues) goes through the
`gh` CLI in the workspace: install it and run `gh auth login` once. Reading is free; posting
a comment or review, creating, merging or closing anything, or `gh api` writes wait for
your approval.

The agent commits only when you ask and never pushes without your approval. Paths in the
`ws_` tools cannot leave the workspace; a shell command could, which is why those need your
approval.

**Instance map** shows how an instance's configuration fits together: trackor types and
their relations, fields, rules and what triggers them, automations, imports, reports,
notifications, workflows and modules, plus the fields each rule, import and report uses in
its SQL. Pick an instance and Build: it reads the configuration with read-only SQL (about a
minute on a large instance) and caches it in `~/.ov/agent/graphs`. Without the Test SQL
privilege it is built from component exports and the API instead (a few minutes on a large
instance, Components Export/Import read access needed); that map has no workflows and no
invalid-object flags, the subtitle says it came from exports, and a warning lists any part
whose export failed. The Code explorer then reads code from a one-item export, and run
history says it needs Test SQL.
Start from a hotspot or search, double-click an object to bring in what it links to, and use
"Ask the agent" on any object. The agent uses the same map in threads (`ov_map`) to see
what depends on something before it touches it. Links found in SQL text are best-effort.
DB packages are objects on the map too: their bodies come from one component export, so a package
links to the fields, trackor types and packages it uses and to the rules that call it. Only
clean references count as links: quoted names (`'P_STATUS'`), config ids, `id.*` object
references (`id.project.cf.p_status`, `id.get('id.site.tt')`) and `PACKAGE.procedure` calls.

**Code explorer** is a read-only code browser over the same map. Pick a rule, DB package,
trackor type, import, report, workflow, automation or notification in the tree to open its
code in a tab. References in the code sit on a pill in their object's color: hover for a
card with what it is and how it is referenced, click to open. The panel on the right shows
status and trigger, quick static checks (SELECT INTO without a no-data handler, queries
inside loops, COMMIT in a rule, swallowed errors, unknown hard-coded ids and similar),
recent runs and errors, and everything the object links to.

Every object, on the Instance map, in the Code explorer and in a code hover card, has the same actions:
**Ask the agent** opens New thread with a prompt filled in for you to edit and send, **Open in
Code explorer** opens its code, **Show on map** jumps to it on the Instance map, and the arrow
opens it in OneVizion. The Code explorer adds **Review with AI** for objects with code.

**Datadog** (optional) adds the server side. In Settings > Integrations, connect it with
your own keys: an **API key** (Organization Settings > API Keys) and an **application key**
from Personal Settings > Application Keys, ideally limited to the read-only scopes the
connect dialog lists (`logs_read_data`, `logs_read_index_data`, `metrics_read`,
`timeseries_query`, `monitors_read`, `events_read`, `apm_read`, `hosts_read`). The dialog
checks both keys, shows what the application key can read, and stores them in the OS
vault; nothing is written to the code or shared. Then, under **Servers and database per
instance**, pick what each instance runs on: its web and app servers and replicas, and its
database. **Detect** reads Datadog's host list and groups hosts under the instance whose
name appears in their host name after the machine's own name (`web01.acme.example` and
`app01.acme-vpc.example` belong to `acme`; the longest instance name wins, so `acme` never
takes `dev-acme`'s servers), then suggests the database those servers' Oracle agent watches.
It fills only empty picks and shows a suggestion next to a saved pick it disagrees with.
Each server's role is its machine name without the number (`web`, `app`). Adjust the chips,
or write any Datadog filter instead; a tenant shares its host's servers unless you give it
its own. Nothing is used until you save.

Once connected, threads get read-only Datadog tools (`dd_logs` with message grouping,
`dd_metrics`, `dd_monitors`, `dd_events`, `dd_apm`), offered only for
what the key can read, with a `role` option to look at one kind of server.

The **Instance health** page shows one instance at a time. Every tile has a fixed size,
loads on its own, and is labeled with where its data comes from:

- The overview gives a verdict taken only from alerts and limits: PagerDuty incidents,
  Datadog monitors, APM p95 latency and error rate, server and database metrics against
  their limits, and maintenance in progress in OneTeam.
- **PagerDuty incidents**: open and recent incidents (expand one for the alert and its
  timeline) and who is on call.
- **Datadog monitors**: every monitor that watches the instance, matched by the state of its
  own groups (its servers' `host` and its database's `dbinstanceidentifier` or `server`), or
  by its site name for synthetics. A multi-alert monitor is shown in the state of this
  instance's groups, not of the whole monitor.
- **OneTeam maintenance**: deployments, restarts and database work from the Maintenance
  trackor on `trackor.onevizion.com`, matched by the instance's website or its servers, in
  progress, planned, and from the last 30 days. Window times are read as US Eastern.
- **Requests and latency**: request and error counts from APM trace metrics (not sampled),
  p95 from traced web requests, with maintenance windows and incidents on the same time
  axis. When APM data stops before the end of the window, the tile says since when and
  names the maintenance that started around then.
- Slowest endpoints, and each server and the database as meters for now with the worst
  point of the window marked.

Every tile has Ask, which opens New thread with a prompt about that tile. A tile your key or
sign-in cannot read says so instead of failing. Nothing on the page writes to Datadog,
PagerDuty, OneTeam or the instance. Without Datadog, the page offers to ask the agent for a
health check from the instance alone: failed runs, the error log and queues.

Your Datadog admins can see application keys and may audit their use, and logs the
agent reads in a thread go to the agent's provider like any other tool result.

**PagerDuty** (optional) adds incidents and on-call. In Settings > Integrations, connect it
with your account address (e.g. `yourcompany.pagerduty.com`, which also picks the US or EU
region) and a personal **API user token** from My Profile > User Settings > Create API User
Token. The token is checked and stored in the vault. There is
nothing to map: services are shared, so each incident is tied to an instance by what its
alert names - OV monitoring's `website` field, the database on database alerts (learned from
website alerts that carry both), or the host or `[Instance]` tag in a Datadog alert. Threads get `pd_incidents`,
`pd_incident` (timeline, alerts and notes) and `pd_oncall`, and Instance health shows
open and recent incidents and who is on call for the policies that paged, and counts
open incidents in its verdict, even before the instance is matched in Datadog.

With a thread's access mode above Read-only, the agent can also change incidents: add
notes, acknowledge, resolve, snooze, escalate to a level, and reassign to another escalation
policy or to people (pd_directory finds them by name). In Always ask each change waits for
your Approve. PagerDuty records every change as you. These need a full-access user token; a read-only one is refused
with a message saying so. PagerDuty admins can see and revoke user tokens.

`ov agent --port 5181` picks another port; `--no-open` skips opening the browser.

### Your own model server

Pick **vLLM** as the provider in Settings > Provider, then enter the server's
base URL and, if it needs one, an API key. `ov` checks the URL by listing `/models`; the
key is kept in the vault. The served models appear in the model pickers.

The agent needs tool calls. With vLLM, start the server with tool calling on, and a
reasoning parser if the model thinks out loud:

```bash
vllm serve Qwen/Qwen3-32B --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3
```

Under the provider, **Served models** lists each model with two settings the API cannot
report:

- **Context window**: vLLM reports `max_model_len` and it is filled in; other servers may
  not, and then you set it. The agent needs at least 32,768 tokens, and compacts the thread
  when it nears the window.
- **Sees images**: turn it on for vision models, so screenshots and attached images reach
  the model.

A model's reasoning, when the server streams it, shows above its reply under
**Reasoning**, collapsed. It is only shown; it is never sent back to the model. Usage is
counted in tokens, since nothing is billed.

## Files on disk

Everything lives in `~/.ov` (`ov --home` prints the path, `OV_HOME` overrides it):

```
~/.ov/
  config.json      settings and the list of signed-in instances, no secrets
  browser/         Playwright profile, so login remembers you
  spec/            cached OpenAPI schema, one file per instance and group
  cache/           cached API responses
  downloads/       files written by --out
  agent/           agent history (agent.db), run folders, uploads, Maps
  vault            every secret, encrypted
```

Bearer tokens, session cookies and integration keys live in `~/.ov/vault`, encrypted with
AES-256-GCM. Its key is the only entry in the OS keyring (Windows Credential Manager, macOS
Keychain, or the Secret Service on Linux). Without a keyring, `ov` stops and asks for
`OV_CREDENTIALS=file`, which keeps the key in `~/.ov/vault.key`, owner-only. A vault whose
key is gone cannot be read; delete it and sign in again.

Directories are created owner-only and files are replaced atomically under a lock, so two
`ov` processes refreshing tokens at once cannot corrupt the config. On Windows the
permission bits are not enforced; your profile's ACL is what protects `~/.ov` there.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | success |
| 1 | general error, including an instance that could not be reached |
| 2 | bad command line |
| 3 | not logged in, or the session expired |
| 4 | no such operation, record or instance |
| 5 | the API returned an error, or the schema could not be read |
| 6 | authenticated, but the server answered 403 |
| 7 | blocked by read-only mode (`OV_READONLY`) |
| 8 | the agent database needs an upgrade but a running `ov agent` has it open |

## Privileges

The CLI can only reach what your account can. Three matter for the CLI itself:

| Module | Priv | Needed for |
|---|---|---|
| Widget | Read | minting the web session token, so `ov login` without `--token` |
| API Docs | Read | reading the schema, so the generated commands and `ov api` |
| Web Services | Read | essentially every `/api/v3` endpoint |

Without **API Docs** you still get `ov request`. Without **Widget** you can still sign in
with `--token`.

Note that OneVizion does not answer 403 for every privilege failure. A missing field-level
privilege comes back as HTTP 500 with an explanatory message, so it surfaces as exit 5
rather than exit 6. Read the message, not the exit code, when a call is refused.

## Use from an AI agent

`ov agent` is the built-in one. To use `ov` from another agent (Claude Code, Copilot CLI,
your own): every command speaks `--json` and maps failures onto distinct exit codes, so `ov`
works as a tool. [`SKILL.md`](SKILL.md) is the brief: auth model, how to discover
endpoints, JSON shapes, exit codes, and the operations the agent should leave to you.

It is told not to run `ov login`, which waits on a browser window, and not to read the
stored credentials. Run the agent with `OV_READONLY=1` if it should only look.

## Contributing

Issues and pull requests are welcome.

```bash
git clone https://github.com/Just-Bax/ov-cli
cd ov-cli

uv run --extra dev pytest -q
uv run --extra dev ruff check src tests
uv run --extra dev ruff format --check src tests
```

The agent's UI is React in `web/`. Its build is committed to `src/ov/agent/static`, so
installing `ov` never needs Node. After changing it:

```bash
cd web
pnpm install
pnpm dev          # http://localhost:5179, proxies /api to a running `ov agent`
pnpm check        # typecheck + prettier
pnpm build        # writes src/ov/agent/static; commit the result
```

There is no CI. A pre-commit hook in `.githooks` runs ruff and the unit tests when Python files are staged, and `pnpm check` and the build when `web/` files are; turn it on once with `git config core.hooksPath .githooks`.

The layout follows the request path: `client.py` speaks HTTP and owns the two auth
schemes, `auth.py` mints tokens, `session.py` keeps one credential set per instance and
resolves what `-i` names, `spec.py` turns the OpenAPI document into the `Operation`
objects everything else works from, `invoke.py` maps command line input onto one HTTP
request, `service.py` is the only API access the commands get, and `cli/commands/` holds
one module per command group. `cli/dynamic.py` is what turns a schema tag into commands.
`agent/` is the agent:

- `api/`: the local HTTP server. `handler.py` routes requests and serves the built UI,
  `routes/` holds one module per area (settings, instances, integrations, threads, browser),
  `server.py` starts it.
- `engine/`: threads. `run.py` is a thread's `Run`, put together from one mixin per concern
  (`run_events.py`, `run_tools.py`, `run_queue.py`, `run_questions.py` and so on);
  `run_manager.py` keeps the live ones. `state.py` mirrors `web/shared/reduce.ts`.
- `providers/`: who runs the model. `base.py` is the interface, `claude.py` drives Claude
  Code, and `chat.py` plus `chat_turn.py` are the shared loop for chat-completions providers
  (`copilot.py`, `openai_compatible.py`).
- `integrations/`: outside services: Claude, Copilot, OpenAI-compatible servers (with the
  shared streaming client in `chat_completions.py`), Datadog and PagerDuty.
- `tools/`: what the model may call, one module per group; each `ov` call is a read-only
  subprocess unless the thread allows changes.
- `instances/`: the instance map, code explorer and component export and import.
- `skills/`: the bundled skills; `workspace.py` is the code workspace.

The agent database is SQLite at `~/.ov/agent/agent.db`, accessed through SQLAlchemy in
`agent/storage/db.py`, with the tables declared in `agent/storage/models.py`. A new database
is created straight from the models. Alembic migrations in `agent/storage/migrations/versions`
upgrade existing ones when the agent first opens them, writing a copy next to the database as
`agent.<revision>.bak.db` first. Revision 0020 is the oldest database that can still be
upgraded; an older one stops with a message saying which version of ov to upgrade it with.
To change the schema, edit `models.py`, then generate and review a migration:

```bash
uv run alembic revision --autogenerate --rev-id 0022 -m "what changed"
```

`alembic.ini` points the command at `~/.ov` (or `OV_HOME`), so set `OV_HOME` to a scratch
folder while generating. `test_migrations.py` upgrades `tests/fixtures/agent_0020.sql` and
fails unless the result is exactly the schema the models create, defaults and constraints
included.

Tests use a recorded OpenAPI document and a mock transport, so `pytest` never touches the
network. `test_login_browser.py` is the exception: it starts a real headless Chromium
against a local stand-in for OneVizion, because the sign-in wait depends on how Playwright
delivers browser events and that cannot be checked with fakes. It skips itself if the
browser is not installed.

The wordmark, mark, app icon, colors and artwork are in `brand/`; open `brand/index.html`.

## License

[Apache-2.0](LICENSE) - Copyright 2026 Isfandiyor Baxtiyorov. See [NOTICE](NOTICE).

This is an unofficial client. It is not affiliated with, endorsed by, or supported by
OneVizion, Inc. It reads only what your own account can already see, using your own
session.

The license covers this code only. It grants no rights in the OneVizion name or marks,
the OneVizion platform, its API, or any instance; access to an instance is governed by
your own agreement with its operator.
