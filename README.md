# DeckBridge PC LAN agent (Windows)

Small **HTTP listener on the Windows PC** that receives JSON from the DeckBridge Android app on the same Wi‑Fi and **injects keyboard shortcuts** with [pynput](https://pypi.org/project/pynput/). This is **not** the Android app; it is a separate process you run on the computer you want to control.

## LAN auto-discovery (UDP)

The agent listens on **UDP port 8766** for a short magic payload from the Android app. It replies with JSON `{"ok":true,"ip":"<this-pc-ipv4>","port":8765}` so the phone does not need a manually typed IP when both are on the same Wi‑Fi.

Allow **inbound UDP 8766** and **TCP 8765** in Windows Firewall (private networks) if discovery or HTTP fails.

When you run the **PyInstaller `.exe`**, on first start it tries to open **UAC** (Administrator) once to add two scoped rules via `netsh` (TCP + UDP for that executable only). You must **accept** the prompt; Windows does not allow adding firewall rules without elevation. Set environment variable `DECKBRIDGE_SKIP_FIREWALL=1` before launch to skip this (e.g. for automated tests).

**Per-app “Block” rules:** Windows may list **Inbound Block** rules named like `deckbridgepcagent.exe` (Public profile). Those **override** port-specific **Allow** rules for the same program — phones then time out on TCP/UDP while other apps (e.g. Sunshine on other ports) still work. The agent now tries to **remove** those Block rules at startup (PowerShell) and the UAC batch removes them before adding Allow rules. If LAN still fails, open *Windows Defender Firewall → Advanced settings → Inbound Rules* and delete any **Block** entry for this `.exe`.

## Security (read this)

- **Before pairing**: anyone on the LAN who can reach `http://<your-pc-ip>:8765` can call `POST /action` (prototype behaviour).
- **After pairing**: the agent persists a **pair token**; `POST /action` requires header `X-DeckBridge-Pair-Token: <token>` (the Android app sends it automatically). `GET /health` does not require the token so the phone can still probe reachability. If the client **does** send `X-DeckBridge-Pair-Token` on `GET /health`, the JSON includes `pairing.pair_token_valid` (`true` / `false`) so the app can detect a reset or mismatch without calling `/action`.
- **Pairing approval** is done from the PC (e.g. `curl` to `/v1/pairing/host/respond` on localhost) so a random device on Wi‑Fi cannot complete pairing without someone at the keyboard.
- Use **only on trusted networks**. Later: TLS, rotating tokens, optional PIN.

## Pairing v1 (Android ↔ PC)

State directory (paired device JSON): **`~/.deckbridge/`** on the PC, or override with env `DECKBRIDGE_STATE_DIR`.

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/v1/pairing/sessions` | Phone starts pairing (`mobile_device_id`, `mobile_display_name`) → returns `session_id`, `pairing_code`, `expires_at_ms` |
| GET | `/v1/pairing/sessions/{session_id}` | Phone polls `status`: `pending_approval` (wait), `consumed` (success; body includes `pair_token`), `rejected`, `expired`, `cancelled`, `superseded` (voided). Legacy agents may still return `pending` / `paired` — treat like `pending_approval` / `consumed`. |
| POST | `/v1/pairing/sessions/{session_id}/cancel` | Phone aborts (`mobile_device_id` must match) |
| POST | `/v1/pairing/host/respond` | PC approves/rejects: `{"pairing_code":"ABC123","approve":true}` or `{"session_id":"ps_…","approve":true}` |
| POST | `/v1/pairing/host/unpair` | Clears paired device (testing / reset) |
| GET | `/v1/pairing/host/status` | JSON summary of paired device (no secrets) |

When a session is created, the agent prints a **boxed** summary on stdout: pairing code, TTL, `curl` lines to approve/reject, and the **`deckbridge://pair?…`** deep link (same format as Android `DeckbridgePairingPayload`). The link is also saved to `last_pairing_deeplink.txt` under `DECKBRIDGE_STATE_DIR` (default `~/.deckbridge/`).

### Console operator (no desktop GUI)

While `python server.py` is running, the same terminal accepts **single-letter commands** (then Enter):

| Key | Action |
|-----|--------|
| `h` | Help |
| `s` | Status snapshot (UX state: idle / waiting_for_pairing / paired / connected, pending code, paired device, ports) |
| `p` | Re-print the current pairing block (refreshes TTL from server) |
| `a` | Approve the last pending session (same as `curl` approve) |
| `r` | Reject the last pending session |
| `u` | Unpair (forget link on this PC) |
| `d` | Show / refresh the QR deep link and deeplink file path |
| `q` | Shut down the HTTP server cleanly |

Environment:

- **`DECKBRIDGE_NO_CONSOLE_MENU=1`** — disable the stdin menu thread (automation / no TTY).
- **`DECKBRIDGE_HTTP_TRACE=1`** — log every HTTP line including noisy `GET /health` polls (default: health checks are **not** logged line-by-line).
- **`DECKBRIDGE_DEBUG=1`** — DEBUG level for `logging` (default: INFO).

Structured logs use the `logging` module on stderr (`deckbridge.pairing`, `deckbridge.agent`, `deckbridge.action`). A future desktop GUI can subscribe to the same events by replacing or wrapping `AgentUx` callbacks.

### End-to-end (manual)

1. Start `python server.py` on the PC.
2. On Android: open **Connect to computer**, pick the PC (or scan QR with host/port).
3. Read the **pairing code** on the phone; on the PC either type **`a`** in the agent console or run the printed `curl … approve:true`.
4. The app polls until status is `consumed` (legacy: `paired`), saves the token, then deck actions use `X-DeckBridge-Pair-Token`.

### Session lifecycle & concurrency (PC)

- **TTL**: New sessions use `pending_approval` and expire after **15 minutes** (`expires_at_ms`). Expired rows are marked and then removed from RAM after a short retention window.
- **Single pending per phone**: If the same `mobile_device_id` starts a new session, older `pending_approval` rows for that device become **`superseded`** so polling the old `session_id` stops cleanly.
- **One winner**: When the host approves a session, every other `pending_approval` session becomes **`superseded`** (competing phones or stray retries).
- **Consumed**: After approval the session is **`consumed`** (temporary row still returns `pair_token` for a while); the durable link is only **`paired_device.json`** on disk.
- **Persistence**: `paired_device.json` is written via a temp file + replace to reduce torn writes on crash. In-memory sessions are lost on agent restart; the paired file survives until `unpair`.

**QR payload** (optional session): `deckbridge://pair?h=192.168.1.10&p=8765&sid=ps_…&v=1` — see Android `DeckbridgePairingPayload` / `DeckbridgePairingPayload.toQrPayload()`.

## Quick start

```bash
cd pc-lan-server
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python server.py
```

On the phone: **Settings → PC over LAN**, choose **LAN / Wi‑Fi**, enter the PC’s **IPv4** (e.g. `192.168.1.42`), port **8765**, tap **Save** then **Test connection**.

Deck actions use a small JSON contract (see **POST `/action`** below): **combo** (chords), **media** (volume, mute, transport), **text** (Unicode typing), **key** (single keys such as Enter).

## Single `.exe` on Windows (PyInstaller)

From this folder on a Windows PC (example layout: `Documents\Andes\DeckBridgePc`):

```bat
build_windows_exe.bat
```

That creates `DeckBridgePcAgent.exe` (one-file bundle including Python + pynput). Run it, allow **Windows Defender Firewall** if prompted, then use the phone on the **same Wi‑Fi** with the PC’s IPv4 address.

Rebuild after editing `server.py` or `pairing_manager.py`: run the same batch again.

### One-shot deploy from your Mac (SSH + rebuild + Desktop shortcut)

1. **SSH sin teclear comandos a mano:** en `~/.ssh/config` define el host (p. ej. `windows-pc`) con usuario, clave o `IdentityFile`, etc.
2. **Opcional — ruta y host en un solo sitio:** copia `pc-lan-server/rebuild-windows-agent.env.example` a `pc-lan-server/rebuild-windows-agent.env` y edita `SSH_HOST` y `REMOTE_DIR` (ese `.env` está en `.gitignore`).
3. **Doble clic en Finder (recomendado en Mac):** abre `pc-lan-server/Rebuild DeckBridge Windows Agent.command` — macOS abre Terminal y ejecuta todo el flujo (SCP → PyInstaller en Windows → acceso directo **DeckBridge PC Agent** en el escritorio).
4. **O desde terminal:** `./pc-lan-server/rebuild-windows-agent.sh` — mismas variables `SSH_HOST` / `REMOTE_DIR` o el archivo `.env`.

El script comprueba primero la conexión SSH (`BatchMode`, sin contraseña interactiva), copia `server.py`, `pairing_manager.py`, `agent_ux.py`, `requirements.txt`, `README.md`, `build_windows_exe.bat`, ejecuta `build_windows_exe.bat` en el PC y refresca el acceso directo. **Úsalo cuando cambien las fuentes del agente Python.** Al terminar, si la ventana es interactiva, pide Enter antes de cerrar para poder leer el log.

## HTTP API

| Method | Path     | Body | Response |
|--------|----------|------|----------|
| GET    | `/health` | — | `{"ok":true,"pairing":{...},"lan_discovery":{...}}` — `lan_discovery` opcional: contadores UDP (útil para depurar si el móvil no ve el PC). |
| POST   | `/action` | JSON body (see contract) | `{"ok":true}` or `{"ok":false,"error":"…"}` (requires `X-DeckBridge-Pair-Token` when agent is paired) |
| … | `/v1/pairing/…` | see table above | JSON |

### POST `/action` contract

All bodies are JSON with a **`type`** field:

| `type` | Fields | Behaviour |
|--------|--------|-----------|
| `combo` | `keys`: string array, e.g. `["ctrl","c"]` | Press modifier(s) + key together (pynput), then release in reverse order. Aliases: `ctrl`, `shift`, `alt`, `win`/`cmd`, `up`, `down`, `left`, `right`, or a single-letter key. |
| `media` | `action`: `vol_up`, `vol_down`, `mute`, `play_pause`, `next_track`, `prev_track` | One consumer media key tap. |
| `text` | `text`: string (max 4000 chars) | Types the string via pynput `Controller.type` (Unicode). |
| `key` | `key`: `enter`, `escape`, `tab`, `space`, `backspace`, `delete`, or other tokens accepted by the combo resolver | Single key press+release. |

Unknown `type` or invalid payload → **400** with `error` message. Execution is logged under logger **`deckbridge.action`**.

Examples:

```bash
curl -s http://127.0.0.1:8765/health
curl -s -X POST http://127.0.0.1:8765/action -H "Content-Type: application/json" -H "X-DeckBridge-Pair-Token: YOUR_TOKEN" -d "{\"type\":\"combo\",\"keys\":[\"ctrl\",\"v\"]}"
curl -s -X POST http://127.0.0.1:8765/action -H "Content-Type: application/json" -H "X-DeckBridge-Pair-Token: YOUR_TOKEN" -d "{\"type\":\"media\",\"action\":\"vol_up\"}"
curl -s -X POST http://127.0.0.1:8765/action -H "Content-Type: application/json" -H "X-DeckBridge-Pair-Token: YOUR_TOKEN" -d "{\"type\":\"text\",\"text\":\"Jamón 123\"}"
curl -s -X POST http://127.0.0.1:8765/action -H "Content-Type: application/json" -H "X-DeckBridge-Pair-Token: YOUR_TOKEN" -d "{\"type\":\"key\",\"key\":\"enter\"}"
```

## Architecture (where this fits)

```mermaid
flowchart LR
  subgraph phone [Android phone]
    A[DeckBridge app]
  end
  subgraph wifi [Same LAN Wi‑Fi]
  end
  subgraph pc [Windows PC]
    S[server.py HTTP :8765]
    K[OS keyboard focus / apps]
    S -->|pynput key injection| K
  end
  A -->|HTTP JSON| wifi
  wifi --> S
```

- **Android**: builds JSON from resolved intents (combo / media / text / key), `POST /action`.
- **PC agent (`server.py`)**: the “PC server” — one Python process listening on TCP; it does **not** live inside the Android APK; it lives in this repo so you version it with DeckBridge.

macOS support can follow the same JSON contract with a separate host binary and `cmd` key aliases (already sent from the app when the deck target is macOS).
