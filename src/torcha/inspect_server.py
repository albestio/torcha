# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The loopback server of the inspection surface.

It binds `127.0.0.1` and nothing else, and it refuses a request that did not come
from its own origin: the pages may run `torcha start` and `torcha handoff
catch-up`, so a
browser tab anywhere on the machine must not be able to make it act. The four
guards are independent on purpose --

1. the socket is loopback only, so nothing off this machine can connect;
2. `Host` must be this server's own address and port, which is what closes DNS
   rebinding (an attacker's name resolving to 127.0.0.1 arrives as its own name);
3. an action is `POST` only, and its form must carry the per-run token;
4. no `Access-Control-Allow-Origin` header is ever sent and the CSP forbids
   frames, so a cross-site page can neither read the answers nor frame the form.

The token is compared with `hmac.compare_digest` and never appears in a URL the
browser puts in its history: it travels in a hidden field of the page that was
served from here.
"""

from __future__ import annotations

import hmac
import io
import secrets
import sys
import threading
import traceback
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlsplit

from .errors import TorchaError
from .inspect_page import find_role, render_index, render_role

DEFAULT_PORT = 8756
"""The port the human can remember and type; `--port` changes it."""

BOUND_HOST = "127.0.0.1"
"""The only address the socket is ever bound to."""

LOCAL_NAMES = (BOUND_HOST, "localhost")
"""Host names that address this socket from this machine."""

MAX_FORM = 4096
"""A form is a token field; anything larger was not sent by the page served here."""

CONTENT_SECURITY_POLICY = (
    "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
    "base-uri 'none'; frame-ancestors 'none'")

Action = Callable[[str], int]


class Splitter(io.TextIOBase):
    """The stream one request writes to: its own buffer, else the real stream.

    `contextlib.redirect_stdout` replaces `sys.stdout` for the whole process, so a
    read served while an action ran printed its own lines into that action's
    captured output -- the result page showed the traffic of a page nobody asked
    it about. This routes per thread instead: the thread running an action
    captures, and every other thread writes where it always did.
    """

    def __init__(self, real: Any, state: threading.local, attribute: str) -> None:
        self._real = real
        self._state = state
        self._attribute = attribute

    def write(self, text: str) -> int:
        buffer = getattr(self._state, self._attribute, None)
        (buffer if buffer is not None else self._real).write(text)
        return len(text)

    def flush(self) -> None:
        buffer = getattr(self._state, self._attribute, None)
        if buffer is not None:
            buffer.flush()
        self._real.flush()

    def isatty(self) -> bool:
        return False

    @property
    def encoding(self) -> str | None:
        return getattr(self._real, "encoding", "utf-8")


class Surface:
    """What the server serves: a model to read and the actions it may run.

    `loader` is called once per request, so every page reflects the world at the
    moment it was asked for. `actions` maps the last path segment to something
    that returns an exit code, and the lock serialises them: replacing a tab while
    another request replaces the next one is the one thing a local UI must not do
    concurrently.
    """

    def __init__(self, loader: Callable[[], dict[str, Any]],
                 actions: dict[str, Action], *, token: str | None = None) -> None:
        self.loader = loader
        self.actions = actions
        self.token = token or secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        # Where a thread that is running an action writes: per request, never a
        # process-wide redirect.
        self.state = threading.local()
        self._saved: tuple[Any, Any] | None = None

    def capture(self, out: StringIO, err: StringIO) -> None:
        """Make this thread's writes land in these two buffers, and only this one."""
        if self._saved is not None:
            return
        self._saved = (sys.stdout, sys.stderr)
        sys.stdout = Splitter(self._saved[0], self.state, "stdout")
        sys.stderr = Splitter(self._saved[1], self.state, "stderr")
        self.state.stdout = out
        self.state.stderr = err

    def release(self) -> None:
        """Stop capturing: this thread's writes go back where they were."""
        saved, self._saved = self._saved, None
        self.state.stdout = None
        self.state.stderr = None
        if saved is not None:
            sys.stdout, sys.stderr = saved


class Handler(BaseHTTPRequestHandler):
    """One class of routes: the team, a role, and a role's action."""

    surface: Surface
    server_version = "torcha-inspect"
    sys_version = ""
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        """Nothing per request: the command prints its URL once and stays quiet."""

    # --- routing ------------------------------------------------------------

    def do_GET(self) -> None:
        self._route()

    def do_POST(self) -> None:
        self._route()

    def _route(self) -> None:
        if not self._host_is_ours():
            self._fail(403, "This surface answers only on its own loopback address.")
            return
        target = urlsplit(self.path)
        segments = [unquote(part) for part in target.path.split("/") if part]
        query = parse_qs(target.query)
        if not segments:
            self._page(None, query)
            return
        if segments[0] != "role" or len(segments) < 2:
            self._fail(404, "No such page.")
            return
        if len(segments) == 2:
            self._page(segments[1], query)
            return
        if len(segments) == 3:
            if self.command != "POST":
                self._fail(405, "An action runs only with POST.", allow="POST")
                return
            self._action(segments[1], segments[2])
            return
        self._fail(404, "No such page.")

    # --- the two reads ------------------------------------------------------

    def _page(self, role_key: str | None, query: dict[str, list[str]]) -> None:
        model = self._model()
        if model is None:
            return
        if role_key is None:
            self._send(200, render_index(model, token=self.surface.token))
            return
        role = find_role(model, role_key)
        if role is None:
            self._fail(404, f"There is no role {role_key!r} in agents.json.")
            return
        mode = (query.get("mode") or [role["prompt"]["configured_mode"]])[0]
        self._send(200, render_role(role, mode=mode, token=self.surface.token))

    # --- the one write path -------------------------------------------------

    def _action(self, role_key: str, name: str) -> None:
        if not self._origin_is_ours():
            self._fail(403, "An action must come from this surface's own page.")
            return
        form = self._form()
        if form is None:
            return
        given = (form.get("token") or [""])[0]
        # Compared as bytes: `compare_digest` refuses two non-ASCII `str`s, and a
        # token that cannot be compared is a token that is not equal.
        if not hmac.compare_digest(given.encode("utf-8"),
                                   self.surface.token.encode("utf-8")):
            self._fail(403, "The action needs the token of this run.")
            return
        action = self.surface.actions.get(name)
        if action is None:
            self._fail(404, f"There is no action {name!r}.")
            return
        result = self._perform(name, role_key, action)
        model = self._model()
        if model is None:
            return
        role = find_role(model, role_key)
        if role is None:
            self._fail(404, f"There is no role {role_key!r} in agents.json.")
            return
        self._send(200, render_role(role, mode=role["prompt"]["configured_mode"],
                                    token=self.surface.token, result=result))

    def _perform(self, name: str, role_key: str, action: Action) -> dict[str, Any]:
        """Run one action, capture what it prints, and never let it kill the server."""
        out, err = StringIO(), StringIO()
        failure: BaseException | None = None
        with self.surface.lock:
            self.surface.capture(out, err)
            try:
                try:
                    code = int(action(role_key))
                except TorchaError as exc:
                    print(f"[torcha] ERROR: {exc}", file=sys.stderr)
                    code = 1
                except Exception as exc:            # noqa: BLE001 - the page survives
                    failure = exc
                    print(f"[torcha] ERROR: {exc!r}", file=sys.stderr)
                    code = 1
            finally:
                self.surface.release()
        if failure is not None:
            traceback.print_exception(type(failure), failure, failure.__traceback__)
        return {"action": name, "role": role_key, "exit_code": code,
                "stdout": out.getvalue(), "stderr": err.getvalue()}

    # --- requests -----------------------------------------------------------

    def _model(self) -> dict[str, Any] | None:
        try:
            return self.surface.loader()
        except TorchaError as exc:
            self._fail(503, str(exc))
            return None

    def _form(self) -> dict[str, list[str]] | None:
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = 0
        if size > MAX_FORM:
            self._fail(413, "That form is larger than this surface accepts.")
            return None
        raw = self.rfile.read(size).decode("utf-8", "replace") if size > 0 else ""
        return parse_qs(raw, keep_blank_values=True)

    def _host_is_ours(self) -> bool:
        """Is the `Host` this server's own address? A rebound name is not."""
        host = (self.headers.get("Host") or "").strip().lower()
        port = self.server.server_address[1]
        return host in {f"{name}:{port}" for name in LOCAL_NAMES}

    def _origin_is_ours(self) -> bool:
        """Does an `Origin`, when the browser sends one, name this surface too?"""
        origin = (self.headers.get("Origin") or "").strip().lower()
        if not origin:
            return True
        port = self.server.server_address[1]
        return origin in {f"http://{name}:{port}" for name in LOCAL_NAMES}

    # --- answers ------------------------------------------------------------

    def _send(self, status: int, text: str, *, allow: str | None = None) -> None:
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        if allow:
            self.send_header("Allow", allow)
        self.end_headers()
        self.wfile.write(body)

    def _fail(self, status: int, message: str, *, allow: str | None = None) -> None:
        self._send(status,
                   "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
                   f"<title>{status}</title></head><body><p>{escape(message)}</p>"
                   "<p><a href=\"/\">the team</a></p></body></html>", allow=allow)


def make_server(surface: Surface, *, host: str = BOUND_HOST,
                port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    """A server for this surface, bound to loopback and to nothing else."""
    if host != BOUND_HOST:
        raise TorchaError(
            f"The inspection surface answers only on {BOUND_HOST}, and {host!r} "
            f"is not that address: it runs commands, so it is never exposed.")
    handler = type("TorchaInspectHandler", (Handler,), {"surface": surface})
    return Server((BOUND_HOST, port), handler, surface)


class Server(ThreadingHTTPServer):
    """The socket, its handlers, and the surface they serve.

    The streams are not replaced here: an action installs the splitter for the
    length of that action (`Surface.capture`). A stream swapped when the server
    starts is a stream a test harness, a wrapper or a library may have replaced by
    the time the first request arrives, and the action would then capture nothing.
    """

    daemon_threads = True

    def __init__(self, address: tuple[str, int], handler: type[Handler],
                 surface: Surface) -> None:
        super().__init__(address, handler)
        self.surface = surface
