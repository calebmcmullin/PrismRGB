# BY Tech Gaming Keyboard investigation

## Observed hardware

The connected USB keyboard identifies itself as **BY Tech Gaming Keyboard**, VID `258A`, PID `0049`, device revision `1.05`. The owner confirmed the retail model is the **Redragon Trundle K668WBO-RGB**. The USB device descriptor has no serial-number string index. Windows also enumerates `256C:006F` as a Gaomon tablet with a keyboard collection.

Both raw HID report descriptors and the USB device and configuration descriptors are preserved in [hardware-discovery.json](hardware-discovery.json). The keyboard was at port 4 of the `174C:2074` USB hub and had USB bus address 15 during this snapshot. The bus address can change after reconnecting.

| Interface | USB role | Interrupt endpoint | Max endpoint packet | HID report descriptor |
| --- | --- | --- | ---: | ---: |
| 0 | Boot keyboard | `0x81` IN | 8 bytes | 67 bytes |
| 1 | Composite HID | `0x82` IN | 16 bytes | 251 bytes |

Neither interface advertises an interrupt OUT endpoint. Interface 0 exposes the standard keyboard LED output on usage page `0x0008`. Interface 1 exposes the following vendor-defined feature reports on usage page `0xFF00`. HID feature transfers use the default control endpoint `0x00`.

| Windows collection | Feature report ID | Payload bytes | Windows buffer bytes including ID |
| --- | --- | ---: | ---: |
| `MI_01&Col05` | `0x05` | 5 | 6 |
| `MI_01&Col06` | `0x06` | 1031 | 1032 |
| `MI_01&Col08` | `0x08` | 381 | 382 |

The descriptor's report size and count agree with the Windows HID parser. These three reports are candidates for lighting. Operation, payload, and persistence are unknown. Report `0x03` is vendor-defined input only.

## Capture status

- Installed application records, service names, running processes, and likely application directories did not identify a matching keyboard utility. The search leaves portable, renamed, and browser-based utilities possible.
- Windows exposes USB ETW providers with the `FullDataBusTrace` keyword. A session start from the current Windows token returned access denied. The USBPcap service was absent.
- REA verified the local Windows HID API exports `HidD_SetFeature`, `HidD_GetFeature`, and `HidD_SetOutputReport` in Evidence `ev_e2609655003df21e2457a3f2d144f1db306c0bcdc66ebabce2697fe833a1b8af`.
- REA ran [capture_hid.js](capture_hid.js) under Frida against the project's own diagnostic probe. Evidence `ev_2e011d714dc40e0eb6408ae283bd194751d63f10b4f2fe0b50cbbeac4e4bfe06` shows the hook identified a metadata-only open on `MI_01&Col05`. The probe sent no lighting reports.
- The hook records report bytes for matching HID handles opened after it loads. It covers the named HID functions and `WriteFile` in the selected process. If the utility uses separate processes, existing handles, or direct device IOCTL calls, capture coverage needs to be checked against its actual binary and process activity. Its return values describe the application API calls. Bus delivery and visible lighting require separate evidence.

## Controlled comparisons

1. Identify the exact manufacturer utility and inspect its executable and HID imports with REA. Capture the application startup and idle traffic separately from user actions.
2. Look for a live or temporary lighting mode. Verify how the utility distinguishes that mode from onboard saves before replaying anything. Hold mode, brightness, and key selection fixed while changing the entire keyboard to red, green, and blue. Record the action and its time for each sample.
3. Compare reports by collection, ID, length and order. Take repeat samples with the same color to separate changing transport fields from RGB fields. A mixed color can confirm channel order and full byte values. Change brightness at one fixed color, then capture lighting off as its own action.
4. Use one key or zone at a time to investigate addressing if the utility supports it. Look for the initialization sequence and validate any checksum hypothesis against separate captures.
5. Build send operations from the verified temporary-lighting path. Validate visually with the utility closed, starting with red, green, and blue.

The independent RGB milestone was verified on the physical keyboard. With `KeyboardDrv.exe` closed, the owner saw red, green and blue in order during both a direct driver test and a test driven by Prism RGB's existing Apply and color controls.

## K668WBO-RGB vendor analysis

`KeyboardDrv.exe` is a native x86 PE, file version `1.0.6.8`, SHA-256 `2f4ac3a68d42a1cf9bb5d0bf321dadb85cefd5cc0748333255368586efed0888`. The installed copy and supplied copy have the same hash. `InitSetup.dll` is also x86, SHA-256 `72f5cfe575253eaff31e27ce8f70b4caaa079d2c42a4130515eecf7f0967115d`. Both files are unsigned. REA PE import evidence is `ev_f38e0d1dff262e3b7a46a7136618daa32bbc358149b2aaf7473f940e2de28e32` and `ev_c57e42fc0ac2ff39dadfc5accc72994eab763b8e2bf299b259d85a8b5a83024d`. `KeyboardDrv.exe` imports SetupAPI enumeration functions and the Windows HID feature APIs. The DLL's `SetupInit` export handles a supplied AppData path, with a removal helper and accompanying log messages. The observed HID calls originate in `KeyboardDrv.exe`.

