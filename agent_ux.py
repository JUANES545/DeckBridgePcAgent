"""
Minimal console UX for the DeckBridge LAN agent: structured status, pairing blocks,
QR deeplink, and a lightweight stdin command loop (no desktop GUI).

All stdout here is meant for the human operator; HTTP request lines are filtered separately.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

if TYPE_CHECKING:
    from pairing_manager import PairingManager, PairingSession

_LOG = logging.getLogger("deckbridge.agent")

W = 62


def _rule(char: str = "─") -> str:
    return char * W


def _box(title: str, lines: list[str]) -> str:
    out = [f"╔{_rule('═')}╗", f"║ {title[: W - 4]:<{W - 4}} ║", f"╠{_rule('═')}╣"]
    for ln in lines:
        s = ln[: W - 4] if len(ln) > W - 4 else ln
        out.append(f"║ {s:<{W - 4}} ║")
    out.append(f"╚{_rule('═')}╝")
    return "\n".join(out)


def build_deeplink(host: str, http_port: int, session_id: str | None) -> str:
    """Same shape as Android `DeckbridgePairingPayload.toQrPayload`."""
    h = quote(host.strip(), safe="")
    if session_id and session_id.strip():
        sid = quote(session_id.strip(), safe="")
        return f"deckbridge://pair?h={h}&p={http_port}&sid={sid}&v=1"
    return f"deckbridge://pair?h={h}&p={http_port}&v=1"


def operational_label(pm: PairingManager, last_client_ms: float | None) -> str:
    """
    High-level UX state (not identical to pairing_manager.agent_pairing_state strings).
    """
    try:
        st = pm.agent_pairing_state()
        pr = pm.paired_record()
    except Exception:
        return "error"
    now = time.monotonic()
    recent = last_client_ms is not None and (now - last_client_ms) < 45.0
    if pr is not None and recent:
        return "connected"
    if pr is not None:
        return "paired"
    if st in ("waiting_for_confirmation", "paired_with_pending"):
        return "waiting_for_pairing"
    return "idle"


class AgentUx:
    """Thread-safe operator console + last pairing hints for menu actions."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._lan_ip = "127.0.0.1"
        self._http_port = 8765
        self._state_dir = Path.home() / ".deckbridge"
        self._last_pending_code: str | None = None
        self._last_pending_sid: str | None = None
        self._last_pending_expires_ms: int = 0
        self._last_pending_name: str = ""
        self._last_client_monotonic: float | None = None
        self._startup_error: str | None = None

    def configure(self, lan_ip: str, http_port: int, state_dir: Path) -> None:
        with self._lock:
            self._lan_ip = lan_ip.strip() or "127.0.0.1"
            self._http_port = int(http_port)
            self._state_dir = state_dir

    def set_startup_error(self, msg: str | None) -> None:
        with self._lock:
            self._startup_error = msg

    def note_client_activity(self) -> None:
        with self._lock:
            self._last_client_monotonic = time.monotonic()

    def on_server_ready(self, state_dir: Path, http_port: int, lan_ip: str) -> None:
        self.configure(lan_ip, http_port, state_dir)
        lines = [
            f"HTTP   : http://{lan_ip}:{http_port}/  (bind 0.0.0.0:{http_port})",
            f"Health : GET http://{lan_ip}:{http_port}/health",
            f"Action : POST …/action  (needs pair token when paired)",
            f"State  : {state_dir}",
            "Discovery: UDP port 8766 (phone finds this PC on LAN)",
            "",
            "Interactive commands (type then Enter):  h help | s status | p pairing",
            "  a approve last code | r reject | u unpair | d deeplink | q quit",
        ]
        if self._startup_error:
            lines += ["", f"! {self._startup_error}"]
        _emit(_box("DeckBridge agent — started", lines))

    def on_pairing_session_created(self, pm: PairingManager, sess: PairingSession) -> None:
        with self._lock:
            self._last_pending_code = sess.pairing_code
            self._last_pending_sid = sess.session_id
            self._last_pending_expires_ms = sess.expires_ms
            self._last_pending_name = sess.mobile_display_name
        deeplink = build_deeplink(self._lan_ip, self._http_port, sess.session_id)
        curl = (
            f'curl -s -X POST http://127.0.0.1:{self._http_port}/v1/pairing/host/respond '
            f'-H "Content-Type: application/json" '
            f"-d '{{\"pairing_code\":\"{sess.pairing_code}\",\"approve\":true}}'"
        )
        ttl_s = max(0, (sess.expires_ms - int(time.time() * 1000)) // 1000)
        lines = [
            f"Session : {sess.session_id}",
            f"Phone   : {sess.mobile_display_name!r}  (device id prefix: {(sess.mobile_device_id or '')[:12]}…)",
            f"Code    :  {sess.pairing_code}   (TTL ~{ttl_s // 60}m {ttl_s % 60}s)",
            "",
            "Approve on this PC (or type  a  here in this console):",
            f"  {curl}",
            "",
            "Reject:",
            f'  curl -s -X POST http://127.0.0.1:{self._http_port}/v1/pairing/host/respond '
            f'-H "Content-Type: application/json" '
            f"-d '{{\"pairing_code\":\"{sess.pairing_code}\",\"approve\":false}}'",
            "",
            "QR / deep link (scan from DeckBridge app):",
            f"  {deeplink}",
        ]
        _emit(_box("Pairing — waiting for approval", lines))
        self._write_deeplink_file(deeplink)
        _LOG.info(
            "pairing UX session_created session_id=%s code=%s expires_ms=%s",
            sess.session_id,
            sess.pairing_code,
            sess.expires_ms,
        )

    def on_host_respond_result(self, pm: PairingManager, ok: bool, reason: str, sess: Any) -> None:
        if ok and reason == "consumed":
            pr = pm.paired_record()
            with self._lock:
                self._last_pending_code = None
                self._last_pending_sid = None
                self._last_pending_expires_ms = 0
            lines = [
                f"Session consumed: {getattr(sess, 'session_id', '?')}",
                f"Link saved under: {self._state_dir / 'paired_device.json'}",
            ]
            if pr:
                lines += [
                    f"Paired device: {pr.mobile_display_name!r}",
                    f"  mobile_device_id prefix: {pr.mobile_device_id[:12]}…",
                    f"  pair_token prefix: {pr.pair_token[:18]}…",
                ]
            _emit(_box("Pairing — approved (device linked)", lines))
            _LOG.info("pairing UX consumed session_id=%s", getattr(sess, "session_id", None))
            return
        if ok and reason == "rejected":
            with self._lock:
                self._last_pending_code = None
                self._last_pending_sid = None
            _emit(_box("Pairing — rejected by host", [f"session_id={getattr(sess, 'session_id', '?')}"]))
            _LOG.info("pairing UX rejected session_id=%s", getattr(sess, "session_id", None))
            return
        _emit(_box("Pairing — host respond finished", [f"ok={ok}", f"reason={reason}"]))

    def on_host_respond_failed(self, reason: str) -> None:
        _emit(_box("Pairing — host respond failed", [f"reason={reason}"]))
        _LOG.warning("pairing UX host_respond_failed reason=%s", reason)

    def on_session_cancelled_remote(self, session_id: str) -> None:
        with self._lock:
            if self._last_pending_sid == session_id:
                self._last_pending_code = None
                self._last_pending_sid = None
        _emit(_box("Pairing — cancelled from phone", [f"session_id={session_id}"]))
        _LOG.info("pairing UX cancelled session_id=%s", session_id)

    def on_unpair(self) -> None:
        with self._lock:
            self._last_pending_code = None
            self._last_pending_sid = None
        _emit(_box("Link — forgotten on this PC", ["paired_device.json removed; POST /action no longer requires token."]))
        _LOG.info("pairing UX unpair")

    def print_status(self, pm: PairingManager) -> None:
        with self._lock:
            lan = self._lan_ip
            port = self._http_port
            code = self._last_pending_code
            sid = self._last_pending_sid
            exp = self._last_pending_expires_ms
            name = self._last_pending_name
            last_m = self._last_client_monotonic
        pr = pm.paired_record()
        st = pm.agent_pairing_state()
        label = operational_label(pm, last_m)
        now_ms = int(time.time() * 1000)
        pending_line = "—"
        if code and sid:
            left = max(0, (exp - now_ms) // 1000)
            pending_line = f"code={code} session={sid[:16]}… TTL ~{left // 60}m {left % 60}s  ({name})"
        paired_line = "—"
        if pr:
            paired_line = f"{pr.mobile_display_name!r}  id={pr.mobile_device_id[:16]}…  token={pr.pair_token[:16]}…"
        lines = [
            f"UX state     : {label}",
            f"Agent state  : {st}",
            f"LAN IP (hint): {lan}",
            f"HTTP port    : {port}",
            f"Pending      : {pending_line}",
            f"Paired       : {paired_line}",
            "",
            "Endpoints: GET /health | POST /v1/pairing/… | POST /action",
        ]
        _emit(_box("Status", lines))

    def reprint_pairing_block(self, pm: PairingManager) -> None:
        with self._lock:
            sid = self._last_pending_sid
            code = self._last_pending_code
        if not sid or not code:
            _emit(_box("Pairing — nothing pending", ["No active pairing code in this console session. Start pairing from the phone."]))
            return
        s = pm.get_session(sid)
        if s is None:
            _emit(_box("Pairing — session gone", [f"session_id={sid} (expired, superseded, or purged)."]))
            with self._lock:
                self._last_pending_code = None
                self._last_pending_sid = None
            return
        self.on_pairing_session_created(pm, s)

    def menu_approve(self, pm: PairingManager) -> None:
        with self._lock:
            code = self._last_pending_code
            sid = self._last_pending_sid
        if not code and not sid:
            _emit("(menu) No pending pairing remembered. Use curl from the phone's block, or start pairing from the app.")
            return
        ok, reason, sess = pm.host_respond(approve=True, pairing_code=code, session_id=sid)
        if ok:
            self.on_host_respond_result(pm, ok, reason, sess)
        else:
            _emit(_box("Pairing — approve failed", [f"reason={reason}"]))
            _LOG.warning("menu approve failed: %s", reason)

    def menu_reject(self, pm: PairingManager) -> None:
        with self._lock:
            code = self._last_pending_code
            sid = self._last_pending_sid
        if not code and not sid:
            _emit("(menu) No pending pairing to reject.")
            return
        ok, reason, sess = pm.host_respond(approve=False, pairing_code=code, session_id=sid)
        if ok:
            self.on_host_respond_result(pm, ok, reason, sess)
        else:
            _emit(_box("Pairing — reject failed", [f"reason={reason}"]))
            _LOG.warning("menu reject failed: %s", reason)

    def menu_unpair(self, pm: PairingManager) -> None:
        pm.unpair()
        self.on_unpair()

    def menu_deeplink(self) -> None:
        with self._lock:
            sid = self._last_pending_sid
        uri = build_deeplink(self._lan_ip, self._http_port, sid)
        _emit(_box("QR / deep link", [uri, "", f"Also: {self._state_dir / 'last_pairing_deeplink.txt'}"]))
        self._write_deeplink_file(uri)

    def _write_deeplink_file(self, uri: str) -> None:
        try:
            self._state_dir.mkdir(parents=True, exist_ok=True)
            p = self._state_dir / "last_pairing_deeplink.txt"
            p.write_text(uri + "\n", encoding="utf-8")
        except OSError as e:
            _LOG.warning("could not write deeplink file: %s", e)

    def stdin_loop(self, pm: PairingManager, httpd: Any = None) -> None:
        if os.environ.get("DECKBRIDGE_NO_CONSOLE_MENU", "").strip() == "1":
            _LOG.info("console menu disabled (DECKBRIDGE_NO_CONSOLE_MENU=1)")
            return
        _emit("\n(menu) Ready. Type  h  for help.\n")
        while True:
            try:
                line = sys.stdin.readline()
            except Exception:
                break
            if not line:
                break
            cmd = line.strip().lower()
            if cmd in ("h", "?", "help"):
                _emit(
                    "\n".join(
                        [
                            _rule("·"),
                            "  h  help     |  s  status   |  p  re-print pairing block",
                            "  a  approve   |  r  reject    |  u  unpair (forget link)",
                            "  d  deeplink  |  q  quit agent (HTTP shutdown)",
                            _rule("·"),
                        ]
                    )
                )
            elif cmd in ("s", "status"):
                self.print_status(pm)
            elif cmd == "p":
                self.reprint_pairing_block(pm)
            elif cmd == "a":
                self.menu_approve(pm)
            elif cmd == "r":
                self.menu_reject(pm)
            elif cmd == "u":
                self.menu_unpair(pm)
            elif cmd == "d":
                self.menu_deeplink()
            elif cmd == "q":
                _emit("(menu) Shutting down HTTP server…")
                _LOG.info("operator requested quit from console menu")
                if httpd is not None:
                    httpd.shutdown()
                break
            elif cmd == "":
                continue
            else:
                _emit(f"(menu) Unknown command: {line.strip()!r}  (try  h )")


def _emit(text: str) -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def configure_logging() -> None:
    """Structured logs: less noise than per-request stderr spam.

    Never raises: a bad env or logging edge case must not prevent the HTTP agent from starting.
    """
    fmt = "%(asctime)s | %(levelname)-5s | %(name)s | %(message)s"
    datefmt = "%H:%M:%S"

    def _apply(level: int) -> None:
        logging.basicConfig(
            level=level,
            format=fmt,
            datefmt=datefmt,
            stream=sys.stderr,
            force=True,
        )
        logging.getLogger("urllib3").setLevel(logging.WARNING)

    try:
        debug = os.environ.get("DECKBRIDGE_DEBUG", "")
        level = logging.DEBUG if str(debug).strip() == "1" else logging.INFO
        _apply(level)
    except Exception as e:
        sys.stderr.write(
            f"[deckbridge] configure_logging failed ({e!r}); falling back to INFO on stderr.\n",
        )
        try:
            _apply(logging.INFO)
        except Exception as e2:
            sys.stderr.write(f"[deckbridge] logging fallback also failed ({e2!r}).\n")
