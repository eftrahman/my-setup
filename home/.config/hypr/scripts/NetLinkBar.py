#!/usr/bin/env python3
"""Waybar network module that follows the focused window.

Network Center's App Routing runs routed apps inside per-link systemd slices
(netroute-<link>.slice). Waybar's built-in network module only knows the
system's default route, so this module looks at the focused window's process
cgroup instead: a routed app shows its own link (violet, routing icon), and
anything else shows the default link.

Usage (Waybar custom module, return-type json):  NetLinkBar.py watch
"""

import html
import json
import os
import re
import select
import socket
import subprocess
import sys
import time

INTERVAL = 2.0
ROUTES_FILE = os.path.expanduser("~/.config/hypr/netroute/routes.json")
SCOPE_RE = re.compile(r"/netroute\.slice/(netroute-[^/]+\.slice)/netroute-app-([a-z0-9]+)-\d+\.scope")
WIFI_ICONS = ("󰤯", "󰤟", "󰤢", "󰤥", "󰤨")
CLICK_HINT = "Click: Network Center  •  Middle: hotspot  •  Right: nmtui"


def route_slice(iface):
    """Must match NetworkCenter.py / netroute-helper."""
    return "netroute-" + re.sub(r"[^A-Za-z0-9_]", "_", iface) + ".slice"


def read(path, default=""):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return default


def links():
    try:
        return [n for n in os.listdir("/sys/class/net") if n != "lo"]
    except OSError:
        return []


def default_iface():
    """Interface of the lowest-metric IPv4 default route."""
    best = None
    for line in read("/proc/net/route").splitlines()[1:]:
        fields = line.split()
        if len(fields) < 8 or fields[1] != "00000000" or fields[7] != "00000000":
            continue
        if not int(fields[3], 16) & 0x1:  # RTF_UP
            continue
        metric = int(fields[6])
        if best is None or metric < best[1]:
            best = (fields[0], metric)
    return best[0] if best else None


def link_up(iface):
    return read(f"/sys/class/net/{iface}/operstate").strip() in ("up", "unknown")


_IP_CACHE = {}


def ipv4(iface):
    cached = _IP_CACHE.get(iface)
    if cached and time.monotonic() - cached[0] < 30:
        return cached[1]
    address = _ipv4(iface)
    _IP_CACHE[iface] = (time.monotonic(), address)
    return address


def _ipv4(iface):
    try:
        out = subprocess.run(["ip", "-j", "-4", "addr", "show", "dev", iface],
                             capture_output=True, text=True, timeout=3).stdout
        for entry in json.loads(out or "[]"):
            for addr in entry.get("addr_info", []):
                return addr.get("local", "")
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return ""


def wifi_signal(iface):
    for line in read("/proc/net/wireless").splitlines()[2:]:
        name, _, rest = line.partition(":")
        if name.strip() == iface:
            try:
                return max(0, min(100, int(float(rest.split()[1]) * 100 / 70)))
            except (IndexError, ValueError):
                return None
    return None


def is_wifi(iface):
    return os.path.isdir(f"/sys/class/net/{iface}/wireless")


def human(rate):
    for unit in ("B/s", "kB/s", "MB/s", "GB/s"):
        if rate < 1000 or unit == "GB/s":
            return f"{rate:.0f}{unit}" if unit == "B/s" else f"{rate:.1f}{unit}"
        rate /= 1000
    return ""


