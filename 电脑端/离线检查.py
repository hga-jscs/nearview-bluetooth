"""本进程联网检查。对 Python 套接字限址，原生推理子进程另启离线模式。"""
import ipaddress
import os
import socket
import sys
import json
import threading


class LocalOnly:
    def __init__(self):
        self.blocked = 0
        self.connections = 0

    def __call__(self, event, args):
        if event not in ("socket.connect", "socket.bind", "socket.sendto", "socket.getaddrinfo",
                         "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo"):
            return
        if event in ("socket.connect", "socket.bind", "socket.sendto"):
            if args[0].family == getattr(socket, "AF_BLUETOOTH", -1):
                return
            addr = args[1]
        else:
            addr = args[0]
        host = addr[0] if isinstance(addr, tuple) else addr
        try:
            if ipaddress.ip_address(host).is_loopback:
                if event == "socket.connect":
                    self.connections += 1
                return
        except (ValueError, TypeError):
            pass
        self.blocked += 1
        raise PermissionError("离线验收仅允许本机回环地址和经典蓝牙")

    def start(self):
        os.environ["LLAMA_ARG_OFFLINE"] = "1"
        sys.addaudithook(self)
        return self


class NetworkCheck:
    """仅保存本进程与子进程的连接数量，不保存地址。轮询可能遗漏短连接。"""
    def __init__(self, guard, folder):
        self.guard = guard
        self.target = folder/"网络检查.json"
        self.done = threading.Event()
        self.data = {"采样次数":0, "采样错误":0, "非回环远端连接峰值":0,
                     "可用非回环网卡峰值":0, "范围":"本工作台及子进程的 IP 连接快照。电脑与手机是否断网另行确认。"}

    def sample(self):
        import psutil
        proc = psutil.Process()
        up = psutil.net_if_stats()
        active = sum(1 for name, addresses in psutil.net_if_addrs().items()
                     if name in up and up[name].isup and any(
                         a.family in (socket.AF_INET,socket.AF_INET6)
                         and not ipaddress.ip_address(a.address.split("%")[0]).is_loopback for a in addresses))
        external = 0
        for child in [proc] + proc.children(recursive=True):
            try:
                for conn in child.net_connections(kind="inet"):
                    if conn.raddr and not ipaddress.ip_address(conn.raddr.ip).is_loopback:
                        external += 1
            except psutil.NoSuchProcess:
                continue
        d = self.data
        d["采样次数"] += 1
        d["非回环远端连接峰值"] = max(d["非回环远端连接峰值"], external)
        d["可用非回环网卡峰值"] = max(d["可用非回环网卡峰值"], active)

    def run(self):
        try:
            import psutil
        except ImportError:
            self.data["采样不可用"] = "未安装 psutil，请运行安装开发环境.cmd -Local"
        while not self.done.is_set():
            try:
                if "采样不可用" not in self.data:
                    self.sample()
            except Exception:
                self.data["采样错误"] += 1
            self.data.update({"Python外部拦截":self.guard.blocked, "Python回环连接":self.guard.connections})
            temp = self.target.with_suffix(".tmp")
            try:
                temp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), "utf8")
                temp.replace(self.target)
            except OSError:
                self.data["采样错误"] += 1
            self.done.wait(1)
