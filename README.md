# SkyChat

[Русский README](README.ru.md)

SkyChat is a local Windows companion interface for the chat in **Sky: Children of the Light**. It provides a mobile-friendly web interface that can be opened from an Android phone over the local Wi-Fi network.

SkyChat does not control the character, read process memory, modify game files, send game-network requests, or generate messages. The user writes the message, and the Windows client reproduces normal keyboard input in the Sky window.

## Current status

The live captured chat region is currently the primary way to read the in-game chat. OCR publication is intentionally disabled because its results were not reliable enough.

The web interface provides:

- A live MJPEG preview of the configured chat region.
- A mobile-friendly message composer.
- Real-time WebSocket synchronization for locally sent messages.
- QR-code and LAN-link pairing.
- Window activation and input diagnostics.
- Rotating application logs.

## Requirements

- Windows 11.
- Python 3.11 or newer.
- Sky: Children of the Light for Windows.
- Tesseract OCR is not required for the current live-preview mode, but remains part of the experimental OCR implementation.
- If Sky runs as administrator, SkyChat must run with the same elevation level.

## Quick start

The recommended way to start the application is to double-click [`Start-SkyChat.bat`](./Start-SkyChat.bat).

On the first run, the script:

1. Creates `.venv`.
2. Installs the project dependencies.
3. Creates `.env` from `.env.example` with a generated access token.
4. Starts the FastAPI server.
5. Opens the local web interface.

Keep the `SkyChat server` console window open while using the application.

## Manual setup

From PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Set a long random value for `SKYCHAT_ACCESS_TOKEN` in `.env`, then run:

```powershell
python -m skychat
```

Open the local interface at:

```text
http://127.0.0.1:8765/?token=<your-token>
```

The page displays a QR code and a LAN URL for the phone. The phone and computer must be connected to the same Wi-Fi network.

## Phone connection and VPNs

Windows Firewall must allow inbound TCP connections to the configured port on a Private network.

If the generated URL uses a VPN or virtual-adapter address, set the computer's Wi-Fi IPv4 address explicitly:

```env
SKYCHAT_LAN_IP=192.168.1.25
```

Replace the example with the actual address of the computer. All detected addresses are available from `/api/connections`; the selected address is returned by `/api/connection`.

## Live chat preview

Open **Chat preview** in the web interface. The preview shows the captured region directly and updates as an MJPEG stream. It is the current supported way to view the in-game chat remotely.

The current default capture settings are:

```env
SKYCHAT_OCR_REGION_WIDTH_RATIO=0.35
SKYCHAT_OCR_REGION_TOP_RATIO=0.0
SKYCHAT_OCR_REGION_HEIGHT_RATIO=1.0
```

These settings capture the left part of the Sky client area across its full height. The preview size and capture behavior are intentionally kept stable while the OCR implementation is paused.

## Sending messages

Before sending, SkyChat:

1. Finds the configured Sky window.
2. Brings it to the foreground.
3. Opens the chat with `Enter`.
4. Pastes the user-provided text from the clipboard.
5. Presses `Enter` to send.
6. Presses `C` to close the chat field.

`Escape` is deliberately not pressed because it opens the game menu in the tested setup.

If Sky is running as administrator, start `Start-SkyChat.bat` as administrator as well. If Windows or the game still rejects input, check `logs\skychat.log`.

## Diagnostics

Useful endpoints:

- `/health` — application, OCR-disabled state, window, and connection diagnostics.
- `/api/connection` — selected phone URL.
- `/api/connections` — all detected LAN URLs.
- `/qr.png` — QR code for the selected phone URL.
- `/ocr-preview.mjpg?token=<your-token>` — authenticated live capture stream.

The rotating log is stored at:

```text
logs\skychat.log
```

## Testing

Install the development dependencies and run:

```powershell
pytest
```

The project also supports a syntax-only check:

```powershell
python -m compileall -q skychat
```

## Project layout

- [`skychat/app.py`](./skychat/app.py) — FastAPI routes, WebSocket handling, live preview, and application lifecycle.
- [`skychat/chat.py`](./skychat/chat.py) — message history and WebSocket fan-out.
- [`skychat/input.py`](./skychat/input.py) — Windows window activation and keyboard input.
- [`skychat/ocr.py`](./skychat/ocr.py) — window capture and experimental OCR code; OCR publication is currently disabled.
- [`skychat/qr.py`](./skychat/qr.py) — LAN address selection and QR generation.
- [`skychat/static/`](./skychat/static/) — web interface.
- [`tests/`](./tests/) — backend tests.

## Related project

The Windows input and capture approach was informed by [`Aevella/sky-pc-mcp-companion`](https://github.com/Aevella/sky-pc-mcp-companion).

## Safety and scope

SkyChat is a local chat companion. It does not automate gameplay, move the character, farm resources, inspect memory, alter game files, or send custom game-network traffic. All chat text is entered by the user.