[Initial Frida capture](redragon-runtime-evidence.json), parent `ev_d9d7c29e1dbdc10a7d84042f758370bd4ceb3db1e0987a4c719a645b2fa93424`, contains 21 complete successful pairs of `06 08` and `06 03` writes. [Controlled color capture](redragon-controlled-evidence.json), parent `ev_b0132acd21d5c2efc8be81a54dcdbe4beb36d8e6143f86e84ca3d424d9d56bea`, contains additional writes on the same API path. The initial capture stays separate from the controlled capture. Full reports, Windows API buffer lengths, call-site RVAs, timestamps and return values are retained.

The table uses zero-based offsets from the start of the Windows API buffer. Addresses are Ghidra virtual addresses with image base `0x400000`.

| Observed operation | Windows report or buffer | Evidence and current status |
| --- | --- | --- |
| Startup exchange | Col05 SetFeature `05 05 81 00 00 00 00 00 00` (9 bytes), GetFeature response `05 01 02 00 00 00 01 d4` (8 bytes) | REA startup capture. Ghidra helper at `0x445690`. Exact semantic fields remain unverified. |
| Configuration read | Col05 SetFeature `05 83 b6 00 00 00 00` (7 bytes) followed by Col06 GetFeature (1,032 bytes, response starts `06 83 b6`) | The routine at `0x4458c0` sleeps 20 ms after the request, reads the response and copies its configuration data. |
| Color and layout data write | Col06 SetFeature (1,032 bytes), starts `06 08 b8 00 40` | Routine at `0x445ce0` builds a configuration buffer and uses the `0x445460` report-`0x06` transport. Controlled changes vary the three bytes at offsets 29–31. This call is distinct from feature report ID `0x08`. Persistence is unresolved. |
| General configuration write | Col06 SetFeature (1,032 bytes), starts `06 03 b6` | Routine at `0x4457c0` copies a 136-byte configuration structure into a zero-filled buffer. Offsets 21 and 38 changed during the initial experiments. Independent meaning and persistence remain unverified. |
| Music-mode live frame | Col08 SetFeature (382 bytes), header `08 0a 7a 01`, 126 three-byte slots starting at offset 4 | At `0x4455a0`, decompilation and disassembly show four literal header bytes and an unmodified copy of the complete payload. The caller at `0x4474e6` builds three bytes per LED index. There is no checksum field or computation in this sender. The follow-up capture contains 250 successful complete frames with this header, including black and nonzero colors. Red, green and blue were verified visually from Prism RGB in RGB byte order. |

Ghidra output is preserved in [HID routines](redragon-hid-static.txt), [HID callers](redragon-hid-callers.txt), [live-frame construction](redragon-live-static.txt) and [SetupInit](redragon-setup-static.txt). The REA Ghidra bridge was denied when creating its protected target snapshot. Direct Ghidra headless analysis succeeded using the installed 12.2 release and workspace-local settings.

The [Music-mode capture](redragon-followup-evidence.json), parent `ev_7c1c6a38538b17ab2c0061f08d54d985179e47abc980f6d5436d39833740b391`, shows frames about 130 ms apart. The 108 model LED indices come from field 8 of the `[KEY]` entries in the supplied `Cfg.ini`. All nonzero slots in that capture are in this set. The encoder leaves the other 18 slots dark. Example black frame is hex `080a7a01` followed by 378 zero bytes. A complete black frame and a complete multicolor frame are saved as [regression fixtures](tests/fixtures/k668-live-frames.json).

Prism RGB opens Col08 directly and repeats the selected volatile frame at the measured cadence. The independently observed color sequence needed no vendor initialization or configuration report. The transport only accepts the report-`0x08` live frame layout. It closes the handle when the user releases the keyboard or exits. Brightness is host-side channel scaling and off is an all-zero live frame. The primary-color experiment did not separately verify perceived brightness steps, blackout, or the keyboard's resting state after release.

The saved descriptor snapshot remains the fixture for device detection. Lighting effect and speed controls, and per-key selection in Prism RGB, were outside the verified solid-color milestone.

## Diagnostic

Run `python -B keyboard_rgb.py` to list the connected keyboard's Windows HID collections and report capabilities. It opens metadata handles and queries parsed descriptors. The optional `--hub` and `--port` arguments retrieve raw descriptors from the parent's current port after checking the attached device's VID and PID.
