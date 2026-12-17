# Prism RGB

Prism RGB controls the wired Redragon Trundle K668WBO-RGB on Windows. Solid red, green and blue have been verified on the physical keyboard with the official software closed. The app includes a local preview, brightness and lighting controls, JSON presets, and connection diagnostics.

## Use Prism RGB

From the project directory, launch the app with `.\.venv\Scripts\python.exe -m prism_rgb`. Connect the keyboard by USB and exit the official Redragon app. The device status updates automatically, and **Refresh** rescans on demand. The illustration uses a generic layout.

Enter a six-digit RGB color or click the color swatch, then click **Apply to keyboard**. While live control is active, changes to the color, brightness and lighting toggle are sent to the keyboard. **Release keyboard** stops the live stream. Use **Save preset** and **Load preset** for local JSON files. **Diagnostics** shows detection and lighting events.

## Build from source

Use 64-bit Python 3.11 on x64 Windows. From the project directory in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B -m prism_rgb
.\build.ps1 -SmokeTest
```

The build script runs unit tests, produces the one-file executable at `dist\Prism RGB.exe`, and prints its SHA-256. With `-SmokeTest`, it launches the packaged executable and waits for a JSON result from the live Windows detection and Qt rendering path. The two direct dependencies are version-pinned in `requirements.txt`.

The device identification and preset tests can run without Qt:

```powershell
python -B -m unittest discover -s tests -v
```

See [PROTOCOL.md](PROTOCOL.md) for the evidence ledger and [PROGRESS.md](PROGRESS.md) for hardware and packaging verification status.