def routes():
    try:
        with open(ROUTES_FILE, encoding="utf-8") as handle:
            return {r["id"]: r for r in json.load(handle) if isinstance(r, dict) and "id" in r}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def focused_window():
    try:
        out = subprocess.run(["hyprctl", "activewindow", "-j"], capture_output=True, text=True, timeout=3).stdout
        data = json.loads(out or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not isinstance(data, dict) or not data.get("pid"):
        return None
    return data


def routed_link(pid):
    """(iface, route id) when the process runs in a Network Center route."""
    match = SCOPE_RE.search(read(f"/proc/{pid}/cgroup"))
    if not match:
        return None, None
    slice_name, route_id = match.groups()
    iface = next((name for name in links() if route_slice(name) == slice_name), None)
    return iface or slice_name[len("netroute-"):-len(".slice")], route_id


class Meter:
    """Per-link byte rates, sampled every tick."""

    def __init__(self):
        self.samples, self.rates = {}, {}

    def sample(self):
        now = time.monotonic()
        for iface in links():
            try:
                rx = int(read(f"/sys/class/net/{iface}/statistics/rx_bytes", "0"))
                tx = int(read(f"/sys/class/net/{iface}/statistics/tx_bytes", "0"))
            except ValueError:
                continue
            last = self.samples.get(iface)
            self.samples[iface] = (now, rx, tx)
            if last and now > last[0]:
                span = now - last[0]
                self.rates[iface] = (max(0, rx - last[1]) / span, max(0, tx - last[2]) / span)

    def rate(self, iface):
        return self.rates.get(iface, (0.0, 0.0))


def link_icon(iface):
    if iface and is_wifi(iface):
        signal = wifi_signal(iface)
        return WIFI_ICONS[min(4, (signal or 0) // 20)]
    return "󰈀"


def render(meter, window):
    default = default_iface()
    all_routes = routes()
    iface, route_id = routed_link(window["pid"]) if window else (None, None)
    route = all_routes.get(route_id) if route_id else None
    app = (route or {}).get("name") or (window or {}).get("title") or (window or {}).get("class") or "Desktop"

    lines = []
    if iface:
        down, up = meter.rate(iface)
        up_now = link_up(iface)
        text = f"󱂇   {human(down)}" if up_now else "󱂇  LINK DOWN"
        classes = ["routed"] + ([] if up_now else ["down"])
        lines += [
            f"<b>{html.escape(app)}</b>  •  routed",
            f"Link: {iface}  •  {ipv4(iface) or 'no address'}",
            f"Download: {human(down)}\nUpload: {human(up)}" if up_now else "Link is down: this app is offline",
        ]
        if default and default != iface:
            d_down, d_up = meter.rate(default)
            lines += ["", f"Everything else: {default}  ↓ {human(d_down)}  ↑ {human(d_up)}"]
    elif default:
        down, up = meter.rate(default)
        signal = wifi_signal(default) if is_wifi(default) else None
        text = f"{link_icon(default)}   {human(down)}"
        classes = ["wifi" if is_wifi(default) else "ethernet"]
        lines += [
            f"{default}{f'  •  {signal}%' if signal is not None else ''}  •  default link",
            ipv4(default) or "no address",
            f"Download: {human(down)}\nUpload: {human(up)}",
        ]
        by_link = {}
        for r in all_routes.values():
            if r.get("iface") and r["iface"] != default:
                by_link.setdefault(r["iface"], []).append(r.get("name", "?"))
        if by_link:
            lines.append("")
        for link_name, names in sorted(by_link.items()):
            r_down, r_up = meter.rate(link_name)
            lines.append(f"Routed via {link_name}: {html.escape(', '.join(names))}  ↓ {human(r_down)}  ↑ {human(r_up)}")
    else:
        text, classes = "󰤭 OFFLINE", ["disconnected"]
        lines.append("Network disconnected")
    lines += ["", CLICK_HINT]
    return {"text": text, "tooltip": "\n".join(lines), "class": classes, "alt": classes[0]}


def hypr_socket():
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    signature = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
    path = os.path.join(runtime, "hypr", signature, ".socket2.sock")
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.connect(path)
        return sock
    except OSError:
        return None


def watch():
    meter = Meter()
    meter.sample()
    sock = hypr_socket()
    buffer = b""
    window = focused_window()
    last_output, next_tick, next_focus_poll = None, time.monotonic(), time.monotonic() + 10

    while True:
        now = time.monotonic()
        changed = False
        if now >= next_tick:
            meter.sample()
            next_tick = now + INTERVAL
            changed = True
        if now >= next_focus_poll:  # safety net if an event was missed
            window = focused_window()
            next_focus_poll = now + 10

        output = json.dumps(render(meter, window), ensure_ascii=False)
        if changed or output != last_output:
            if output != last_output:
                sys.stdout.write(output + "\n")
                sys.stdout.flush()
                last_output = output

        timeout = max(0.05, next_tick - time.monotonic())
        if sock is None:
            time.sleep(timeout)
            sock = hypr_socket()
            continue
        ready, _, _ = select.select([sock], [], [], timeout)
        if not ready:
            continue
        chunk = sock.recv(65536)
        if not chunk:
            sock = None
            continue
        buffer += chunk
        *events, buffer = buffer.split(b"\n")
        if any(e.startswith((b"activewindowv2>>", b"closewindow>>", b"workspacev2>>")) for e in events):
            window = focused_window()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "once":
        meter = Meter()
        meter.sample()
        time.sleep(1)
        meter.sample()
        print(json.dumps(render(meter, focused_window()), ensure_ascii=False, indent=1))
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "watch":
        try:
            watch()
        except (BrokenPipeError, KeyboardInterrupt):
            pass
        sys.exit(0)
    print(__doc__.strip())
    sys.exit(1)
