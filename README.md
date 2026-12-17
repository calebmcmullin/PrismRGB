# 🌈 Prism RGB (K668WBO-RGB)

My first experiment with AI-assisted reverse engineering.

**Codex + REA + Ghidra**

Prism RGB is a native Windows desktop application built with Python and PySide6, developed entirely through prompting Codex. Using REA for runtime instrumentation and Ghidra for static binary analysis, Codex reverse-engineered the Redragon Trundle K668WBO-RGB's proprietary USB HID lighting protocol and built a standalone RGB controller around it.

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
