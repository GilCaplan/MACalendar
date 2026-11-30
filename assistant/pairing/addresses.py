"""Where this server can be reached — worked out, never typed.

Read off the machine's own network interfaces (``ifaddr``: no packet is sent,
no lookup is made). Tailscale's addresses sit in 100.64.0.0/10, so they are
told apart from the Wi-Fi ones by address alone, and they come FIRST: a
Tailscale address reaches the Mac from anywhere, a Wi-Fi one only at home.
The ``tailscale`` CLI is a fallback for a setup whose interface is not visible.
"""

from __future__ import annotations

import ipaddress
import subprocess

_TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")

#: Where the `tailscale` CLI lives when PATH does not say. The MACalendar
#: Server app runs through `do shell script`, whose PATH is the bare
#: /usr/bin:/bin:… — so "Tailscale IP not found" was logged from the app while
#: the same Mac, started from Terminal, found it (2026-09-28).
_TAILSCALE_CANDIDATES = ("tailscale", "/opt/homebrew/bin/tailscale",
                         "/usr/local/bin/tailscale",
                         "/Applications/Tailscale.app/Contents/MacOS/Tailscale")


def tailscale_ip() -> str | None:
    """The Tailscale IPv4 address from the CLI, or None if it isn't running."""
    for exe in _TAILSCALE_CANDIDATES:
        try:
            result = subprocess.run([exe, "ip", "-4"],
                                    capture_output=True, text=True, timeout=3)
        except (FileNotFoundError, PermissionError, subprocess.TimeoutExpired):
            continue
        ip = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
        if ip and not result.returncode:
            return ip
    return None


#: Interfaces this computer makes for its own containers and virtual machines
#: (Docker, libvirt, VirtualBox, VMware, LXC, Podman, macOS's Internet
#: Sharing bridge). Their addresses are private, so they used to be offered to
#: the phone — the PC hub's QR and Servers & logs listed 172.17.0.1 and
#: 192.168.122.1, which no other device can ever reach.
_VIRTUAL = ("docker", "br-", "virbr", "veth", "vmnet", "vboxnet", "lxcbr", "lxdbr",
            "podman", "cni", "flannel", "bridge", "vnic")


def is_virtual(name: str) -> bool:
    return str(name or "").lower().startswith(_VIRTUAL)


def interface_ips() -> list[tuple[str, str]]:
    """``(ip, kind)`` for every usable IPv4 address, kind ``tailscale`` or ``lan``.

    Loopback and link-local (169.254, a cable with no DHCP) are left out:
    nothing else can reach them. So are this computer's own virtual networks
    (`is_virtual`), for the same reason.
    """
    try:
        import ifaddr
    except ImportError:                      # the Python-only fallback
        return []
    out: list[tuple[str, str]] = []
    for adapter in ifaddr.get_adapters():
        if is_virtual(getattr(adapter, "name", "")):
            continue
        for ip in adapter.ips:
            if not isinstance(ip.ip, str):   # IPv6 comes as a tuple
                continue
            try:
                a = ipaddress.ip_address(ip.ip)
            except ValueError:
                continue
            if a.is_loopback or a.is_link_local:
                continue
            if a in _TAILSCALE_NET:
                out.append((ip.ip, "tailscale"))
            elif a.is_private:
                out.append((ip.ip, "lan"))
    return out


def candidate_urls(port: int, ips: list[tuple[str, str]] | None = None,
                   ask_cli: bool = True) -> list[str]:
    """Every base URL a device could try, best first: Tailscale, then Wi-Fi."""
    ips = interface_ips() if ips is None else ips
    ts = [ip for ip, kind in ips if kind == "tailscale"]
    if not ts and ask_cli:
        found = tailscale_ip()
        ts = [found] if found else []
    lan = [ip for ip, kind in ips if kind == "lan"]
    out: list[str] = []
    for ip in ts + lan:
        url = f"http://{ip}:{port}"
        if url not in out:
            out.append(url)
    return out


def server_name() -> str:
    """The name a person knows this machine by ("Gil's MacBook Pro").

    The one chosen in the installer or Settings ▸ Server when there is one,
    otherwise the ComputerName on macOS and the host name elsewhere
    (`device_identity`). Never empty — it is what the phone lists and what
    the QR says.
    """
    from assistant import device_identity
    return device_identity.this_device()["name"]
