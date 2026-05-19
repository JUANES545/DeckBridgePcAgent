# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Run commands

```bash
# Dev run (default port 8765)
.venv\Scripts\activate       # Windows
pip install -r requirements.txt
python server.py

# Custom port
python server.py 9000
```

## Build distributable

```bat
build_windows_exe.bat
```

Produces `DeckBridgePcAgent.exe` (single-file PyInstaller bundle). Requires Python 3.12+ on PATH as `py -3.12`. Rebuild after editing `server.py`, `pairing_manager.py`, or `agent_ux.py`.

Skip firewall auto-config during tests: `set DECKBRIDGE_SKIP_FIREWALL=1` before launch.

## Architecture overview

Single-process Python agent. Entry point is `server.py`. No framework — uses `http.server.ThreadingHTTPServer` directly.

### Module layout

| File | Responsibility |
|---|---|
| `server.py` | HTTP server (port 8765), UDP discovery (port 8766), action dispatch (`combo`/`media`/`text`/`key` via pynput), `/health` and pairing HTTP endpoints, Windows firewall auto-config via UAC on first `.exe` run |
| `pairing_manager.py` | Full pairing v1 session lifecycle — create, poll, approve/reject, cancel, unpair. Persists paired device to `~/.deckbridge/paired_device.json` |
| `agent_ux.py` | Windows system-tray icon + stdin console operator menu (h/s/p/a/r/u/d/q commands) |
| `session_file_log.py` | Rotating log files → `~/.deckbridge/logs/` |

### HTTP API

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | Includes `agent_os: windows`, pairing status, LAN discovery counters |
| POST | `/action` | `combo`, `media`, `text`, `key` types. Requires `X-DeckBridge-Pair-Token` when paired |
| POST | `/v1/pairing/sessions` | Phone starts pairing session |
| GET | `/v1/pairing/sessions/{id}` | Phone polls status |
| POST | `/v1/pairing/sessions/{id}/cancel` | Phone cancels |
| POST | `/v1/pairing/host/respond` | Console operator approves/rejects |
| GET | `/v1/pairing/host/status` | Paired device summary |

### POST `/action` contract

| `type` | Fields | Behaviour |
|---|---|---|
| `combo` | `keys: string[]` | Press modifier(s) + key together via pynput, release in reverse order |
| `media` | `action: string` | One consumer media key: `vol_up`, `vol_down`, `mute`, `play_pause`, `next_track`, `prev_track` |
| `text` | `text: string` (max 4000 chars) | Unicode typing via pynput `Controller.type` |
| `key` | `key: string` | Single key press+release (`enter`, `escape`, `tab`, `space`, `backspace`, `delete`) |

### Console operator menu

While `server.py` is running, the terminal accepts single-letter commands (then Enter):

| Key | Action |
|---|---|
| `h` | Help |
| `s` | Status snapshot |
| `p` | Re-print current pairing block |
| `a` | Approve last pending session |
| `r` | Reject last pending session |
| `u` | Unpair |
| `d` | Show QR deep link |
| `q` | Shut down cleanly |

### Windows firewall

On first `.exe` run, the agent requests UAC elevation once to add scoped `netsh` Allow rules (TCP 8765 + UDP 8766) and remove any conflicting Block rules. Per-app Block rules in Windows Defender override port-specific Allow rules — the agent removes them automatically.

### State & persistence

All state files live in `~/.deckbridge/` (override with `DECKBRIDGE_STATE_DIR`):
- `paired_device.json` — paired phone credentials
- `last_pairing_deeplink.txt` — last generated QR deep link
- `logs/deckbridge_pc_session_*.log` — session logs

### Environment variables

| Variable | Effect |
|---|---|
| `DECKBRIDGE_STATE_DIR` | Override state directory |
| `DECKBRIDGE_SKIP_FIREWALL` | Skip UAC firewall setup (testing) |
| `DECKBRIDGE_NO_CONSOLE_MENU` | Disable stdin command loop |
| `DECKBRIDGE_HTTP_TRACE` | Log every HTTP request including `/health` polls |
| `DECKBRIDGE_DEBUG` | Set logging to DEBUG level |

### Versioning

No `__version__` in code. Version tracked via `CHANGELOG.md` and GitHub releases. Bump CHANGELOG, commit, tag `vX.Y.Z`, push tag, create GitHub release.
