# 🌈 Prism RGB

My first reverse engineering project using
### Codex + REA + GhidraCodex + REA + Ghidra**.

Prism RGB is an independent RGB control application for the Redragon Trundle K668WBO-RGB keyboard. The project explores reverse engineering a proprietary USB HID protocol and implementing a functional alternative to the manufacturer's software.

![Prism RGB](assets/images/screenshot.png)

## Demonstration

Real-time hardware RGB control with the official Redragon software completely closed.

![Keyboard RGB Demo](assets/images/keys.gif)

## Features

- Real-time RGB color and brightness control
- Custom lighting presets
- Automatic device detection and diagnostics
- Direct USB HID communication
- No proprietary software required

## Reverse Engineering

This project was an experiment in AI-assisted reverse engineering using:

- **Codex** — protocol implementation and application development.
- **REA** — runtime analysis and instrumentation.
- **Ghidra** — static binary analysis.

The proprietary lighting protocol was successfully reverse-engineered and verified on physical hardware.

See [PROTOCOL.md](PROTOCOL.md) for technical details.

## Running from Source

Requires Windows and Python 3.11.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m prism_rgb
```

## Build

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

The standalone executable is generated at `dist/Prism RGB.exe`.

---

An independent experimental project. Not affiliated with Redragon or BY Tech.
