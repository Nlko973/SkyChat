import socket
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

import qrcode


def local_ips() -> list[str]:
    addresses: list[str] = []

    def add(address: str) -> None:
        if not address.startswith("127.") and address not in addresses:
            addresses.append(address)

    for destination in (("8.8.8.8", 80), ("192.168.1.1", 9)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(destination)
            address = sock.getsockname()[0]
            if not address.startswith("127."):
                add(address)
        except OSError:
            pass
        finally:
            sock.close()
    try:
        resolved = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        for item in resolved:
            address = item[4][0]
            if not address.startswith("127."):
                add(address)
    except OSError:
        pass
    return sorted(addresses, key=_ip_priority, reverse=True) or ["127.0.0.1"]


def _ip_priority(address: str) -> int:
    parts = [int(part) for part in address.split(".")]
    if parts[:2] == [192, 168]:
        # Common home-router subnets should win over VirtualBox/VMware
        # host-only adapters such as 192.168.56.1.
        return 330 if parts[2] <= 2 else 300
    if parts[0] == 10:
        return 200
    if 16 <= parts[1] <= 31 and parts[0] == 172:
        return 20
    return 100


def local_ip() -> str:
    return local_ips()[0]


def connection_url(port: int, token: str, address: str | None = None) -> str:
    return f"http://{address or local_ip()}:{port}/?token={quote(token, safe='')}"


def write_qr(url: str, destination: Path) -> Path:
    image = qrcode.make(url)
    image.save(destination)
    return destination


def qr_png(url: str) -> bytes:
    image = qrcode.make(url)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
