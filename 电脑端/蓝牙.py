"""Windows 经典蓝牙。仅读系统配对清单，连接时由 Winsock 用服务 UUID 解析通道。"""
import ctypes as ct
from ctypes import wintypes as wt
from dataclasses import dataclass
import select
import socket
import uuid

SERVICE = uuid.UUID("a5f16b86-23d2-4a1e-90ba-e1a68374bd26")
DWORD, BOOL, HANDLE = wt.DWORD, wt.BOOL, wt.HANDLE


class Radio(ct.Structure):
    _fields_ = [("size", DWORD), ("address", ct.c_ulonglong), ("name", ct.c_wchar*248),
                ("device_type", DWORD), ("subversion", wt.WORD), ("manufacturer", wt.WORD)]


class Device(ct.Structure):
    _fields_ = [("size", DWORD), ("address", ct.c_ulonglong), ("device_type", DWORD),
                ("connected", BOOL), ("remembered", BOOL), ("authenticated", BOOL),
                ("seen", wt.WORD*8), ("used", wt.WORD*8), ("name", ct.c_wchar*248)]


class Search(ct.Structure):
    _fields_ = [("size", DWORD), ("authenticated", BOOL), ("remembered", BOOL), ("unknown", BOOL),
                ("connected", BOOL), ("inquiry", BOOL), ("timeout", wt.BYTE), ("radio", HANDLE)]


class Address(ct.Structure):
    _pack_ = 1
    _fields_ = [("family", wt.USHORT), ("target", ct.c_ulonglong),
                ("service", ct.c_ubyte*16), ("port", DWORD)]


@dataclass(frozen=True)
class Peer:
    name: str
    address: int
    is_phone: bool

    def label(self):
        return f"{self.name}  ·  {self.address & 65535:04X}"


def api(lib, name, result, *types):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = list(types), result
    return fn


def paired():
    """返回电脑名及已配对的经典蓝牙设备。不发起无线扫描。"""
    lib = ct.WinDLL("bthprops.cpl", use_last_error=True)
    first = api(lib, "BluetoothFindFirstRadio", HANDLE, ct.POINTER(DWORD), ct.POINTER(HANDLE))
    end = api(lib, "BluetoothFindRadioClose", BOOL, HANDLE)
    get = api(lib, "BluetoothGetRadioInfo", DWORD, HANDLE, ct.POINTER(Radio))
    close = api(ct.WinDLL("kernel32", use_last_error=True), "CloseHandle", BOOL, HANDLE)
    radio = HANDLE()
    search = first(ct.byref(DWORD(4)), ct.byref(radio))
    if not search:
        raise OSError("没有可用的经典蓝牙适配器，请在 Windows 设置中开启蓝牙")
    end(search)
    try:
        info = Radio(size=ct.sizeof(Radio))
        error = get(radio, ct.byref(info))
        if error:
            raise ct.WinError(error)
        find = api(lib, "BluetoothFindFirstDevice", HANDLE, ct.POINTER(Search), ct.POINTER(Device))
        step = api(lib, "BluetoothFindNextDevice", BOOL, HANDLE, ct.POINTER(Device))
        finish = api(lib, "BluetoothFindDeviceClose", BOOL, HANDLE)
        params = Search(size=ct.sizeof(Search), authenticated=1, radio=radio)
        row = Device(size=ct.sizeof(Device))
        peers = []
        handle = find(ct.byref(params), ct.byref(row))
        if handle:
            try:
                while True:
                    if row.authenticated:
                        peers.append(Peer(row.name or "蓝牙设备", row.address, ((row.device_type >> 8) & 31) == 2))
                    row.size = ct.sizeof(Device)
                    if not step(handle, ct.byref(row)):
                        break
            finally:
                finish(handle)
        elif ct.get_last_error() not in (0, 259, 1168):
            raise ct.WinError(ct.get_last_error())
        return info.name, sorted(peers, key=lambda p: (not p.is_phone, p.name.lower()))
    finally:
        close(radio)


def endpoint(target):
    if not 0 < target < (1 << 48):
        raise ValueError("无效蓝牙地址")
    return Address(socket.AF_BLUETOOTH, target, (ct.c_ubyte*16).from_buffer_copy(SERVICE.bytes_le), 0)


def connect(peer, timeout=22):
    """通过 Android 发布的服务 ID 连接，避免依赖固定 RFCOMM 信道。"""
    addr = endpoint(peer.address)
    ws = ct.WinDLL("Ws2_32.dll")
    call = api(ws, "connect", ct.c_int, ct.c_size_t, ct.POINTER(Address), ct.c_int)
    last_error = api(ws, "WSAGetLastError", ct.c_int)
    sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
    try:
        sock.setsockopt(3, -2147483647, 1)
        sock.setsockopt(3, 2, 1)
        sock.setblocking(False)
        if call(sock.fileno(), ct.byref(addr), ct.sizeof(addr)):
            code = last_error()
            if code not in (10035, 10036, 10037):
                raise ct.WinError(code)
            _, ready, bad = select.select([], [sock], [sock], timeout)
            if not ready and not bad:
                raise TimeoutError("连接超时，请先在手机上点击“等待电脑连接”")
            error = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            if error or bad:
                raise ct.WinError(error or 10061)
        sock.settimeout(150)
        return sock
    except BaseException:
        sock.close()
        raise


if __name__ == "__main__":
    local, devices = paired()
    print("电脑蓝牙名称", local)
    print("已配对的经典蓝牙设备", [p.name for p in devices])
    print("Winsock 地址结构长度", ct.sizeof(Address))
    with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM) as check:
        check.setsockopt(3, -2147483647, 1)
        check.setsockopt(3, 2, 1)
        print("RFCOMM 套接字可用。")
