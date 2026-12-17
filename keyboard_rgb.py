"""Read-only discovery for the 258A:0049 Gaming Keyboard on Windows."""

import argparse
import ctypes as ct
from ctypes import wintypes as wt
import json
import re
import struct
import subprocess


VID = 0x258A
PID = 0x0049
HID_INTERFACE = "{4d1e55b2-f16f-11cf-88cb-001111000030}"
HIDP_STATUS_SUCCESS = 0x00110000
INVALID_HANDLE = ct.c_void_p(-1).value


class HidCaps(ct.Structure):
    _fields_ = [
        ("usage", wt.USHORT),
        ("usage_page", wt.USHORT),
        ("report_lengths", wt.USHORT * 3),
        ("reserved", wt.USHORT * 17),
        ("link_collection_count", wt.USHORT),
        ("report_counts", (wt.USHORT * 3) * 3),
    ]


class HidAttributes(ct.Structure):
    _fields_ = [
        ("size", wt.ULONG),
        ("vendor_id", wt.USHORT),
        ("product_id", wt.USHORT),
        ("version", wt.USHORT),
    ]


def bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


def pnp_paths(*arguments):
    result = subprocess.run(
        ["pnputil.exe", *arguments], check=True, capture_output=True, text=True,
        errors="replace", timeout=5, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return re.findall(r"\\\\\?\\\S+", result.stdout)


class WindowsDiscovery:
    def __init__(self):
        kernel = ct.WinDLL("kernel32", use_last_error=True)
        hid = ct.WinDLL("hid", use_last_error=True)
        pointer = ct.c_void_p
        boolean = ct.c_ubyte
        self.open = bind(kernel, "CreateFileW", wt.HANDLE, wt.LPCWSTR, wt.DWORD,
                         wt.DWORD, pointer, wt.DWORD, wt.DWORD, wt.HANDLE)
        self.close = bind(kernel, "CloseHandle", wt.BOOL, wt.HANDLE)
        self.ioctl = bind(kernel, "DeviceIoControl", wt.BOOL, wt.HANDLE, wt.DWORD,
                          pointer, wt.DWORD, pointer, wt.DWORD,
                          ct.POINTER(wt.DWORD), pointer)
        self.get_preparsed = bind(hid, "HidD_GetPreparsedData", boolean,
                                  wt.HANDLE, ct.POINTER(pointer))
        self.get_attributes = bind(hid, "HidD_GetAttributes", boolean, wt.HANDLE,
                                   ct.POINTER(HidAttributes))
        self.free_preparsed = bind(hid, "HidD_FreePreparsedData", boolean, pointer)
        self.get_caps = bind(hid, "HidP_GetCaps", wt.LONG, pointer, ct.POINTER(HidCaps))
        self.get_report_caps = [
            bind(hid, name, wt.LONG, ct.c_int, pointer, ct.POINTER(wt.USHORT), pointer)
            for name in ("HidP_GetButtonCaps", "HidP_GetValueCaps")
        ]
        self.get_string = {
            kind: bind(hid, name, boolean, wt.HANDLE, pointer, wt.ULONG)
            for kind, name in (
                ("manufacturer", "HidD_GetManufacturerString"),
                ("product", "HidD_GetProductString"),
            )
        }

    def collections(self):
        marker = f"hid#vid_{VID:04x}&pid_{PID:04x}"
        paths = pnp_paths("/enum-interfaces", "/enabled", "/class", HID_INTERFACE)
        for path in sorted(path for path in paths if marker in path.lower()):
            try:
                yield {"path": path, **self.collection(path)}
            except OSError as error:
                yield {"path": path, "error": str(error)}

    def collection(self, path):
        # Metadata queries use a handle with no read or write access to reports.
        handle = self.open(path, 0, 3, None, 3, 0, None)
        if handle == INVALID_HANDLE:
            raise ct.WinError(ct.get_last_error())
        try:
            attributes = HidAttributes(size=ct.sizeof(HidAttributes))
            if not self.get_attributes(handle, ct.byref(attributes)):
                raise ct.WinError(ct.get_last_error())
            identity = {}
            for kind, get in self.get_string.items():
                buffer = ct.create_unicode_buffer(127)
                identity[kind] = None
                if get(handle, buffer, ct.sizeof(buffer)):
                    identity[kind] = buffer.value
            preparsed = ct.c_void_p()
            if not self.get_preparsed(handle, ct.byref(preparsed)):
                raise ct.WinError(ct.get_last_error())
            try:
                caps = HidCaps()
                self.check_status(self.get_caps(preparsed, ct.byref(caps)))
                reports = {}
                for index, kind in enumerate(("input", "output", "feature")):
                    reports[kind] = {
                        "max_windows_bytes": caps.report_lengths[index],
                        "ids": self.report_ids(index, caps.report_counts[index], preparsed),
                    }
                return {
                    **identity,
                    "vid": f"{attributes.vendor_id:04x}",
                    "pid": f"{attributes.product_id:04x}",
                    "revision": f"{attributes.version:04x}",
                    "usage_page": f"{caps.usage_page:04x}",
                    "usage": f"{caps.usage:04x}",
                    "reports": reports,
                }
            finally:
                self.free_preparsed(preparsed)
        finally:
            self.close(handle)

    @staticmethod
    def check_status(status):
        if status != HIDP_STATUS_SUCCESS:
            raise OSError(f"HID parser status 0x{status & 0xFFFFFFFF:08x}")

    def report_ids(self, report_type, counts, preparsed):
        ids = set()
        for get, count in zip(self.get_report_caps, counts):
            if count:
                # The Windows HIDP_BUTTON_CAPS and HIDP_VALUE_CAPS ABI uses
                # 72-byte records with ReportID at offset 2 in both structs.
                records = (ct.c_ubyte * (72 * count))()
                returned = wt.USHORT(count)
                self.check_status(get(report_type, records, ct.byref(returned), preparsed))
                ids.update(records[72 * index + 2] for index in range(returned.value))
        return sorted(ids)

    def hub_descriptors(self, path, port):
        # The USB hub IOCTLs accept a shared handle opened for user-mode queries.
        handle = self.open(path, 0x40000000, 3, None, 3, 0, None)
        if handle == INVALID_HANDLE:
            raise ct.WinError(ct.get_last_error())
        try:
            response = self.hub_ioctl(handle, 274, struct.pack("<I", port), 512)
            descriptor = response[4:22]
            if len(descriptor) != 18 or struct.unpack_from("<HH", descriptor, 8) != (VID, PID):
                raise OSError("The device on this USB hub port does not match 258A:0049.")
            # The WDK's USB_NODE_CONNECTION_INFORMATION_EX is packed.
            address = struct.unpack_from("<I18sBBBH", response)[-1]
            header = self.get_descriptor(handle, port, 2, 0, 9)
            total_length = struct.unpack_from("<H", header, 2)[0]
            if header[:2] != b"\x09\x02" or total_length < len(header):
                raise OSError("Malformed USB configuration descriptor header.")
            config = self.get_descriptor(handle, port, 2, 0, total_length)
            interfaces = []
            current = None
            offset = 0
            while offset < len(config):
                if len(config) - offset < 2:
                    raise OSError("Truncated USB descriptor header.")
                length, kind = config[offset:offset + 2]
                if length < 2 or offset + length > len(config):
                    raise OSError("Malformed USB configuration descriptor.")
                item = config[offset:offset + length]
                if kind == 4 and length >= 9:
                    current = {"number": item[2], "alternate": item[3],
                               "class": item[5], "subclass": item[6],
                               "protocol": item[7], "endpoints": []}
                    interfaces.append(current)
                elif kind == 5 and length >= 7 and current is not None:
                    current["endpoints"].append({
                        "address": f"0x{item[2]:02x}", "attributes": item[3],
                        "max_packet_bytes": struct.unpack_from("<H", item, 4)[0],
                        "interval": item[6],
                    })
                elif kind == 0x21 and length >= 9 and current is not None:
                    for start in range(6, length - 2, 3):
                        if item[start] == 0x22:
                            current["report_descriptor_bytes"] = struct.unpack_from(
                                "<H", item, start + 1
                            )[0]
                offset += length
            for interface in interfaces:
                size = interface.get("report_descriptor_bytes")
                if size:
                    try:
                        report = self.get_descriptor(handle, port, 0x22,
                                                     interface["number"], size, 0x81)
                        interface["report_descriptor_hex"] = report.hex()
                    except OSError as error:
                        interface["report_descriptor_error"] = str(error)
            return {"device_address": address, "device_descriptor_hex": descriptor.hex(),
                    "configuration_descriptor_hex": config.hex(), "interfaces": interfaces}
        finally:
            self.close(handle)

    def hub_ioctl(self, handle, function, request, size):
        # FILE_DEVICE_USB, METHOD_BUFFERED, FILE_ANY_ACCESS.
        code = (0x22 << 16) | (function << 2)
        buffer = ct.create_string_buffer(request, size)
        returned = wt.DWORD()
        if not self.ioctl(handle, code, buffer, size, buffer, size, ct.byref(returned), None):
            raise ct.WinError(ct.get_last_error())
        return buffer.raw[:returned.value]

    def get_descriptor(self, handle, port, kind, index, length, request_type=0x80):
        request = struct.pack("<IBBHHH", port, request_type, 6, kind << 8, index, length)
        result = self.hub_ioctl(handle, 260, request, len(request) + length)[len(request):]
        if len(result) != length:
            raise OSError(f"USB descriptor 0x{kind:02x} returned {len(result)} of {length} bytes.")
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub", help="Windows device interface path of the parent USB hub")
    parser.add_argument("--port", type=int, help="USB port number on that hub")
    args = parser.parse_args()
    if (args.hub is None) != (args.port is None) or (args.port is not None and args.port < 1):
        parser.error("--hub and a positive --port must be provided together")
    discovery = WindowsDiscovery()
    result = {"vid": f"{VID:04x}", "pid": f"{PID:04x}",
              "collections": list(discovery.collections())}
    if args.hub:
        try:
            result["usb"] = discovery.hub_descriptors(args.hub, args.port)
        except OSError as error:
            result["usb_error"] = str(error)
    print(json.dumps(result, indent=2))
    return 0 if result["collections"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
