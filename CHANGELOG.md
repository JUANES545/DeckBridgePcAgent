# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.0.0] - 2026-05-18

### Added

- **HTTP agent server** (`server.py`): HTTP/1.1 server on port 8765 handling `GET /health`, `POST /action`, and pairing v1 endpoints. Protocol-compatible with the DeckBridge Android app and the macOS agent.
- **LAN discovery** (`server.py`): UDP listener on port 8766 replying to `DECKBRIDGE_DISCOVER_v1` broadcasts with agent IP, port, and `agent_os: windows`.
- **Keyboard shortcut injection**: `combo`, `media`, `text`, and `key` action types via **pynput**. Supports modifier aliases (`ctrl`, `shift`, `alt`, `win`/`cmd`) and media keys (`vol_up`, `vol_down`, `mute`, `play_pause`, `next_track`, `prev_track`).
- **Pairing v1** (`pairing_manager.py`): Full session lifecycle — create, poll, approve/reject, cancel, unpair. Sessions expire after 15 minutes; single active pending per device; concurrent sessions superseded on approval. Paired device persisted to `~/.deckbridge/paired_device.json`.
- **Console operator menu**: Single-letter commands (`h`, `s`, `p`, `a`, `r`, `u`, `d`, `q`) for headless operation without a desktop GUI.
- **Agent UX** (`agent_ux.py`): Windows system-tray icon with status and pairing actions (requires a desktop session).
- **Session file logging** (`session_file_log.py`): Rotating log files written to `~/.deckbridge/logs/`.
- **Firewall auto-configuration**: On first run as `.exe`, requests UAC elevation once to add scoped `netsh` Allow rules (TCP 8765 + UDP 8766) and remove any conflicting Block rules for the executable.
- **PyInstaller build** (`build_windows_exe.bat`): Produces a single-file `DeckBridgePcAgent.exe` (Python + pynput bundled). Run `build_windows_exe.bat` from the project folder on Windows.
- **Environment controls**: `DECKBRIDGE_SKIP_FIREWALL`, `DECKBRIDGE_NO_CONSOLE_MENU`, `DECKBRIDGE_HTTP_TRACE`, `DECKBRIDGE_DEBUG`, `DECKBRIDGE_STATE_DIR`.
