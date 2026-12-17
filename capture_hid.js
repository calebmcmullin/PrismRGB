// Load through REA in the confirmed vendor process before it opens the keyboard.
// Capture only outbound reports and feature responses on this keyboard's MI_01.
'use strict';

const keyboardInterface = /^\\\\[?.]\\hid#vid_258a&pid_0049&mi_01(?:&|#)/i;
const handles = new Map();
const invalidHandle = ptr(-1);
const maxReportBytes = 1032;

function reportHex(buffer, length) {
    if (buffer.isNull() || length < 1 || length > maxReportBytes) {
        return null;
    }
    const bytes = new Uint8Array(buffer.readByteArray(length));
    return Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
}

function observeHandles(module) {
    for (const [name, readPath] of [
        ['CreateFileW', pointer => pointer.readUtf16String()],
        ['CreateFileA', pointer => pointer.readAnsiString()],
    ]) {
        Interceptor.attach(module.getExportByName(name), {
            onEnter(args) {
                try {
                    const path = readPath(args[0]);
                    if (path && keyboardInterface.test(path)) {
                        this.path = path;
                    }
                } catch (_) {
                    // Leave unreadable paths outside the capture.
                }
            },
            onLeave(result) {
                if (this.path && !result.equals(invalidHandle)) {
                    handles.set(result.toString(), this.path);
                    send({ event: 'open', path: this.path, utc: new Date().toISOString() });
                }
            },
        });
    }
    Interceptor.attach(module.getExportByName('CloseHandle'), {
        onEnter(args) {
            this.key = args[0].toString();
        },
        onLeave(result) {
            if (!result.isNull()) {
                handles.delete(this.key);
            }
        },
    });
    observeReport(module, 'WriteFile', false);
}

function observeReport(module, name, response) {
    Interceptor.attach(module.getExportByName(name), {
        onEnter(args) {
            this.path = handles.get(args[0].toString());
            if (this.path) {
                const caller = Process.findModuleByAddress(this.returnAddress);
                this.caller = caller ? {
                    module: caller.name,
                    rva: this.returnAddress.sub(caller.base).toString(),
                } : null;
                this.buffer = args[1];
                this.length = args[2].toUInt32();
                this.reportId = null;
                this.hex = null;
                this.utc = new Date().toISOString();
                try {
                    if (response && !this.buffer.isNull() && this.length > 0) {
                        this.reportId = this.buffer.readU8();
                    } else if (!response) {
                        this.hex = reportHex(this.buffer, this.length);
                    }
                } catch (_) {
                    // Preserve call metadata when the buffer cannot be read.
                }
            }
        },
        onLeave(result) {
            if (!this.path) {
                return;
            }
            const succeeded = name === 'WriteFile' ? !result.isNull() : (result.toInt32() & 0xff) !== 0;
            if (response && succeeded) {
                try {
                    this.hex = reportHex(this.buffer, this.length);
                } catch (_) {
                    // Preserve call metadata when the buffer cannot be read.
                }
            }
            send({
                event: name,
                path: this.path,
                utc: this.utc,
                caller: this.caller,
                bufferBytes: this.length,
                requestedReportId: this.reportId,
                success: succeeded,
                hex: this.hex,
            });
        },
    });
}

Process.attachModuleObserver({
    onAdded(module) {
        const name = module.name.toLowerCase();
        if (name === 'kernelbase.dll') {
            observeHandles(module);
        } else if (name === 'hid.dll') {
            observeReport(module, 'HidD_SetFeature', false);
            observeReport(module, 'HidD_GetFeature', true);
            observeReport(module, 'HidD_SetOutputReport', false);
        }
    },
});
send({ event: 'ready', utc: new Date().toISOString() });
