#!/usr/bin/env python3
"""Network Center: Wi-Fi, saved connections, and hotspot control for Hyprland.

Everything goes through `nmcli`, so the panel works on any NetworkManager
system without extra Python bindings. Machines without a Wi-Fi adapter still
get the overview and saved-connection pages; the Wi-Fi and hotspot pages show
a clear "no adapter" state instead of failing.
"""

import json
import os
import re
import secrets
import shlex
import shutil
import string
import subprocess
import sys
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402


APP_ID = "dev.eftear.hyprland.NetworkCenter"
HOTSPOT_NAME = "Network Center Hotspot"
NMCLI_TIMEOUT = 45

PAGES = (
    ("overview", "Overview", "󰛳"),
    ("wifi", "Wi-Fi", "󰖩"),
    ("saved", "Saved", "󰆓"),
    ("hotspot", "Hotspot", "󰀂"),
    ("routing", "App Routing", "󱂇"),
)

ROUTES_FILE = os.path.expanduser("~/.config/hypr/netroute/routes.json")
ROUTE_BUNDLE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "netroute")
HELPER_PATH = "/usr/local/libexec/netroute-helper"
BROWSER_DATA_ROOT = os.path.expanduser("~/.local/share/netroute/browsers")
LAUNCHER_DIR = os.path.expanduser("~/.local/share/applications")
ROUTABLE_TYPES = ("ethernet", "wifi", "gsm", "bluetooth")
LINK_COLORS = ("cyan", "violet", "green", "amber", "pink")
BROWSERS = (
    ("google-chrome", "Google Chrome", "~/.config/google-chrome"),
    ("google-chrome-stable", "Google Chrome", "~/.config/google-chrome"),
    ("chromium", "Chromium", "~/.config/chromium"),
    ("chromium-browser", "Chromium", "~/.config/chromium"),
    ("brave-browser", "Brave", "~/.config/BraveSoftware/Brave-Browser"),
    ("microsoft-edge", "Microsoft Edge", "~/.config/microsoft-edge"),
)
PROFILE_COPY_SKIP = (
    "Cache", "Code Cache", "GPUCache", "DawnCache", "DawnGraphiteCache", "DawnWebGPUCache",
    "GrShaderCache", "GraphiteDawnCache", "ShaderCache", "CacheStorage", "ScriptCache",
    "Singleton*", "*.tmp",
)
SIGNAL_ICONS = ("󰤯", "󰤟", "󰤢", "󰤥", "󰤨")
TYPE_ICONS = {
    "802-11-wireless": "󰖩",
    "wifi": "󰖩",
    "802-3-ethernet": "󰈀",
    "ethernet": "󰈀",
    "vpn": "󰖂",
    "wireguard": "󰖂",
    "bridge": "󰘘",
    "loopback": "󰑙",
    "gsm": "󰒢",
    "bluetooth": "󰂯",
    "tun": "󰖂",
}
HIDDEN_TYPES = {"loopback"}

CSS = b"""
@define-color bg #080b16;
@define-color panel #0d1220;
@define-color panel2 #111827;
@define-color card #12192a;
@define-color hover #18243a;
@define-color border #26334f;
@define-color text #e5ecff;
@define-color muted #8794b3;
@define-color cyan #5ee7f7;
@define-color violet #b991ff;
@define-color green #78f0c2;
@define-color amber #ffcc66;
@define-color red #ff6b81;
@define-color pink #ff7ad9;

* { font-family: "JetBrainsMono Nerd Font", "Noto Sans"; outline: none; }
window, #root, dialog, dialog box { background: @bg; color: @text; }

headerbar {
  min-height: 58px;
  padding: 6px 12px;
  color: @text;
  background: @panel;
  border: 0;
  border-bottom: 1px solid @border;
  box-shadow: none;
}
headerbar .title { color: @text; font-size: 17px; font-weight: 800; }
headerbar .subtitle { color: @muted; font-size: 11px; }

#sidebar { min-width: 190px; padding: 18px 12px; background: @panel; border-right: 1px solid @border; }
.sidebar-title { margin: 2px 10px 12px; color: @muted; font-size: 10px; font-weight: 800; }
button.nav {
  min-height: 40px; margin: 2px 0; padding: 0 11px;
  color: @muted; background: transparent; border: 0; border-radius: 9px; box-shadow: none;
}
button.nav:hover { color: @text; background: @hover; }
button.nav.active { color: @cyan; background: alpha(@cyan, .11); }
.nav-icon { min-width: 24px; color: @violet; font-size: 15px; }
button.nav.active .nav-icon { color: @cyan; }
.nav-name { font-size: 12px; font-weight: 700; }
.nav-badge { color: @muted; font-size: 10px; }

.page { background: @bg; }
.page-header { min-height: 74px; padding: 0 22px; border-bottom: 1px solid @border; }
.section-title { color: @text; font-size: 15px; font-weight: 800; }
.section-copy { margin-top: 3px; color: @muted; font-size: 10px; }

switch { background: @panel2; border: 1px solid @border; border-radius: 14px; }
switch:checked { background: alpha(@cyan, .55); }
switch slider { background: @text; border-radius: 12px; min-width: 22px; min-height: 22px; }

list { padding: 6px 14px 14px; background: @bg; }
row.net-row {
  margin: 3px 0; padding: 0; color: @text;
  background: @card; border: 1px solid @border; border-radius: 11px;
}
row.net-row:hover { background: @hover; border-color: alpha(@cyan, .35); }
row.net-row:selected { color: @text; background-color: #132a38; background-image: none; border-color: @cyan; }
row.net-row.current { border-color: alpha(@green, .65); }
.row-inner { min-height: 52px; padding: 5px 12px; }
.row-icon {
  min-width: 34px; min-height: 34px; color: @violet; font-size: 16px;
  background: alpha(@violet, .10); border: 1px solid alpha(@violet, .24); border-radius: 9px;
}
.row-icon.strong { color: @green; background: alpha(@green, .10); border-color: alpha(@green, .30); }
.row-icon.weak { color: @amber; background: alpha(@amber, .10); border-color: alpha(@amber, .30); }
.row-title { color: @text; font-size: 12px; font-weight: 700; }
.row-meta { margin-top: 2px; color: @muted; font-size: 9px; }
.pill { padding: 2px 8px; border-radius: 9px; font-size: 9px; font-weight: 800; }
.pill.on { color: @green; background: alpha(@green, .12); }
.pill.off { color: @muted; background: alpha(@muted, .10); }
.pill.warn { color: @amber; background: alpha(@amber, .12); }
.pill.bad { color: @red; background: alpha(@red, .12); }
.lock { color: @muted; font-size: 11px; }

.card {
  margin: 0; padding: 16px 18px;
  background: @card; border: 1px solid @border; border-radius: 12px;
}
.card-title { color: @text; font-size: 13px; font-weight: 800; }
.card-icon { color: @cyan; font-size: 22px; min-width: 34px; }
.kv-key { color: @muted; font-size: 10px; }
.kv-value { color: @text; font-size: 11px; }
.big-state { font-size: 20px; font-weight: 800; }
.state-good { color: @green; }
.state-warn { color: @amber; }
.state-bad { color: @red; }
.state-off { color: @muted; }

entry {
  min-height: 36px; padding: 0 12px; color: @text; caret-color: @cyan;
  background: #151d30; border: 1px solid @border; border-radius: 10px; box-shadow: none;
}
entry:focus { border-color: @cyan; }
combobox button, combobox box {
  min-height: 34px; color: @text; background: #151d30;
  border: 1px solid @border; border-radius: 10px; box-shadow: none;
}
.form-label { color: @muted; font-size: 10px; font-weight: 800; }
.hint { color: @muted; font-size: 10px; }
.warning-box { padding: 10px 14px; color: @amber; background: alpha(@amber, .08); border: 1px solid alpha(@amber, .30); border-radius: 10px; font-size: 10px; }

#empty { margin: 60px 28px; }
.empty-icon { color: @violet; font-size: 46px; }
.empty-title { margin-top: 12px; color: @text; font-size: 15px; font-weight: 800; }
.empty-copy { margin-top: 6px; color: @muted; font-size: 10px; }

.actions { min-height: 64px; padding: 0 18px; border-top: 1px solid @border; background: @panel; }
button.action {
  min-height: 35px; padding: 0 14px; color: @text;
  background: @panel2; border: 1px solid @border; border-radius: 9px; box-shadow: none;
  font-size: 10px; font-weight: 800;
}
button.action:hover { background: @hover; border-color: alpha(@cyan, .45); }
button.action.primary { color: #061014; background: @cyan; border-color: @cyan; }
button.action.primary:hover { background: #93f2fb; }
button.action.danger { color: @red; }
button.action.danger:hover { background: alpha(@red, .10); border-color: alpha(@red, .55); }
button:disabled { opacity: .38; }

#statusbar { min-height: 34px; padding: 0 18px; color: @muted; background: @panel; border-top: 1px solid @border; font-size: 9px; }
spinner { color: @cyan; }
scrollbar slider { min-width: 6px; min-height: 32px; background: #34415d; border-radius: 9px; }
scrollbar trough { background: transparent; }

/* ---- App Routing ---- */
.group-title { margin: 6px 2px 0; color: @muted; font-size: 10px; font-weight: 800; }
.group-copy { margin: 0 2px; color: @muted; font-size: 10px; }
.setup-card { padding: 18px 20px; background: alpha(@cyan, .06); border: 1px solid alpha(@cyan, .35); border-radius: 14px; }
.setup-card.update { background: alpha(@amber, .06); border-color: alpha(@amber, .35); }
.setup-icon { color: @cyan; font-size: 30px; min-width: 44px; }
.setup-card.update .setup-icon { color: @amber; }
.step { color: @muted; font-size: 10px; }
.step-num { min-width: 18px; min-height: 18px; color: @bg; background: @cyan; border-radius: 9px; font-size: 9px; font-weight: 800; }

.link-tile { padding: 14px 16px; background: @card; border: 1px solid @border; border-radius: 12px; border-left-width: 4px; }
.link-tile.down { opacity: .55; }
.link-icon { font-size: 20px; min-width: 30px; }
.link-rate { color: @text; font-size: 11px; font-weight: 700; }
.link-foot { color: @muted; font-size: 9px; }
.link-cyan   { border-left-color: @cyan; }   .link-cyan .link-icon   { color: @cyan; }
.link-violet { border-left-color: @violet; } .link-violet .link-icon { color: @violet; }
.link-green  { border-left-color: @green; }  .link-green .link-icon  { color: @green; }
.link-amber  { border-left-color: @amber; }  .link-amber .link-icon  { color: @amber; }
.link-pink   { border-left-color: @pink; }   .link-pink .link-icon   { color: @pink; }

.chip { padding: 3px 10px; border-radius: 10px; font-size: 10px; font-weight: 800; }
.chip.link-cyan   { color: @cyan;   background: alpha(@cyan, .12); }
.chip.link-violet { color: @violet; background: alpha(@violet, .12); }
.chip.link-green  { color: @green;  background: alpha(@green, .12); }
.chip.link-amber  { color: @amber;  background: alpha(@amber, .12); }
.chip.link-pink   { color: @pink;   background: alpha(@pink, .12); }
.chip.link-none   { color: @red;    background: alpha(@red, .12); }

.route-card { padding: 10px 12px 10px 14px; background: @card; border: 1px solid @border; border-radius: 12px; }
.route-card:hover { background: @hover; }
.route-card.running { border-color: alpha(@green, .55); }
.route-card.stale { border-color: alpha(@amber, .55); }
.route-name { color: @text; font-size: 13px; font-weight: 800; }
.route-meta { margin-top: 2px; color: @muted; font-size: 9px; }
.app-glyph { min-width: 36px; min-height: 36px; color: @violet; font-size: 18px; background: alpha(@violet, .10); border-radius: 10px; }
button.icon-only { min-width: 34px; padding: 0; }

popover, popover.background { background: @panel; border: 1px solid @border; border-radius: 10px; }
popover button.menu-item { min-height: 32px; padding: 0 12px; color: @text; background: transparent; border: 0; border-radius: 7px; box-shadow: none; font-size: 11px; }
popover button.menu-item:hover { background: @hover; }
popover button.menu-item.danger { color: @red; }

button.choice { padding: 12px 14px; color: @text; background: @card; border: 1px solid @border; border-radius: 12px; box-shadow: none; }
button.choice:hover { background: @hover; }
button.choice:checked { background: alpha(@cyan, .10); border-color: @cyan; }
.choice-icon { color: @violet; font-size: 20px; min-width: 30px; }
button.choice:checked .choice-icon { color: @cyan; }
.choice-title { color: @text; font-size: 12px; font-weight: 800; }
.choice-copy { color: @muted; font-size: 9px; }
list.picker { padding: 4px; background: @panel2; border: 1px solid @border; border-radius: 10px; }
list.picker row { padding: 6px 8px; border-radius: 8px; color: @text; }
list.picker row:selected { background: alpha(@cyan, .16); color: @text; }
checkbutton { color: @text; font-size: 11px; }
"""


# --------------------------------------------------------------------------- #
# nmcli helpers
# --------------------------------------------------------------------------- #


class NmcliError(RuntimeError):
    pass


def nmcli(*args, timeout=NMCLI_TIMEOUT):
    env = dict(os.environ, LC_ALL="C")
    try:
        result = subprocess.run(
            ["nmcli", *args], capture_output=True, text=True, timeout=timeout, env=env
        )
    except FileNotFoundError as error:
        raise NmcliError("nmcli is not installed (install network-manager)") from error
    except subprocess.TimeoutExpired as error:
        raise NmcliError("NetworkManager did not answer in time") from error
    if result.returncode != 0:
        message = (result.stderr or result.stdout).strip()
        message = re.sub(r"^Error:\s*", "", message)
        raise NmcliError(message or f"nmcli exited with status {result.returncode}")
    return result.stdout


def split_terse(line):
    """Split one line of `nmcli -t` output, honouring `\\:` and `\\\\` escapes."""
    fields, current, escaped = [], [], False
    for char in line:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            fields.append("".join(current))
            current = []
        else:
            current.append(char)
    fields.append("".join(current))
    return fields


def terse_rows(output, width):
    rows = []
    for line in output.splitlines():
        if not line.strip():
            continue
        fields = split_terse(line)
        if len(fields) < width:
            fields += [""] * (width - len(fields))
        rows.append(fields[:width])
    return rows


def read_devices():
    rows = terse_rows(nmcli("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"), 4)
    return [
        {"device": d, "type": t, "state": s, "connection": c}
        for d, t, s, c in rows
        if t not in HIDDEN_TYPES
    ]


def read_device_details():
    """Return IP details for every device keyed by interface name."""
    details, current = {}, None
    output = nmcli(
        "-t",
        "-f",
        "GENERAL.DEVICE,GENERAL.TYPE,GENERAL.HWADDR,GENERAL.STATE,GENERAL.CONNECTION,"
        "IP4.ADDRESS,IP4.GATEWAY,IP4.DNS,IP6.ADDRESS",
        "device",
        "show",
    )
    for line in output.splitlines():
        key, _, value = line.partition(":")
        value = value.replace("\\:", ":")
        base = key.split("[", 1)[0]
        if base == "GENERAL.DEVICE":
            current = details.setdefault(value, {"ip4": [], "dns": [], "ip6": []})
            continue
        if current is None or not value:
            continue
        if base == "IP4.ADDRESS":
            current["ip4"].append(value)
        elif base == "IP6.ADDRESS":
            current["ip6"].append(value)
        elif base == "IP4.DNS":
            current["dns"].append(value)
        elif base == "IP4.GATEWAY":
            current["gateway"] = value
        elif base == "GENERAL.HWADDR":
            current["mac"] = value
        elif base == "GENERAL.STATE":
            current["state"] = re.sub(r"^\d+\s*", "", value).strip("() ")
        elif base == "GENERAL.CONNECTION":
            current["connection"] = value
        elif base == "GENERAL.TYPE":
            current["type"] = value
    return details


def read_general():
    state, connectivity = (terse_rows(nmcli("-t", "-f", "STATE,CONNECTIVITY", "general"), 2) or [["", ""]])[0]
    radio = nmcli("-t", "-f", "WIFI", "radio").strip()
    return {"state": state, "connectivity": connectivity, "wifi_radio": radio == "enabled"}


def wifi_supports_ap(iface):
    try:
        output = nmcli("-t", "-f", "WIFI-PROPERTIES.AP", "device", "show", iface)
    except NmcliError:
        return None
    return output.strip().endswith(":yes")


def read_connections():
    rows = terse_rows(
        nmcli("-t", "-f", "NAME,UUID,TYPE,DEVICE,AUTOCONNECT,ACTIVE", "connection", "show"), 6
    )
    connections = []
    for name, uuid, kind, device, autoconnect, active in rows:
        if kind in HIDDEN_TYPES:
            continue
        connections.append(
            {
                "name": name,
                "uuid": uuid,
                "type": kind,
                "device": device if device != "--" else "",
                "autoconnect": autoconnect == "yes",
                "active": active == "yes",
            }
        )
    return connections


def connection_fields(ident, fields, secrets=False, by="uuid"):
    """Read profile properties as a dict (`connection show` prints one key:value per line)."""
    args = ["-s"] if secrets else []
    output = nmcli(*args, "-t", "-f", ",".join(fields), "connection", "show", by, ident)
    values = {}
    for line in output.splitlines():
        key, _, value = line.partition(":")
        values[key] = value
    return values


def wifi_profile_ssids(connections):
    """Map SSID -> saved profile for client-mode Wi-Fi connections."""
    mapping = {}
    for conn in connections:
        if conn["type"] != "802-11-wireless" or conn["name"] == HOTSPOT_NAME:
            continue
        try:
            values = connection_fields(conn["uuid"], ("802-11-wireless.ssid", "802-11-wireless.mode"))
        except NmcliError:
            continue
        ssid, mode = values.get("802-11-wireless.ssid", ""), values.get("802-11-wireless.mode", "")
        if mode == "ap":
            continue
        mapping.setdefault(ssid or conn["name"], conn)
    return mapping


def scan_wifi(iface, rescan):
    output = nmcli(
        "-t",
        "-f",
        "IN-USE,SSID,BSSID,SIGNAL,SECURITY,CHAN,FREQ,RATE",
        "device",
        "wifi",
        "list",
        "ifname",
        iface,
        "--rescan",
        "yes" if rescan else "no",
        timeout=30,
    )
    best = {}
    for in_use, ssid, bssid, signal, security, chan, freq, rate in terse_rows(output, 8):
        if not ssid:
            continue
        try:
            strength = int(signal)
        except ValueError:
            strength = 0
        entry = {
            "ssid": ssid,
            "bssid": bssid,
            "signal": strength,
            "security": "" if security in ("", "--") else security,
            "channel": chan,
            "freq": freq,
            "rate": rate,
            "in_use": in_use.strip() == "*",
        }
        previous = best.get(ssid)
        if previous is None or entry["in_use"] or (not previous["in_use"] and strength > previous["signal"]):
            best[ssid] = entry
    return sorted(best.values(), key=lambda n: (not n["in_use"], -n["signal"], n["ssid"].lower()))


def read_hotspot_settings():
    try:
        values = connection_fields(
            HOTSPOT_NAME,
            ("802-11-wireless.ssid", "802-11-wireless-security.psk", "802-11-wireless.band"),
            secrets=True,
            by="id",
        )
    except NmcliError:
        return None
    return {
        "ssid": values.get("802-11-wireless.ssid", ""),
        "password": values.get("802-11-wireless-security.psk", ""),
        "band": values.get("802-11-wireless.band", ""),
    }


def hotspot_clients(iface):
    try:
        output = subprocess.run(
            ["ip", "-4", "neigh", "show", "dev", iface], capture_output=True, text=True, timeout=5
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    clients = []
    for line in output.splitlines():
        parts = line.split()
        if not parts or "FAILED" in parts or "INCOMPLETE" in parts:
            continue
        mac = parts[parts.index("lladdr") + 1] if "lladdr" in parts else "?"
        clients.append((parts[0], mac))
    return clients


def signal_icon(strength):
    return SIGNAL_ICONS[min(4, max(0, strength // 20))]


def band_label(freq):
    digits = re.sub(r"\D", "", freq or "")
    if not digits:
        return ""
    mhz = int(digits)
    if mhz >= 5925:
        return "6 GHz"
    if mhz >= 4900:
        return "5 GHz"
    return "2.4 GHz"


def generate_password(length=12):
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def is_auth_failure(message):
    lowered = message.lower()
    return any(
        token in lowered
        for token in ("secrets were required", "802-1x supplicant", "no secrets", "password", "psk")
    )


# --------------------------------------------------------------------------- #
# Per-app routing
#
# Each routed app runs in a systemd user scope inside a per-link slice
# (netroute-<link>.slice). The root helper (netroute/netroute-helper, installed
# once to /usr/local/libexec) marks packets from that slice with nftables and
# sends them to a routing table that only knows that link. See the helper's
# docstring for the full picture.
# --------------------------------------------------------------------------- #


class RouteError(RuntimeError):
    pass


def route_slice(iface):
    """Must stay identical to netroute-helper's slice_name()."""
    return "netroute-" + re.sub(r"[^A-Za-z0-9_]", "_", iface) + ".slice"


def netroute_cgroup():
    uid = os.getuid()
    return f"/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service/netroute.slice"


def load_routes():
    try:
        with open(ROUTES_FILE, encoding="utf-8") as handle:
            routes = json.load(handle)
    except (OSError, ValueError):
        return []
    return [r for r in routes if isinstance(r, dict) and r.get("id") and r.get("iface")]


def save_routes(routes):
    os.makedirs(os.path.dirname(ROUTES_FILE), exist_ok=True)
    tmp = ROUTES_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(routes, handle, indent=2)
    os.replace(tmp, ROUTES_FILE)


def helper_state():
    """'missing', 'outdated' (bundled copy differs from the installed one) or 'ok'."""
    if not os.path.exists(HELPER_PATH):
        return "missing"
    try:
        with open(HELPER_PATH, "rb") as installed, open(os.path.join(ROUTE_BUNDLE, "netroute-helper"), "rb") as bundled:
            return "ok" if installed.read() == bundled.read() else "outdated"
    except OSError:
        return "ok"


def helper_call(*args, timeout=60):
    try:
        result = subprocess.run(["pkexec", HELPER_PATH, *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise RouteError("The routing helper did not answer in time") from error
    if result.returncode in (126, 127) and not result.stdout:
        raise RouteError("Permission to change routing was not granted")
    if result.returncode != 0:
        message = (result.stderr or result.stdout).strip().replace("netroute-helper: ", "")
        raise RouteError(message or f"routing helper failed ({result.returncode})")
    try:
        return json.loads(result.stdout or "{}")
    except ValueError:
        return {}


def running_scopes():
    """Map route id -> set of link slices its live processes run in."""
    root, found = netroute_cgroup(), {}
    try:
        slices = os.listdir(root)
    except OSError:
        return found
    for slice_dir in slices:
        if not slice_dir.endswith(".slice"):
            continue
        try:
            entries = os.listdir(os.path.join(root, slice_dir))
        except OSError:
            continue
        for entry in entries:
            match = re.match(r"^netroute-app-([a-z0-9]+)-\d+\.scope$", entry)
            if not match:
                continue
            try:
                with open(os.path.join(root, slice_dir, entry, "cgroup.procs"), encoding="ascii") as handle:
                    alive = bool(handle.read().strip())
            except OSError:
                alive = False
            if alive:
                found.setdefault(match.group(1), set()).add(slice_dir)
    return found


def link_names():
    try:
        return sorted(os.listdir("/sys/class/net"))
    except OSError:
        return []


def link_is_up(iface):
    try:
        with open(f"/sys/class/net/{iface}/operstate", encoding="ascii") as handle:
            return handle.read().strip() in ("up", "unknown")
    except OSError:
        return False


def link_counters(iface):
    values = []
    for name in ("rx_bytes", "tx_bytes"):
        try:
            with open(f"/sys/class/net/{iface}/statistics/{name}", encoding="ascii") as handle:
                values.append(int(handle.read().strip()))
        except (OSError, ValueError):
            values.append(0)
    return values


def read_reserved(connections):
    """Map device -> True when its active profile never takes the default route."""
    reserved = {}
    for conn in connections:
        if not conn["active"] or not conn["device"] or conn["type"] not in ("802-3-ethernet", "802-11-wireless", "gsm", "bluetooth"):
            continue
        try:
            value = nmcli("-g", "ipv4.never-default", "connection", "show", "uuid", conn["uuid"]).strip()
        except NmcliError:
            continue
        reserved[conn["device"]] = value == "yes"
    return reserved


def default_link():
    """Interface the system sends ordinary traffic through (lowest-metric default)."""
    try:
        output = subprocess.run(["ip", "-j", "-4", "route", "show", "default"], capture_output=True, text=True, timeout=5).stdout
        routes = json.loads(output or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    routes = [r for r in routes if r.get("dev")]
    routes.sort(key=lambda r: r.get("metric", 0))
    return routes[0]["dev"] if routes else None


def sync_routes(routes):
    """Tell the helper which links need rules: every route's link plus links still in use."""
    links = {r["iface"] for r in routes}
    busy = set().union(*running_scopes().values())
    links |= {name for name in link_names() if route_slice(name) in busy}
    return helper_call("sync", *sorted(links))


def start_slice(iface):
    result = subprocess.run(
        ["systemctl", "--user", "start", route_slice(iface)], capture_output=True, text=True, timeout=20
    )
    if result.returncode != 0:
        raise RouteError(f"Could not create the {iface} slice: {result.stderr.strip()}")


def detect_browsers():
    found = []
    for binary, title, config in BROWSERS:
        path = shutil.which(binary)
        if path and not any(b["title"] == title for b in found):
            found.append({"binary": binary, "title": title, "config": os.path.expanduser(config)})
    return found


def browser_profiles(config_dir):
    try:
        with open(os.path.join(config_dir, "Local State"), encoding="utf-8") as handle:
            cache = json.load(handle).get("profile", {}).get("info_cache", {})
    except (OSError, ValueError):
        return []
    profiles = []
    for directory, info in cache.items():
        if os.path.isdir(os.path.join(config_dir, directory)):
            profiles.append({
                "dir": directory,
                "name": info.get("name") or directory,
                "email": info.get("user_name") or "",
            })
    return sorted(profiles, key=lambda p: p["name"].lower())


def copy_browser_profile(config_dir, directory, data_dir):
    target = os.path.join(data_dir, "Default")
    if os.path.exists(target):
        raise RouteError(f"{target} already exists")
    os.makedirs(data_dir, exist_ok=True)
    shutil.copytree(
        os.path.join(config_dir, directory),
        target,
        symlinks=True,
        ignore=shutil.ignore_patterns(*PROFILE_COPY_SKIP),
        ignore_dangling_symlinks=True,
    )


def route_command(route):
    if route.get("kind") == "browser":
        binary = shutil.which(route.get("binary", "")) or route.get("binary", "google-chrome")
        return [binary, f"--user-data-dir={route['data_dir']}", "--no-first-run", "--no-default-browser-check"]
    return list(route.get("command") or [])


def launch_route(route, routes):
    iface = route["iface"]
    if helper_state() == "missing":
        raise RouteError("App routing is not set up yet: open Network Center › App Routing")
    if not link_is_up(iface):
        raise RouteError(f"{iface} is not connected, so {route['name']} would have no internet")
    command = route_command(route)
    if not command or not shutil.which(command[0]):
        raise RouteError(f"Cannot find the program for {route['name']}")
    start_slice(iface)
    sync_routes(routes)
    unit = f"netroute-app-{route['id']}-{int(time.time() * 1000)}"
    process = subprocess.Popen(
        ["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit={unit}",
         f"--slice={route_slice(iface)}", f"--description={route['name']} via {iface}", "--", *command],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    # systemd-run --scope execs the app, so process.pid is the app itself.
    subprocess.Popen(
        [sys.executable, os.path.realpath(__file__), "--adopt",
         os.path.join(netroute_cgroup(), route_slice(iface), unit + ".scope"), str(process.pid)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def read_pids(path):
    try:
        with open(path, encoding="ascii") as handle:
            return {int(p) for p in handle.read().split()}
    except (OSError, ValueError):
        return set()


def parent_pid(pid):
    try:
        with open(f"/proc/{pid}/stat", encoding="ascii", errors="replace") as handle:
            return int(handle.read().rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return None


def adopt_processes(scope_dir, root_pid, seconds=90):
    """Keep a routed app's process tree inside its route scope.

    Chromium and Electron apps move their main process into a systemd scope of
    their own (app-<id>-<pid>.scope) a moment after starting. Helpers spawned
    after that (a restarted network service, for example) would then bypass
    the route, so move the tree back; children inherit the scope from then on.
    """
    procs = os.path.join(scope_dir, "cgroup.procs")
    give_up = time.monotonic() + 10
    while not os.path.exists(procs):  # systemd-run registers the scope a moment after start
        if time.monotonic() > give_up:
            return 1
        time.sleep(0.1)
    deadline = time.monotonic() + seconds
    known, uid = {root_pid}, os.getuid()
    started = time.monotonic()
    while time.monotonic() < deadline and os.path.exists(procs):
        members = read_pids(procs)
        known = {p for p in known | members if os.path.exists(f"/proc/{p}")}
        for entry in os.listdir("/proc"):
            if entry.isdigit() and int(entry) not in known and parent_pid(int(entry)) in known:
                known.add(int(entry))
        for pid in known - members:
            try:
                if os.stat(f"/proc/{pid}").st_uid != uid:
                    continue
                with open(procs, "w", encoding="ascii") as handle:
                    handle.write(str(pid))
            except OSError:
                pass
        time.sleep(0.25 if time.monotonic() - started < 10 else 1.0)
    return 0


def stop_route(route):
    subprocess.run(
        ["systemctl", "--user", "stop", f"netroute-app-{route['id']}-*.scope"],
        capture_output=True, text=True, timeout=30,
    )


def exit_ip(iface=None):
    """Public IPv4 address seen by the internet, optionally through a routed link."""
    command = ["curl", "-s", "-4", "--max-time", "8", "https://api.ipify.org"]
    if iface:
        command = ["systemd-run", "--user", "--scope", "--quiet", "--collect",
                   f"--slice={route_slice(iface)}", "--", *command]
    result = subprocess.run(command, capture_output=True, text=True, timeout=20)
    address = result.stdout.strip()
    if result.returncode != 0 or not re.match(r"^[0-9.]{7,15}$", address):
        return None
    return address


def launcher_path(route_id):
    return os.path.join(LAUNCHER_DIR, f"netroute-{route_id}.desktop")


def write_launcher(route):
    os.makedirs(LAUNCHER_DIR, exist_ok=True)
    script = os.path.realpath(__file__)
    name = route["name"].replace("\n", " ")
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        f"Name={name} ({route['iface']})",
        f"GenericName=Routed through {route['iface']}",
        f"Comment=Opens {name} with its traffic sent through {route['iface']} (Network Center)",
        f"Exec={script} --launch {route['id']}",
        f"Icon={route.get('icon') or 'network-wired'}",
        "Terminal=false",
        "Categories=Network;",
        "Keywords=route;network;ethernet;",
        "StartupNotify=true",
    ]
    with open(launcher_path(route["id"]), "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def remove_launcher(route_id):
    try:
        os.remove(launcher_path(route_id))
    except OSError:
        pass


def desktop_command(app):
    """Command list from a .desktop entry, without %u/%F field codes."""
    try:
        parts = shlex.split(app.get_commandline() or "")
    except ValueError:
        return []
    return [p for p in parts if not re.fullmatch(r"%[a-zA-Z]", p)]


def human_rate(value):
    for unit in ("B/s", "KB/s", "MB/s", "GB/s"):
        if value < 1024 or unit == "GB/s":
            return f"{value:.0f} {unit}" if unit == "B/s" else f"{value:.1f} {unit}"
        value /= 1024
    return ""


def cli_launch(route_id):
    """`NetworkCenter.py --launch ID`: used by the app-launcher entries."""
    routes = load_routes()
    route = next((r for r in routes if r["id"] == route_id), None)
    try:
        if route is None:
            raise RouteError(f"No routed app with id {route_id}; it may have been removed")
        launch_route(route, routes)
    except (RouteError, OSError, subprocess.SubprocessError) as error:
        subprocess.run(["notify-send", "-a", "Network Center", "-i", "network-error",
                        "Could not launch routed app", str(error)], check=False)
        return 1
    return 0


# --------------------------------------------------------------------------- #
# UI helpers
# --------------------------------------------------------------------------- #


def label(text="", css=None, xalign=0.0, ellipsize=True, wrap=False, markup=False):
    widget = Gtk.Label()
    if markup:
        widget.set_markup(text)
    else:
        widget.set_text(text)
    widget.set_xalign(xalign)
    if ellipsize and not wrap:
        widget.set_ellipsize(Pango.EllipsizeMode.END)
    if wrap:
        widget.set_line_wrap(True)
        widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    for name in (css or "").split():
        widget.get_style_context().add_class(name)
    return widget


def css_button(text, *classes, tooltip=None):
    button = Gtk.Button(label=text)
    for name in ("action", *classes):
        button.get_style_context().add_class(name)
    if tooltip:
        button.set_tooltip_text(tooltip)
    return button


def clear(container):
    for child in container.get_children():
        container.remove(child)


def scrolled(child):
    window = Gtk.ScrolledWindow()
    window.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    window.add(child)
    return window


def empty_state(icon, title, copy):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    box.set_name("empty")
    box.set_valign(Gtk.Align.CENTER)
    box.pack_start(label(icon, "empty-icon", xalign=0.5), False, False, 0)
    box.pack_start(label(title, "empty-title", xalign=0.5), False, False, 0)
    copy_label = label(copy, "empty-copy", xalign=0.5, wrap=True)
    copy_label.set_justify(Gtk.Justification.CENTER)
    copy_label.set_halign(Gtk.Align.CENTER)
    copy_label.set_max_width_chars(70)
    box.pack_start(copy_label, False, False, 0)
    return box


def page_header(title, copy, *end_widgets):
    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    header.get_style_context().add_class("page-header")
    text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    text.set_valign(Gtk.Align.CENTER)
    text.pack_start(label(title, "section-title"), False, False, 0)
    copy_label = label(copy, "section-copy")
    text.pack_start(copy_label, False, False, 0)
    header.pack_start(text, True, True, 0)
    for widget in end_widgets:
        widget.set_valign(Gtk.Align.CENTER)
        header.pack_end(widget, False, False, 0)
    header.copy_label = copy_label
    return header


def pill(text, kind):
    widget = label(text, f"pill {kind}", xalign=0.5, ellipsize=False)
    widget.set_valign(Gtk.Align.CENTER)
    return widget


# --------------------------------------------------------------------------- #
# Application
# --------------------------------------------------------------------------- #


class NetworkCenter(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.window = None
        self.page = "wifi"
        self.nav_buttons = {}
        self.nav_badges = {}
        self.busy = 0
        self.wifi_iface = None
        self.ap_capable = None
        self.general = {}
        self.devices = []
        self.details = {}
        self.connections = []
        self.saved_ssids = {}
        self.networks = []
        self.selected_ssid = None
        self.selected_uuid = None
        self.hotspot_loaded = False
        self.refresh_running = False
        self.routes = []
        self.route_running = {}
        self.route_helper = "missing"
        self.route_default = None
        self.route_signature = None
        self.reserved = {}
        self.rate_labels = {}
        self.rate_samples = {}

    # ---- lifecycle -------------------------------------------------------- #

    def do_startup(self):
        Gtk.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def do_command_line(self, command_line):
        args = command_line.get_arguments()[1:]
        for arg in args:
            if arg.startswith("--page="):
                self.page = arg.split("=", 1)[1]
            elif arg in ("--hotspot", "--wifi", "--saved", "--overview", "--routing"):
                self.page = arg[2:]
        self.activate()
        if self.window:
            self.show_page(self.page)
        return 0

    def do_activate(self):
        if self.window:
            self.window.present()
            self.refresh(rescan=False)
            return
        self.build_window()
        self.window.show_all()
        self.show_page(self.page)
        self.refresh(rescan=True)
        GLib.timeout_add_seconds(6, self.on_tick)
        GLib.timeout_add(1500, self.on_rate_tick)

    def on_tick(self):
        if not self.window:
            return False
        if self.busy == 0 and not self.refresh_running:
            self.refresh(rescan=False, quiet=True)
        return True

    # ---- background work -------------------------------------------------- #

    def run_async(self, work, done=None, message=None):
        """Run `work()` off the UI thread, then `done(result, error)` on it."""
        self.busy += 1
        self.set_busy(message)

        def thread():
            try:
                result, error = work(), None
            except Exception as exc:  # noqa: BLE001 - surfaced to the user
                result, error = None, exc
            GLib.idle_add(finish, result, error)

        def finish(result, error):
            self.busy -= 1
            self.set_busy(None)
            if done:
                done(result, error)
            elif error:
                self.status(str(error), "bad")
            return False

        threading.Thread(target=thread, daemon=True).start()

    def set_busy(self, message):
        if self.busy > 0:
            self.spinner.start()
            if message:
                self.status(message, "busy")
        else:
            self.spinner.stop()

    def status(self, text, kind="info"):
        colors = {"good": "#78f0c2", "bad": "#ff6b81", "warn": "#ffcc66", "busy": "#5ee7f7"}
        escaped = GLib.markup_escape_text(text)
        if kind in colors:
            self.status_label.set_markup(f"<span foreground='{colors[kind]}'><b>{escaped}</b></span>")
        else:
            self.status_label.set_text(text)

    def refresh(self, rescan=False, quiet=False):
        if self.refresh_running:
            return
        self.refresh_running = True

        def work():
            general = read_general()
            devices = read_devices()
            details = read_device_details()
            connections = read_connections()
            saved = wifi_profile_ssids(connections)
            wifi = next((d for d in devices if d["type"] == "wifi"), None)
            iface = wifi["device"] if wifi else None
            networks, scan_error = [], None
            ap = None
            if iface:
                ap = wifi_supports_ap(iface)
                if general["wifi_radio"]:
                    try:
                        networks = scan_wifi(iface, rescan)
                    except NmcliError as error:
                        scan_error = str(error)
                        if rescan:
                            networks = scan_wifi(iface, False)
            return general, devices, details, connections, saved, iface, ap, networks, scan_error, read_reserved(connections)

        def done(result, error):
            self.refresh_running = False
            if error:
                self.status(str(error), "bad")
                return
            (self.general, self.devices, self.details, self.connections, self.saved_ssids,
             self.wifi_iface, self.ap_capable, self.networks, scan_error, self.reserved) = result
            self.render_all()
            if scan_error and not quiet:
                self.status(f"Scan: {scan_error}", "warn")
            elif not quiet:
                self.status(f"Updated  •  {len(self.networks)} networks  •  {len(self.connections)} saved profiles")

        self.run_async(work, done, None if quiet else ("Scanning for networks…" if rescan else "Refreshing…"))

    # ---- window ----------------------------------------------------------- #

    def build_window(self):
        self.window = Gtk.ApplicationWindow(application=self)
        self.window.set_title("Network Center")
        self.window.set_default_size(1060, 720)
        self.window.set_size_request(860, 560)
        self.window.set_position(Gtk.WindowPosition.CENTER)
        self.window.connect("key-press-event", self.on_key_press)
        self.window.connect("destroy", self.on_destroy)

        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.props.title = "NETWORK CENTER"
        header.props.subtitle = "Checking NetworkManager…"
        self.header = header
        refresh_button = Gtk.Button(label="󰑐")
        refresh_button.set_tooltip_text("Rescan and refresh (F5)")
        refresh_button.get_style_context().add_class("action")
        refresh_button.connect("clicked", lambda *_: self.refresh(rescan=True))
        header.pack_end(refresh_button)
        self.spinner = Gtk.Spinner()
        header.pack_end(self.spinner)
        self.window.set_titlebar(header)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.set_name("root")
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        root.pack_start(body, True, True, 0)
        body.pack_start(self.build_sidebar(), False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)
        self.stack.add_named(self.build_overview_page(), "overview")
        self.stack.add_named(self.build_wifi_page(), "wifi")
        self.stack.add_named(self.build_saved_page(), "saved")
        self.stack.add_named(self.build_hotspot_page(), "hotspot")
        self.stack.add_named(self.build_routing_page(), "routing")
        body.pack_start(self.stack, True, True, 0)

        statusbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        statusbar.set_name("statusbar")
        self.status_label = label("Ready")
        statusbar.pack_start(self.status_label, True, True, 0)
        statusbar.pack_end(label("F5 rescan  •  Ctrl+1-5 pages  •  Esc close", xalign=1.0), False, False, 0)
        root.pack_start(statusbar, False, False, 0)
        self.window.add(root)

    def on_destroy(self, *_args):
        self.window = None

    def build_sidebar(self):
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        sidebar.set_name("sidebar")
        sidebar.pack_start(label("CONTROL", "sidebar-title"), False, False, 0)
        for key, name, icon in PAGES:
            button = Gtk.Button()
            button.get_style_context().add_class("nav")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.pack_start(label(icon, "nav-icon", xalign=0.5, ellipsize=False), False, False, 0)
            row.pack_start(label(name, "nav-name"), True, True, 0)
            badge = label("", "nav-badge", xalign=1.0, ellipsize=False)
            row.pack_end(badge, False, False, 0)
            button.add(row)
            button.connect("clicked", lambda _b, k=key: self.show_page(k))
            sidebar.pack_start(button, False, False, 0)
            self.nav_buttons[key] = button
            self.nav_badges[key] = badge

        sidebar.pack_start(Gtk.Box(), True, True, 0)
        tools = label("TOOLS", "sidebar-title")
        sidebar.pack_start(tools, False, False, 0)
        nmtui = css_button("󰆍  Open nmtui", tooltip="Advanced editing in the terminal (VPN, 802.1X, static IP)")
        nmtui.connect("clicked", self.open_nmtui)
        sidebar.pack_start(nmtui, False, False, 2)
        return sidebar

    def show_page(self, key):
        if key not in self.nav_buttons:
            key = "wifi"
        self.page = key
        self.stack.set_visible_child_name(key)
        for name, button in self.nav_buttons.items():
            context = button.get_style_context()
            (context.add_class if name == key else context.remove_class)("active")

    def open_nmtui(self, *_args):
        script = os.path.expanduser("~/.config/hypr/scripts/WaybarScripts.sh")
        try:
            if os.access(script, os.X_OK):
                subprocess.Popen([script, "--nmtui"], start_new_session=True)
            else:
                subprocess.Popen(["kitty", "nmtui"], start_new_session=True)
        except OSError as error:
            self.status(f"Could not open nmtui: {error}", "bad")

    def on_key_press(self, _window, event):
        control = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        if event.keyval == Gdk.KEY_Escape:
            self.window.close()
            return True
        if event.keyval == Gdk.KEY_F5:
            self.refresh(rescan=True)
            return True
        if control and Gdk.KEY_1 <= event.keyval < Gdk.KEY_1 + len(PAGES):
            self.show_page(PAGES[event.keyval - Gdk.KEY_1][0])
            return True
        return False

    # ---- rendering -------------------------------------------------------- #

    def render_all(self):
        connectivity = self.general.get("connectivity", "unknown")
        active = [d for d in self.devices if d["state"] == "connected" and d["type"] not in ("bridge", "tun")]
        summary = ", ".join(d["connection"] for d in active[:2]) or "No active connection"
        self.header.props.subtitle = f"{summary}  •  internet: {connectivity}"
        self.nav_badges["wifi"].set_text(str(len(self.networks)) if self.wifi_iface else "—")
        self.nav_badges["saved"].set_text(str(len(self.connections)))
        hotspot_on = any(c["name"] == HOTSPOT_NAME and c["active"] for c in self.connections)
        self.nav_badges["hotspot"].set_text("ON" if hotspot_on else ("—" if not self.wifi_iface else ""))
        self.render_overview()
        self.render_wifi()
        self.render_saved()
        self.render_hotspot()
        self.render_routing()

    # ---- overview page ---------------------------------------------------- #

    def build_overview_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.get_style_context().add_class("page")
        page.pack_start(page_header("Overview", "Live state of every network interface"), False, False, 0)
        self.overview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.overview_box.set_margin_start(22)
        self.overview_box.set_margin_end(22)
        self.overview_box.set_margin_top(18)
        self.overview_box.set_margin_bottom(18)
        page.pack_start(scrolled(self.overview_box), True, True, 0)
        return page

    def render_overview(self):
        clear(self.overview_box)
        connectivity = self.general.get("connectivity", "unknown")
        state_class = {"full": "state-good", "limited": "state-warn", "portal": "state-warn"}.get(
            connectivity, "state-bad"
        )
        state_text = {
            "full": "Online",
            "limited": "Limited connectivity",
            "portal": "Captive portal — sign in required",
            "none": "Offline",
        }.get(connectivity, connectivity.capitalize() or "Unknown")

        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        hero.get_style_context().add_class("card")
        hero.pack_start(label("󰖟", "card-icon", ellipsize=False), False, False, 0)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        texts.pack_start(label(state_text, f"big-state {state_class}"), False, False, 0)
        wifi_text = (
            f"Wi-Fi adapter: {self.wifi_iface} ({'radio on' if self.general.get('wifi_radio') else 'radio off'})"
            if self.wifi_iface
            else "No Wi-Fi adapter detected on this machine"
        )
        texts.pack_start(label(wifi_text, "section-copy"), False, False, 0)
        hero.pack_start(texts, True, True, 0)
        if self.wifi_iface:
            radio = Gtk.Switch()
            radio.set_active(bool(self.general.get("wifi_radio")))
            radio.set_valign(Gtk.Align.CENTER)
            radio.set_tooltip_text("Wi-Fi radio")
            radio.connect("notify::active", self.on_radio_toggled)
            hero.pack_end(radio, False, False, 0)
        self.overview_box.pack_start(hero, False, False, 0)

        grid = Gtk.FlowBox()
        grid.set_selection_mode(Gtk.SelectionMode.NONE)
        grid.set_max_children_per_line(2)
        grid.set_min_children_per_line(1)
        grid.set_column_spacing(12)
        grid.set_row_spacing(12)
        grid.set_homogeneous(True)
        for device in self.devices:
            if "externally" not in device["state"]:
                grid.add(self.device_card(device))
        self.overview_box.pack_start(grid, False, False, 0)
        self.overview_box.show_all()

    def device_card(self, device):
        info = self.details.get(device["device"], {})
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("card")
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        top.pack_start(label(TYPE_ICONS.get(device["type"], "󰛳"), "card-icon", ellipsize=False), False, False, 0)
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        names.pack_start(label(device["device"], "card-title"), False, False, 0)
        names.pack_start(label(device["type"], "row-meta"), False, False, 0)
        top.pack_start(names, True, True, 0)
        state = device["state"]
        kind = "on" if state == "connected" else ("warn" if "connecting" in state else "off")
        top.pack_end(pill(state.upper(), kind), False, False, 0)
        card.pack_start(top, False, False, 0)

        grid = Gtk.Grid(column_spacing=14, row_spacing=4)
        rows = [
            ("Connection", device["connection"] if device["connection"] != "--" else "—"),
            ("IPv4", ", ".join(info.get("ip4", [])) or "—"),
            ("Gateway", info.get("gateway") or "—"),
            ("DNS", ", ".join(info.get("dns", [])) or "—"),
            ("MAC", info.get("mac") or "—"),
        ]
        for index, (key, value) in enumerate(rows):
            grid.attach(label(key, "kv-key"), 0, index, 1, 1)
            value_label = label(value, "kv-value")
            value_label.set_selectable(True)
            value_label.set_hexpand(True)
            grid.attach(value_label, 1, index, 1, 1)
        card.pack_start(grid, False, False, 0)

        if device["state"] == "connected" and device["type"] not in ("bridge", "tun", "loopback"):
            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            disconnect = css_button("Disconnect", "danger")
            disconnect.connect("clicked", lambda *_: self.disconnect_device(device["device"]))
            actions.pack_end(disconnect, False, False, 0)
            card.pack_start(actions, False, False, 0)
        elif device["state"] == "disconnected" and device["type"] in ("ethernet", "wifi"):
            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            connect = css_button("Connect", "primary")
            connect.connect("clicked", lambda *_: self.connect_device(device["device"]))
            actions.pack_end(connect, False, False, 0)
            card.pack_start(actions, False, False, 0)
        return card

    # ---- Wi-Fi page ------------------------------------------------------- #

    def build_wifi_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.get_style_context().add_class("page")
        self.wifi_switch = Gtk.Switch()
        self.wifi_switch.set_tooltip_text("Wi-Fi radio on/off")
        self.wifi_switch_handler = self.wifi_switch.connect("notify::active", self.on_radio_toggled)
        hidden = css_button("󰛐  Hidden network", tooltip="Connect to a network that does not broadcast its name")
        hidden.connect("clicked", self.on_hidden_network)
        self.wifi_header = page_header("Wi-Fi", "Nearby networks", self.wifi_switch, hidden)
        page.pack_start(self.wifi_header, False, False, 0)

        self.wifi_stack = Gtk.Stack()
        self.wifi_list = Gtk.ListBox()
        self.wifi_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.wifi_list.connect("row-selected", self.on_wifi_selected)
        self.wifi_list.connect("row-activated", lambda *_: self.on_wifi_primary())
        self.wifi_stack.add_named(scrolled(self.wifi_list), "list")
        self.wifi_empty = Gtk.Box()
        self.wifi_stack.add_named(self.wifi_empty, "empty")
        page.pack_start(self.wifi_stack, True, True, 0)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.get_style_context().add_class("actions")
        self.wifi_detail = label("Select a network", "hint")
        actions.pack_start(self.wifi_detail, True, True, 0)
        self.wifi_forget = css_button("Forget", "danger")
        self.wifi_forget.connect("clicked", lambda *_: self.on_wifi_forget())
        self.wifi_primary = css_button("Connect", "primary")
        self.wifi_primary.connect("clicked", lambda *_: self.on_wifi_primary())
        for widget in (self.wifi_primary, self.wifi_forget):
            widget.set_valign(Gtk.Align.CENTER)
            actions.pack_end(widget, False, False, 0)
        page.pack_start(actions, False, False, 0)
        return page

    def render_wifi(self):
        self.wifi_switch.handler_block(self.wifi_switch_handler)
        self.wifi_switch.set_active(bool(self.general.get("wifi_radio")))
        self.wifi_switch.handler_unblock(self.wifi_switch_handler)
        self.wifi_switch.set_sensitive(self.wifi_iface is not None)

        if not self.wifi_iface:
            self.set_empty(
                self.wifi_stack,
                "wifi",
                empty_state(
                    "󰖪",
                    "No Wi-Fi adapter detected",
                    "NetworkManager does not see any wireless hardware on this machine. Plug in a USB "
                    "Wi-Fi dongle or install the adapter's driver and this page will light up automatically. "
                    "Wired and saved connections are still managed from Overview and Saved.",
                ),
            )
            self.wifi_header.copy_label.set_text("No wireless hardware")
            self.update_wifi_actions()
            return
        if not self.general.get("wifi_radio"):
            self.set_empty(
                self.wifi_stack,
                "wifi",
                empty_state("󰖪", "Wi-Fi is turned off", "Use the switch above to turn the radio on and scan."),
            )
            self.wifi_header.copy_label.set_text(f"{self.wifi_iface}  •  radio off")
            self.update_wifi_actions()
            return

        current = next((n for n in self.networks if n["in_use"]), None)
        self.wifi_header.copy_label.set_text(
            f"{self.wifi_iface}  •  {len(self.networks)} networks"
            + (f"  •  connected to {current['ssid']}" if current else "")
        )
        clear(self.wifi_list)
        if not self.networks:
            self.set_empty(
                self.wifi_stack,
                "wifi",
                empty_state("󰤮", "No networks found", "Press F5 or the refresh button to scan again."),
            )
            self.update_wifi_actions()
            return

        reselect = None
        for network in self.networks:
            row = self.wifi_row(network)
            self.wifi_list.add(row)
            if network["ssid"] == self.selected_ssid:
                reselect = row
        self.wifi_list.show_all()
        self.wifi_stack.set_visible_child_name("list")
        if reselect:
            self.wifi_list.select_row(reselect)
        self.update_wifi_actions()

    def set_empty(self, stack, key, widget):
        holder = stack.get_child_by_name("empty")
        clear(holder)
        holder.pack_start(widget, True, True, 0)
        holder.show_all()
        stack.set_visible_child_name("empty")
        if key == "wifi":
            self.selected_ssid = None

    def wifi_row(self, network):
        row = Gtk.ListBoxRow()
        row.network = network
        context = row.get_style_context()
        context.add_class("net-row")
        if network["in_use"]:
            context.add_class("current")
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        inner.get_style_context().add_class("row-inner")
        icon = label(signal_icon(network["signal"]), "row-icon", xalign=0.5, ellipsize=False)
        icon.get_style_context().add_class("strong" if network["signal"] >= 60 else ("weak" if network["signal"] < 35 else ""))
        icon.set_valign(Gtk.Align.CENTER)
        inner.pack_start(icon, False, False, 0)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        texts.set_valign(Gtk.Align.CENTER)
        texts.pack_start(label(network["ssid"], "row-title"), False, False, 0)
        meta = [f"{network['signal']}%", band_label(network["freq"]), f"ch {network['channel']}" if network["channel"] else "",
                network["security"] or "Open"]
        texts.pack_start(label("  •  ".join(m for m in meta if m), "row-meta"), False, False, 0)
        inner.pack_start(texts, True, True, 0)

        if network["in_use"]:
            inner.pack_end(pill("CONNECTED", "on"), False, False, 0)
        elif network["ssid"] in self.saved_ssids:
            inner.pack_end(pill("SAVED", "off"), False, False, 0)
        if network["security"]:
            lock = label("󰌾", "lock", ellipsize=False)
            lock.set_valign(Gtk.Align.CENTER)
            inner.pack_end(lock, False, False, 0)
        row.add(inner)
        return row

    def on_wifi_selected(self, _listbox, row):
        self.selected_ssid = row.network["ssid"] if row else None
        self.update_wifi_actions()

    def selected_network(self):
        return next((n for n in self.networks if n["ssid"] == self.selected_ssid), None)

    def update_wifi_actions(self):
        network = self.selected_network() if self.wifi_iface else None
        if not network:
            self.wifi_primary.set_label("Connect")
            self.wifi_primary.set_sensitive(False)
            self.wifi_forget.set_sensitive(False)
            self.wifi_detail.set_text("Select a network  •  double-click or Enter to connect")
            return
        saved = network["ssid"] in self.saved_ssids
        self.wifi_primary.set_sensitive(True)
        self.wifi_primary.set_label("Disconnect" if network["in_use"] else "Connect")
        context = self.wifi_primary.get_style_context()
        if network["in_use"]:
            context.remove_class("primary")
        else:
            context.add_class("primary")
        self.wifi_forget.set_sensitive(saved)
        details = [network["ssid"], network["bssid"], network["rate"]]
        self.wifi_detail.set_text("  •  ".join(d for d in details if d))

    def on_wifi_primary(self):
        network = self.selected_network()
        if not network:
            return
        if network["in_use"]:
            self.disconnect_device(self.wifi_iface)
        else:
            self.connect_wifi(network)

    def connect_wifi(self, network, password=None, hidden=False):
        ssid = network["ssid"]
        profile = self.saved_ssids.get(ssid)
        if profile and password is None:
            self.run_async(
                lambda: nmcli("connection", "up", "uuid", profile["uuid"], "ifname", self.wifi_iface, timeout=90),
                lambda _r, error: self.after_connect(network, error, retry_with_password=True),
                f"Connecting to {ssid}…",
            )
            return
        if network.get("security") and password is None and not hidden:
            password = self.ask_password(ssid, network["security"])
            if password is None:
                return

        def work():
            if profile:
                nmcli("connection", "delete", "uuid", profile["uuid"])
            args = ["device", "wifi", "connect", ssid, "ifname", self.wifi_iface]
            if password:
                args += ["password", password]
            if hidden:
                args += ["hidden", "yes"]
            try:
                return nmcli(*args, timeout=90)
            except NmcliError:
                # nmcli keeps a half-created profile after a failed attempt; drop it
                # so the next try asks for the password again.
                try:
                    nmcli("connection", "delete", "id", ssid)
                except NmcliError:
                    pass
                raise

        self.run_async(work, lambda _r, error: self.after_connect(network, error), f"Connecting to {ssid}…")

    def after_connect(self, network, error, retry_with_password=False):
        if not error:
            self.status(f"Connected to {network['ssid']}", "good")
            self.refresh()
            return
        message = str(error)
        if retry_with_password and network.get("security") and is_auth_failure(message):
            self.status("Saved password was rejected — enter it again", "warn")
            password = self.ask_password(network["ssid"], network["security"], retry=True)
            if password is not None:
                self.connect_wifi(network, password=password)
            return
        if is_auth_failure(message):
            message = "Wrong password or authentication failed"
        self.status(f"Could not connect to {network['ssid']}: {message}", "bad")
        self.refresh()

    def on_wifi_forget(self):
        network = self.selected_network()
        profile = self.saved_ssids.get(network["ssid"]) if network else None
        if not profile:
            return
        if not self.confirm(f"Forget “{network['ssid']}”?", "The saved password and settings will be removed."):
            return
        self.run_async(
            lambda: nmcli("connection", "delete", "uuid", profile["uuid"]),
            lambda _r, error: self.after_action(error, f"Forgot {network['ssid']}"),
            "Removing saved network…",
        )

    def on_hidden_network(self, *_args):
        if not self.wifi_iface:
            self.status("No Wi-Fi adapter detected", "warn")
            return
        dialog, entries = self.form_dialog(
            "Connect to hidden network",
            "Enter the exact network name. Leave the password empty for open networks.",
            [("Network name (SSID)", False), ("Password", True)],
            "Connect",
        )
        response = dialog.run()
        ssid, password = entries[0].get_text().strip(), entries[1].get_text()
        dialog.destroy()
        if response != Gtk.ResponseType.OK or not ssid:
            return
        network = {"ssid": ssid, "security": "WPA" if password else ""}
        self.connect_wifi(network, password=password or "", hidden=True)

    def on_radio_toggled(self, switch, _pspec):
        enabled = switch.get_active()
        self.run_async(
            lambda: nmcli("radio", "wifi", "on" if enabled else "off"),
            lambda _r, error: self.after_radio(error, enabled),
            "Turning Wi-Fi on…" if enabled else "Turning Wi-Fi off…",
        )

    def after_radio(self, error, enabled):
        if error:
            self.status(str(error), "bad")
            self.refresh()
            return
        self.status("Wi-Fi on — scanning…" if enabled else "Wi-Fi off", "good")
        # Give the driver a moment before scanning.
        GLib.timeout_add(1800 if enabled else 200, lambda: (self.refresh(rescan=enabled), False)[1])

    def disconnect_device(self, iface):
        self.run_async(
            lambda: nmcli("device", "disconnect", iface),
            lambda _r, error: self.after_action(error, f"Disconnected {iface}"),
            f"Disconnecting {iface}…",
        )

    def connect_device(self, iface):
        self.run_async(
            lambda: nmcli("device", "connect", iface, timeout=90),
            lambda _r, error: self.after_action(error, f"Connected {iface}"),
            f"Connecting {iface}…",
        )

    def after_action(self, error, success):
        if error:
            self.status(str(error), "bad")
        else:
            self.status(success, "good")
        self.refresh()

    # ---- saved page ------------------------------------------------------- #

    def build_saved_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.get_style_context().add_class("page")
        page.pack_start(
            page_header("Saved connections", "Every NetworkManager profile: Wi-Fi, wired, VPN, hotspot"), False, False, 0
        )
        self.saved_list = Gtk.ListBox()
        self.saved_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.saved_list.connect("row-selected", self.on_saved_selected)
        self.saved_list.connect("row-activated", lambda *_: self.on_saved_primary())
        page.pack_start(scrolled(self.saved_list), True, True, 0)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.get_style_context().add_class("actions")
        self.saved_auto = Gtk.CheckButton(label="Connect automatically")
        self.saved_auto.get_style_context().add_class("hint")
        self.saved_auto_handler = self.saved_auto.connect("toggled", self.on_saved_autoconnect)
        self.saved_auto.set_valign(Gtk.Align.CENTER)
        actions.pack_start(self.saved_auto, False, False, 0)
        self.saved_forget = css_button("Forget", "danger")
        self.saved_forget.connect("clicked", lambda *_: self.on_saved_forget())
        self.saved_primary = css_button("Activate", "primary")
        self.saved_primary.connect("clicked", lambda *_: self.on_saved_primary())
        for widget in (self.saved_primary, self.saved_forget):
            widget.set_valign(Gtk.Align.CENTER)
            actions.pack_end(widget, False, False, 0)
        page.pack_start(actions, False, False, 0)
        return page

    def render_saved(self):
        clear(self.saved_list)
        reselect = None
        external = {d["connection"] for d in self.devices if "externally" in d["state"]}
        ordered = sorted((c for c in self.connections if not (c["active"] and c["name"] in external)), key=lambda c: (not c["active"], c["type"], c["name"].lower()))
        for conn in ordered:
            row = Gtk.ListBoxRow()
            row.conn = conn
            context = row.get_style_context()
            context.add_class("net-row")
            if conn["active"]:
                context.add_class("current")
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            inner.get_style_context().add_class("row-inner")
            icon = label(TYPE_ICONS.get(conn["type"], "󰛳"), "row-icon", xalign=0.5, ellipsize=False)
            icon.set_valign(Gtk.Align.CENTER)
            inner.pack_start(icon, False, False, 0)
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            texts.set_valign(Gtk.Align.CENTER)
            texts.pack_start(label(conn["name"], "row-title"), False, False, 0)
            kind = {"802-11-wireless": "Wi-Fi", "802-3-ethernet": "Ethernet"}.get(conn["type"], conn["type"])
            meta = [kind, conn["device"], "auto-connect" if conn["autoconnect"] else "manual"]
            texts.pack_start(label("  •  ".join(m for m in meta if m), "row-meta"), False, False, 0)
            inner.pack_start(texts, True, True, 0)
            inner.pack_end(pill("ACTIVE", "on") if conn["active"] else pill("IDLE", "off"), False, False, 0)
            row.add(inner)
            self.saved_list.add(row)
            if conn["uuid"] == self.selected_uuid:
                reselect = row
        self.saved_list.show_all()
        if reselect:
            self.saved_list.select_row(reselect)
        self.update_saved_actions()

    def selected_connection(self):
        return next((c for c in self.connections if c["uuid"] == self.selected_uuid), None)

    def on_saved_selected(self, _listbox, row):
        self.selected_uuid = row.conn["uuid"] if row else None
        self.update_saved_actions()

    def update_saved_actions(self):
        conn = self.selected_connection()
        self.saved_primary.set_sensitive(conn is not None)
        self.saved_forget.set_sensitive(conn is not None)
        self.saved_auto.set_sensitive(conn is not None)
        self.saved_auto.handler_block(self.saved_auto_handler)
        self.saved_auto.set_active(bool(conn and conn["autoconnect"]))
        self.saved_auto.handler_unblock(self.saved_auto_handler)
        context = self.saved_primary.get_style_context()
        if conn and conn["active"]:
            self.saved_primary.set_label("Deactivate")
            context.remove_class("primary")
        else:
            self.saved_primary.set_label("Activate")
            context.add_class("primary")

    def on_saved_primary(self):
        conn = self.selected_connection()
        if not conn:
            return
        action = "down" if conn["active"] else "up"
        self.run_async(
            lambda: nmcli("connection", action, "uuid", conn["uuid"], timeout=90),
            lambda _r, error: self.after_action(
                error, f"{'Deactivated' if action == 'down' else 'Activated'} {conn['name']}"
            ),
            f"{'Deactivating' if action == 'down' else 'Activating'} {conn['name']}…",
        )

    def on_saved_forget(self):
        conn = self.selected_connection()
        if not conn:
            return
        warning = "This profile is currently active and will disconnect.\n" if conn["active"] else ""
        if not self.confirm(f"Forget “{conn['name']}”?", warning + "The profile and its saved secrets will be deleted."):
            return
        self.run_async(
            lambda: nmcli("connection", "delete", "uuid", conn["uuid"]),
            lambda _r, error: self.after_action(error, f"Forgot {conn['name']}"),
            "Removing profile…",
        )

    def on_saved_autoconnect(self, button):
        conn = self.selected_connection()
        if not conn:
            return
        value = "yes" if button.get_active() else "no"
        self.run_async(
            lambda: nmcli("connection", "modify", "uuid", conn["uuid"], "connection.autoconnect", value),
            lambda _r, error: self.after_action(
                error, f"{conn['name']}: auto-connect {'on' if value == 'yes' else 'off'}"
            ),
        )

    # ---- hotspot page ----------------------------------------------------- #

    def build_hotspot_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.get_style_context().add_class("page")
        page.pack_start(
            page_header("Hotspot", "Share this machine's internet connection over Wi-Fi"), False, False, 0
        )
        self.hotspot_stack = Gtk.Stack()
        page.pack_start(self.hotspot_stack, True, True, 0)

        form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        form.set_margin_start(22)
        form.set_margin_end(22)
        form.set_margin_top(18)
        form.set_margin_bottom(18)

        status = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        status.get_style_context().add_class("card")
        status.pack_start(label("󰀂", "card-icon", ellipsize=False), False, False, 0)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.hotspot_state = label("Hotspot is off", "big-state")
        self.hotspot_sub = label("", "section-copy")
        texts.pack_start(self.hotspot_state, False, False, 0)
        texts.pack_start(self.hotspot_sub, False, False, 0)
        status.pack_start(texts, True, True, 0)
        self.hotspot_toggle = css_button("Start hotspot", "primary")
        self.hotspot_toggle.set_valign(Gtk.Align.CENTER)
        self.hotspot_toggle.connect("clicked", self.on_hotspot_toggle)
        status.pack_end(self.hotspot_toggle, False, False, 0)
        form.pack_start(status, False, False, 0)

        self.hotspot_warning = label("", "warning-box", wrap=True)
        form.pack_start(self.hotspot_warning, False, False, 0)

        settings = Gtk.Grid(column_spacing=14, row_spacing=10)
        settings.get_style_context().add_class("card")
        settings.attach(label("NETWORK NAME", "form-label"), 0, 0, 1, 1)
        self.hotspot_ssid = Gtk.Entry()
        self.hotspot_ssid.set_hexpand(True)
        self.hotspot_ssid.set_max_length(32)
        settings.attach(self.hotspot_ssid, 1, 0, 2, 1)

        settings.attach(label("PASSWORD", "form-label"), 0, 1, 1, 1)
        self.hotspot_password = Gtk.Entry()
        self.hotspot_password.set_visibility(False)
        self.hotspot_password.set_max_length(63)
        self.hotspot_password.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "view-reveal-symbolic")
        self.hotspot_password.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, "Show / hide")
        self.hotspot_password.connect(
            "icon-press", lambda entry, *_: entry.set_visibility(not entry.get_visibility())
        )
        settings.attach(self.hotspot_password, 1, 1, 1, 1)
        generate = css_button("󰒓  Generate", tooltip="Create a random 12-character password")
        generate.connect("clicked", self.on_generate_password)
        settings.attach(generate, 2, 1, 1, 1)

        settings.attach(label("BAND", "form-label"), 0, 2, 1, 1)
        self.hotspot_band = Gtk.ComboBoxText()
        for key, text in (("", "Automatic"), ("bg", "2.4 GHz — best range & compatibility"), ("a", "5 GHz — faster, shorter range")):
            self.hotspot_band.append(key, text)
        self.hotspot_band.set_active_id("bg")
        settings.attach(self.hotspot_band, 1, 2, 2, 1)

        copy_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        copy_creds = css_button("󰆏  Copy credentials")
        copy_creds.connect("clicked", self.on_copy_hotspot)
        copy_box.pack_end(copy_creds, False, False, 0)
        save = css_button("Save settings")
        save.set_tooltip_text("Store the settings without starting the hotspot")
        save.connect("clicked", lambda *_: self.save_hotspot(start=False))
        copy_box.pack_end(save, False, False, 0)
        settings.attach(copy_box, 0, 3, 3, 1)
        settings.attach(
            label("Password must be 8-63 characters (WPA2). Settings are stored in the NetworkManager "
                  f"profile “{HOTSPOT_NAME}”.", "hint", wrap=True),
            0, 4, 3, 1,
        )
        form.pack_start(settings, False, False, 0)

        clients_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        clients_card.get_style_context().add_class("card")
        clients_card.pack_start(label("CONNECTED DEVICES", "form-label"), False, False, 0)
        self.hotspot_clients = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        clients_card.pack_start(self.hotspot_clients, False, False, 0)
        form.pack_start(clients_card, False, False, 0)

        self.hotspot_stack.add_named(scrolled(form), "form")
        self.hotspot_stack.add_named(Gtk.Box(), "empty")
        return page

    def hotspot_connection(self):
        return next((c for c in self.connections if c["name"] == HOTSPOT_NAME), None)

    def render_hotspot(self):
        if not self.wifi_iface:
            self.set_empty(
                self.hotspot_stack,
                "hotspot",
                empty_state(
                    "󰀂",
                    "Hotspot needs a Wi-Fi adapter",
                    "This machine has no wireless hardware, so it cannot broadcast a hotspot. "
                    "The page becomes available as soon as NetworkManager detects a Wi-Fi device.",
                ),
            )
            return
        self.hotspot_stack.set_visible_child_name("form")

        if not self.hotspot_loaded:
            self.hotspot_loaded = True
            self.run_async(read_hotspot_settings, self.fill_hotspot_form)

        conn = self.hotspot_connection()
        active = bool(conn and conn["active"])
        ctx = self.hotspot_state.get_style_context()
        for name in ("state-good", "state-off"):
            ctx.remove_class(name)
        ctx.add_class("state-good" if active else "state-off")
        self.hotspot_state.set_text("Hotspot is ON" if active else "Hotspot is off")
        self.hotspot_toggle.set_label("Stop hotspot" if active else "Start hotspot")
        toggle_ctx = self.hotspot_toggle.get_style_context()
        if active:
            toggle_ctx.remove_class("primary")
            toggle_ctx.add_class("danger")
        else:
            toggle_ctx.remove_class("danger")
            toggle_ctx.add_class("primary")

        uplink = [
            d for d in self.devices
            if d["state"] == "connected" and d["type"] in ("ethernet", "gsm", "wifi", "bluetooth")
            and d["device"] != self.wifi_iface
        ]
        if active:
            ip = ", ".join(self.details.get(self.wifi_iface, {}).get("ip4", [])) or "—"
            self.hotspot_sub.set_text(f"Broadcasting on {self.wifi_iface}  •  gateway {ip}")
        else:
            self.hotspot_sub.set_text(
                f"Will share: {', '.join(d['connection'] for d in uplink)}" if uplink else "No other uplink — clients get a local network only"
            )

        warnings = []
        if self.ap_capable is False:
            warnings.append("This adapter does not report access-point (AP) support; starting a hotspot may fail.")
        wifi_device = next((d for d in self.devices if d["device"] == self.wifi_iface), None)
        if wifi_device and wifi_device["state"] == "connected" and not active:
            warnings.append(
                f"{self.wifi_iface} is connected to “{wifi_device['connection']}”. Most adapters cannot be a client and a "
                "hotspot at once, so starting the hotspot will drop that Wi-Fi connection."
            )
        if not self.general.get("wifi_radio"):
            warnings.append("Wi-Fi radio is off — it will be turned on when the hotspot starts.")
        self.hotspot_warning.set_text("\n".join(warnings))
        self.hotspot_warning.set_visible(bool(warnings))
        self.hotspot_warning.set_no_show_all(not warnings)

        clear(self.hotspot_clients)
        clients = hotspot_clients(self.wifi_iface) if active else []
        if clients:
            for ip, mac in clients:
                self.hotspot_clients.pack_start(label(f"󰾰  {ip}    {mac}", "kv-value"), False, False, 0)
        else:
            self.hotspot_clients.pack_start(
                label("No devices connected" if active else "Start the hotspot to see connected devices", "hint"),
                False, False, 0,
            )
        self.hotspot_clients.show_all()

    def fill_hotspot_form(self, settings, _error):
        if settings:
            self.hotspot_ssid.set_text(settings["ssid"])
            self.hotspot_password.set_text(settings["password"])
            self.hotspot_band.set_active_id(settings["band"] if settings["band"] in ("a", "bg") else "")
        if not self.hotspot_ssid.get_text():
            host = os.uname().nodename.split(".")[0] or "Linux"
            self.hotspot_ssid.set_text(f"{host}-hotspot"[:32])
        if not self.hotspot_password.get_text():
            self.hotspot_password.set_text(generate_password())

    def on_generate_password(self, *_args):
        self.hotspot_password.set_text(generate_password())
        self.hotspot_password.set_visibility(True)

    def on_copy_hotspot(self, *_args):
        text = f"Wi-Fi: {self.hotspot_ssid.get_text()}\nPassword: {self.hotspot_password.get_text()}"
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.status("Hotspot name and password copied", "good")

    def on_hotspot_toggle(self, *_args):
        conn = self.hotspot_connection()
        if conn and conn["active"]:
            self.run_async(
                lambda: nmcli("connection", "down", "id", HOTSPOT_NAME),
                lambda _r, error: self.after_action(error, "Hotspot stopped"),
                "Stopping hotspot…",
            )
            return
        self.save_hotspot(start=True)

    def save_hotspot(self, start):
        ssid = self.hotspot_ssid.get_text().strip()
        password = self.hotspot_password.get_text()
        band = self.hotspot_band.get_active_id() or ""
        if not ssid:
            self.status("Hotspot name cannot be empty", "bad")
            return
        if not 8 <= len(password) <= 63:
            self.status("Hotspot password must be 8-63 characters", "bad")
            return
        iface = self.wifi_iface
        exists = self.hotspot_connection() is not None

        def work():
            settings = [
                "connection.interface-name", iface,
                "connection.autoconnect", "no",
                "802-11-wireless.ssid", ssid,
                "802-11-wireless.mode", "ap",
                "802-11-wireless.band", band,
                "802-11-wireless.channel", "",
                "ipv4.method", "shared",
                "ipv6.method", "ignore",
                "wifi-sec.key-mgmt", "wpa-psk",
                "wifi-sec.proto", "rsn",
                "wifi-sec.pairwise", "ccmp",
                "wifi-sec.group", "ccmp",
                "wifi-sec.psk", password,
            ]
            if exists:
                nmcli("connection", "modify", "id", HOTSPOT_NAME, *settings)
            else:
                nmcli("connection", "add", "type", "wifi", "con-name", HOTSPOT_NAME, *settings)
            if start:
                nmcli("radio", "wifi", "on")
                nmcli("connection", "up", "id", HOTSPOT_NAME, timeout=90)

        def done(_result, error):
            if error:
                message = str(error)
                if start and self.ap_capable is False:
                    message += " (adapter has no AP mode)"
                self.status(f"Hotspot: {message}", "bad")
            else:
                self.status(f"Hotspot “{ssid}” is live" if start else "Hotspot settings saved", "good")
            self.refresh()

        self.run_async(work, done, "Starting hotspot…" if start else "Saving hotspot settings…")

    # ---- app routing page ------------------------------------------------- #

    def build_routing_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.get_style_context().add_class("page")
        self.route_new = css_button("󰐕  New route", "primary", tooltip="Pick an app and the link it should use (Ctrl+N)")
        self.route_new.connect("clicked", lambda *_: self.open_route_dialog())
        self.routing_header = page_header(
            "App Routing", "Choose which network link each app uses", self.route_new
        )
        page.pack_start(self.routing_header, False, False, 0)
        self.routing_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ("start", "end"):
            getattr(self.routing_box, f"set_margin_{side}")(22)
        self.routing_box.set_margin_top(16)
        self.routing_box.set_margin_bottom(18)
        page.pack_start(scrolled(self.routing_box), True, True, 0)
        return page

    def routable_links(self):
        links = [d for d in self.devices if d["type"] in ROUTABLE_TYPES]
        known = {d["device"] for d in links}
        # Keep links that routes point at even when unplugged, so they show as down.
        for route in self.routes:
            if route["iface"] not in known:
                known.add(route["iface"])
                links.append({"device": route["iface"], "type": "ethernet", "state": "unavailable", "connection": "--"})
        return links

    def link_color(self, iface):
        names = [d["device"] for d in self.routable_links()]
        return LINK_COLORS[names.index(iface) % len(LINK_COLORS)] if iface in names else "none"

    def load_routing_state(self):
        self.routes = load_routes()
        self.route_running = running_scopes()
        self.route_helper = helper_state()
        self.route_default = default_link()

    def render_routing(self, force=False):
        self.load_routing_state()
        links = self.routable_links()
        signature = repr((
            self.route_helper, self.route_default, self.routes, self.reserved, sorted((k, sorted(v)) for k, v in self.route_running.items()),
            [(d["device"], d["state"], d["connection"], self.details.get(d["device"], {}).get("ip4"),
              self.details.get(d["device"], {}).get("gateway")) for d in links],
        ))
        running = sum(1 for r in self.routes if r["id"] in self.route_running)
        self.nav_badges["routing"].set_text(f"{running}/{len(self.routes)}" if self.routes else "")
        if signature == self.route_signature and not force:
            return
        self.route_signature = signature
        self.routing_header.copy_label.set_text(
            f"{len(links)} links  •  {len(self.routes)} routed apps  •  {running} running"
            if self.routes else "Choose which network link each app uses"
        )

        clear(self.routing_box)
        self.rate_labels = {}
        if self.route_helper != "ok":
            self.routing_box.pack_start(self.setup_card(), False, False, 0)

        self.routing_box.pack_start(label("LINKS", "group-title"), False, False, 0)
        tiles = Gtk.FlowBox()
        tiles.set_selection_mode(Gtk.SelectionMode.NONE)
        tiles.set_homogeneous(True)
        tiles.set_min_children_per_line(1)
        tiles.set_max_children_per_line(3)
        tiles.set_column_spacing(10)
        tiles.set_row_spacing(10)
        for device in links:
            tiles.add(self.link_tile(device))
        if not links:
            tiles.add(label("NetworkManager reports no wired or wireless links.", "hint"))
        self.routing_box.pack_start(tiles, False, False, 0)
        if len([d for d in links if d["state"] == "connected"]) < 2:
            self.routing_box.pack_start(
                label("Only one link is connected right now. Routes still work: plug in a second adapter "
                      "(USB Ethernet, Wi-Fi, phone tethering) and pick it per app.", "group-copy", wrap=True),
                False, False, 0,
            )

        title = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        title.pack_start(label("ROUTED APPS", "group-title"), True, True, 0)
        self.routing_box.pack_start(title, False, False, 6)
        if not self.routes:
            self.routing_box.pack_start(self.routes_empty(), False, False, 0)
        for route in self.routes:
            self.routing_box.pack_start(self.route_card(route), False, False, 0)

        self.routing_box.pack_start(
            label("How it works: each routed app starts in its own group, and only that group's traffic is sent "
                  "through the chosen link. If that link goes down, the app goes offline instead of silently "
                  "switching to another link. DNS lookups still use your system resolver. An app that is already "
                  "open outside a route keeps using the default link, so close it first.", "group-copy", wrap=True),
            False, False, 8,
        )
        self.routing_box.show_all()
        self.update_rates()

    def setup_card(self):
        update = self.route_helper == "outdated"
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        card.get_style_context().add_class("setup-card")
        if update:
            card.get_style_context().add_class("update")
        card.pack_start(label("󰒓" if update else "󱂇", "setup-icon", xalign=0.5, ellipsize=False), False, False, 0)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        if update:
            texts.pack_start(label("Routing helper update available", "card-title"), False, False, 0)
            texts.pack_start(label("Your dotfiles ship a newer routing helper than the one installed. "
                                   "Updating asks for your password once.", "section-copy", wrap=True), False, False, 0)
        else:
            texts.pack_start(label("One-time setup", "card-title"), False, False, 0)
            texts.pack_start(label("Routing apps needs a small system helper that can change firewall and routing "
                                   "rules. You type your password once; after that, launching routed apps never asks again.",
                                   "section-copy", wrap=True), False, False, 0)
            steps = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            for number, text in (("1", "Install helper"), ("2", "Create a route"), ("3", "Launch the app")):
                step = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                step.pack_start(label(number, "step-num", xalign=0.5, ellipsize=False), False, False, 0)
                step.pack_start(label(text, "step", ellipsize=False), False, False, 0)
                steps.pack_start(step, False, False, 0)
            texts.pack_start(steps, False, False, 6)
        card.pack_start(texts, True, True, 0)
        button = css_button("Update helper" if update else "Enable app routing", "primary")
        button.set_valign(Gtk.Align.CENTER)
        button.connect("clicked", lambda *_: self.install_helper())
        card.pack_end(button, False, False, 0)
        return card

    def link_tile(self, device):
        iface = device["device"]
        info = self.details.get(iface, {})
        connected = device["state"] == "connected"
        tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for name in ("link-tile", f"link-{self.link_color(iface)}", "" if connected else "down"):
            if name:
                tile.get_style_context().add_class(name)
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top.pack_start(label(TYPE_ICONS.get(device["type"], "󰛳"), "link-icon", ellipsize=False), False, False, 0)
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        names.pack_start(label(iface, "card-title"), False, False, 0)
        conn = device["connection"] if device["connection"] not in ("--", "") else device["type"]
        names.pack_start(label(conn, "row-meta"), False, False, 0)
        top.pack_start(names, True, True, 0)
        reserved = self.reserved.get(iface, False)
        if not connected:
            top.pack_end(pill("DOWN", "bad"), False, False, 0)
        elif reserved:
            top.pack_end(pill("RESERVED", "warn"), False, False, 0)
        elif iface == self.route_default:
            top.pack_end(pill("DEFAULT", "on"), False, False, 0)
        elif not info.get("gateway"):
            top.pack_end(pill("NO GATEWAY", "warn"), False, False, 0)
        tile.pack_start(top, False, False, 0)
        address = ", ".join(a.split("/")[0] for a in info.get("ip4", [])) or "No address"
        tile.pack_start(label(f"{address}  →  {info.get('gateway') or 'no gateway'}", "kv-value"), False, False, 0)
        rate = label("↓ —   ↑ —", "link-rate")
        self.rate_labels[iface] = rate
        tile.pack_start(rate, False, False, 0)
        count = sum(1 for r in self.routes if r["iface"] == iface)
        foot = f"{count} app{'s' if count != 1 else ''} routed here" if count else "No apps routed here"
        if reserved:
            foot += "  •  nothing else uses this link"
        elif iface == self.route_default:
            foot += "  •  everything else uses this link"
        tile.pack_start(label(foot, "link-foot"), False, False, 0)
        if connected and iface in self.reserved:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.pack_start(label("Reserve for routed apps only", "link-foot"), True, True, 0)
            switch = Gtk.Switch()
            switch.set_active(reserved)
            switch.set_valign(Gtk.Align.CENTER)
            switch.set_tooltip_text("On: the system never sends ordinary traffic here, even as a backup. "
                                    "Only apps you route to this link use it.")
            switch.connect("state-set", lambda _s, state, i=iface: self.on_reserve(i, state))
            row.pack_end(switch, False, False, 0)
            tile.pack_start(row, False, False, 2)
        return tile

    def on_reserve(self, iface, reserve):
        conn = next((c for c in self.connections if c["active"] and c["device"] == iface), None)
        if not conn:
            self.status(f"{iface} has no active profile", "warn")
            return True
        others = [d for d, r in self.reserved.items() if d != iface and not r
                  and any(x["device"] == d and x["state"] == "connected" for x in self.devices)]
        if reserve and not others and not self.confirm(
            f"Reserve {iface}?",
            "No other connected link would be left for ordinary traffic, so everything except routed apps "
            "would go offline.",
            accept="Reserve anyway",
        ):
            return True
        value = "yes" if reserve else "no"

        def work():
            nmcli("connection", "modify", "uuid", conn["uuid"], "ipv4.never-default", value, "ipv6.never-default", value)
            nmcli("device", "reapply", iface, timeout=60)
            if load_routes() and helper_state() != "missing":
                sync_routes(load_routes())

        def done(_result, error):
            if error:
                self.status(f"Could not change {iface}: {error}", "bad")
            else:
                self.status(f"{iface} is reserved: only routed apps use it" if reserve
                            else f"{iface} can carry ordinary traffic again (as a backup to the default link)", "good")
            self.refresh()

        self.run_async(work, done, f"Updating {iface}…")
        return False

    def routes_empty(self):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.get_style_context().add_class("card")
        card.pack_start(label("󱂇", "empty-icon", xalign=0.5), False, False, 0)
        card.pack_start(label("No routed apps yet", "empty-title", xalign=0.5), False, False, 0)
        copy = label("Example: put your work Chrome account on one Ethernet link and your personal account on "
                     "another. Each one opens as its own window and uses only its link.", "empty-copy", xalign=0.5, wrap=True)
        copy.set_justify(Gtk.Justification.CENTER)
        copy.set_max_width_chars(70)
        card.pack_start(copy, False, False, 0)
        button = css_button("󰐕  Create your first route", "primary")
        button.set_halign(Gtk.Align.CENTER)
        button.connect("clicked", lambda *_: self.open_route_dialog())
        card.pack_start(button, False, False, 10)
        return card

    def route_status(self, route):
        slices = self.route_running.get(route["id"], set())
        if slices and route_slice(route["iface"]) not in slices:
            return "stale"
        if slices:
            return "running"
        if not link_is_up(route["iface"]):
            return "down"
        return "ready"

    def route_card(self, route):
        state = self.route_status(route)
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        card.get_style_context().add_class("route-card")
        if state in ("running", "stale"):
            card.get_style_context().add_class(state)

        card.pack_start(self.app_icon(route.get("icon"), "󰏗" if route.get("kind") == "browser" else "󰀻"), False, False, 0)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        texts.set_valign(Gtk.Align.CENTER)
        texts.pack_start(label(route["name"], "route-name"), False, False, 0)
        texts.pack_start(label(route.get("summary") or " ".join(route_command(route)), "route-meta"), False, False, 0)
        card.pack_start(texts, True, True, 0)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        controls.set_valign(Gtk.Align.CENTER)
        color = self.link_color(route["iface"])
        device = next((d for d in self.routable_links() if d["device"] == route["iface"]), {})
        chip = label(f"{TYPE_ICONS.get(device.get('type'), '󰈀')}  {route['iface']}", f"chip link-{color}", xalign=0.5, ellipsize=False)
        chip.set_valign(Gtk.Align.CENTER)
        chip.set_tooltip_text(f"Traffic goes through {route['iface']}")
        controls.pack_start(chip, False, False, 0)
        pills = {
            "running": ("RUNNING", "on", "Open in a routed window"),
            "stale": ("RESTART TO APPLY", "warn", "Still running on the old link"),
            "down": ("LINK DOWN", "bad", "Connect the link to launch"),
            "ready": ("READY", "off", ""),
        }
        text, kind, tip = pills[state]
        state_pill = pill(text, kind)
        if tip:
            state_pill.set_tooltip_text(tip)
        controls.pack_start(state_pill, False, False, 0)

        if state == "running":
            primary = css_button("Stop", "danger", tooltip="Close every window of this routed app")
            primary.connect("clicked", lambda *_: self.on_route_stop(route))
        elif state == "stale":
            primary = css_button("Restart", "primary", tooltip=f"Close and reopen on {route['iface']}")
            primary.connect("clicked", lambda *_: self.on_route_restart(route))
        else:
            primary = css_button("Launch", "primary", tooltip=f"Open {route['name']} through {route['iface']}")
            primary.set_sensitive(state != "down")
            primary.connect("clicked", lambda *_: self.on_route_launch(route))
        controls.pack_start(primary, False, False, 0)
        controls.pack_start(self.route_menu(route, state), False, False, 0)
        card.pack_end(controls, False, False, 0)
        return card

    def app_icon(self, icon_name, fallback):
        if icon_name:
            try:
                gicon = Gio.Icon.new_for_string(icon_name)
                image = Gtk.Image.new_from_gicon(gicon, Gtk.IconSize.DND)
                image.set_pixel_size(34)
                theme = Gtk.IconTheme.get_default()
                if os.path.isabs(icon_name) or theme.lookup_by_gicon(gicon, 34, 0):
                    image.set_valign(Gtk.Align.CENTER)
                    return image
            except GLib.Error:
                pass
        glyph = label(fallback, "app-glyph", xalign=0.5, ellipsize=False)
        glyph.set_valign(Gtk.Align.CENTER)
        return glyph

    def route_menu(self, route, state):
        button = Gtk.MenuButton()
        button.add(label("󰇙", xalign=0.5, ellipsize=False))
        button.get_style_context().add_class("action")
        button.get_style_context().add_class("icon-only")
        button.set_tooltip_text("More")
        popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_margin_start(6)
        box.set_margin_end(6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        items = [
            ("󰏫  Edit…", lambda: self.open_route_dialog(route), ""),
            ("󰖟  Test this link", lambda: self.verify_route(route), ""),
        ]
        if state in ("running", "stale"):
            items.append(("󰑐  Restart", lambda: self.on_route_restart(route), ""))
        if route.get("kind") == "browser" and route.get("data_dir"):
            items.append(("󰉋  Open profile folder", lambda: self.open_folder(route["data_dir"]), ""))
        items.append(("󰆴  Remove", lambda: self.on_route_remove(route), "danger"))
        for text, callback, extra in items:
            item = Gtk.Button(label=text)
            item.get_style_context().add_class("menu-item")
            if extra:
                item.get_style_context().add_class(extra)
            item.get_child().set_xalign(0.0)
            item.connect("clicked", lambda _b, cb=callback: (popover.popdown(), cb()))
            box.pack_start(item, False, False, 0)
        box.show_all()
        popover.add(box)
        button.set_popover(popover)
        return button

    # ---- routing: live rates ---------------------------------------------- #

    def on_rate_tick(self):
        if not self.window:
            return False
        if self.page == "routing":
            self.update_rates()
        return True

    def update_rates(self):
        now = time.monotonic()
        for iface, widget in self.rate_labels.items():
            rx, tx = link_counters(iface)
            previous = self.rate_samples.get(iface)
            self.rate_samples[iface] = (now, rx, tx)
            if not previous or now - previous[0] <= 0:
                continue
            span = now - previous[0]
            down, up = max(0, rx - previous[1]) / span, max(0, tx - previous[2]) / span
            widget.set_text(f"↓ {human_rate(down)}   ↑ {human_rate(up)}")

    # ---- routing: actions ------------------------------------------------- #

    def install_helper(self):
        script = os.path.join(ROUTE_BUNDLE, "install.sh")
        if not os.path.exists(script):
            self.status(f"Missing {script}: deploy the netroute folder first", "bad")
            return

        def work():
            result = subprocess.run(["pkexec", "/bin/sh", script], capture_output=True, text=True, timeout=300)
            if result.returncode in (126, 127):
                raise RouteError("Setup cancelled")
            if result.returncode != 0:
                raise RouteError((result.stderr or result.stdout).strip() or "Setup failed")
            # Re-apply rules for apps that are already running with the new helper.
            if load_routes():
                try:
                    sync_routes(load_routes())
                except RouteError:
                    pass
            return result.stdout.strip()

        def done(_result, error):
            if error:
                self.status(str(error), "bad" if "cancelled" not in str(error) else "warn")
            else:
                self.status("App routing is ready: create a route and launch it", "good")
            self.render_routing(force=True)

        self.run_async(work, done, "Waiting for your password…")

    def on_route_launch(self, route):
        def work():
            launch_route(route, load_routes())

        def done(_result, error):
            if error:
                self.status(str(error), "bad")
                self.render_routing(force=True)
                return
            self.status(f"Launching {route['name']} through {route['iface']}…", "good")
            GLib.timeout_add(1200, lambda: (self.render_routing(), False)[1])
            GLib.timeout_add(4500, lambda: (self.check_launch(route), False)[1])

        self.run_async(work, done, f"Preparing {route['iface']} for {route['name']}…")

    def check_launch(self, route):
        if not self.window:
            return
        self.render_routing()
        if route["id"] not in running_scopes():
            self.status(
                f"{route['name']} closed right away. If it was already open, close it and launch again from here "
                "(the window that was already open is not routed).",
                "warn",
            )

    def on_route_stop(self, route, then=None):
        def done(_result, error):
            if error:
                self.status(str(error), "bad")
            elif not then:
                self.status(f"Stopped {route['name']}", "good")
            GLib.timeout_add(600, lambda: (self.render_routing(), False)[1])
            if then and not error:
                GLib.timeout_add(1500, lambda: (then(), False)[1])

        self.run_async(lambda: stop_route(route), done, f"Closing {route['name']}…")

    def on_route_restart(self, route):
        current = next((r for r in load_routes() if r["id"] == route["id"]), route)
        self.on_route_stop(current, then=lambda: self.on_route_launch(current))

    def on_route_remove(self, route):
        extra = ""
        if route.get("kind") == "browser":
            extra = f"\n\nIts browser profile stays in {route['data_dir']}; delete that folder yourself if you no longer need it."
        if not self.confirm(f"Remove “{route['name']}”?",
                            "The route and its app-launcher entry are removed; if the app is running it is closed." + extra,
                            accept="Remove"):
            return

        def work():
            stop_route(route)
            routes = [r for r in load_routes() if r["id"] != route["id"]]
            save_routes(routes)
            remove_launcher(route["id"])
            if helper_state() != "missing":
                try:
                    sync_routes(routes)
                except RouteError:
                    pass

        self.run_async(work, lambda _r, error: self.after_route_change(error, f"Removed {route['name']}"), "Removing route…")

    def after_route_change(self, error, success):
        self.status(str(error), "bad") if error else self.status(success, "good")
        self.render_routing(force=True)

    def verify_route(self, route):
        iface = route["iface"]
        if self.route_helper == "missing":
            self.status("Enable app routing first", "warn")
            return

        def work():
            if not link_is_up(iface):
                raise RouteError(f"{iface} is down")
            start_slice(iface)
            sync_routes(load_routes())
            return exit_ip(iface), exit_ip(None)

        def done(result, error):
            if error:
                self.status(f"Test failed: {error}", "bad")
                return
            routed, system = result
            if not routed:
                self.status(f"{iface}: no internet through this link (check its gateway and cable)", "bad")
            elif iface == self.route_default or routed != system:
                self.status(f"{iface} works  •  apps routed here appear as {routed}  •  everything else as {system or '?'}", "good")
            else:
                self.status(f"{iface} works and reaches the internet as {routed}  •  your other links share the same public address", "good")

        self.run_async(work, done, f"Testing {iface}: asking api.ipify.org for the public address…")

    def open_folder(self, path):
        try:
            subprocess.Popen(["xdg-open", path], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as error:
            self.status(str(error), "bad")

    # ---- routing: create / edit dialog ------------------------------------ #

    def choice_button(self, icon, title, copy):
        button = Gtk.ToggleButton()
        button.get_style_context().add_class("choice")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box.pack_start(label(icon, "choice-icon", xalign=0.5, ellipsize=False), False, False, 0)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        texts.pack_start(label(title, "choice-title"), False, False, 0)
        texts.pack_start(label(copy, "choice-copy", wrap=True), False, False, 0)
        box.pack_start(texts, True, True, 0)
        button.add(box)
        return button

    def exclusive(self, buttons, on_change=None):
        """Make toggle buttons behave like radio cards."""
        def toggled(button):
            if getattr(self, "_exclusive_lock", False):
                return
            self._exclusive_lock = True
            for other in buttons:
                other.set_active(other is button)
            self._exclusive_lock = False
            if on_change:
                on_change(button)
        for button in buttons:
            button.connect("toggled", toggled)

    def open_route_dialog(self, route=None):
        editing = route is not None
        links = [d for d in self.routable_links()]
        if not links:
            self.status("No wired or wireless links to route through", "warn")
            return
        browsers = detect_browsers()

        dialog = Gtk.Dialog(transient_for=self.window, modal=True)
        dialog.set_title("Edit route" if editing else "New route")
        dialog.set_default_size(560, 640)
        area = dialog.get_content_area()
        area.set_spacing(10)
        for side in ("start", "end"):
            getattr(area, f"set_margin_{side}")(20)
        area.set_margin_top(18)
        area.set_margin_bottom(12)
        area.pack_start(label("Edit route" if editing else "Route an app through a link", "section-title"), False, False, 0)
        area.pack_start(label("The app opens in its own window and uses only the link you pick.", "section-copy"), False, False, 0)

        form = {"kind": route.get("kind") if editing else ("browser" if browsers else "app")}

        # -- step 1: what to route (new routes only)
        source_stack = Gtk.Stack()
        source_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        if not editing:
            area.pack_start(label("WHAT", "form-label"), False, False, 6)
            kinds = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            kinds.set_homogeneous(True)
            browser_choice = self.choice_button("󰊯", "Browser account", "A separate Chrome-style window with its own sign-in")
            app_choice = self.choice_button("󰀻", "Any app", "Pick an installed app or type a command")
            kinds.pack_start(browser_choice, True, True, 0)
            kinds.pack_start(app_choice, True, True, 0)
            area.pack_start(kinds, False, False, 0)
            area.pack_start(source_stack, False, False, 0)

            # browser form
            browser_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            browser_combo = Gtk.ComboBoxText()
            for index, browser in enumerate(browsers):
                browser_combo.append(str(index), browser["title"])
            profile_combo = Gtk.ComboBoxText()
            if browsers:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                row.pack_start(browser_combo, False, False, 0)
                row.pack_start(profile_combo, True, True, 0)
                browser_box.pack_start(label("BROWSER  •  START FROM", "form-label"), False, False, 0)
                browser_box.pack_start(row, False, False, 0)
                browser_hint = label("", "hint", wrap=True)
                browser_box.pack_start(browser_hint, False, False, 0)
            else:
                browser_box.pack_start(label("No Chrome, Chromium, Brave or Edge found. Use “Any app” instead.", "hint", wrap=True), False, False, 0)
            source_stack.add_named(browser_box, "browser")

            # app form
            app_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            search = Gtk.SearchEntry()
            search.set_placeholder_text("Search installed apps…")
            app_box.pack_start(search, False, False, 0)
            app_list = Gtk.ListBox()
            app_list.get_style_context().add_class("picker")
            apps = sorted((a for a in Gio.AppInfo.get_all() if a.should_show() and desktop_command(a)),
                          key=lambda a: a.get_display_name().lower())
            for app in apps:
                row = Gtk.ListBoxRow()
                row.app = app
                line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                icon = app.get_icon()
                image = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.LARGE_TOOLBAR) if icon else Gtk.Image()
                image.set_pixel_size(22)
                line.pack_start(image, False, False, 0)
                line.pack_start(label(app.get_display_name(), "kv-value"), True, True, 0)
                row.add(line)
                app_list.add(row)
            app_list.set_filter_func(
                lambda row: search.get_text().lower() in row.app.get_display_name().lower()
            )
            search.connect("search-changed", lambda *_: app_list.invalidate_filter())
            app_scroll = scrolled(app_list)
            app_scroll.set_min_content_height(170)
            app_box.pack_start(app_scroll, False, False, 0)
            command_entry = Gtk.Entry()
            command_entry.set_placeholder_text("…or a command, e.g.  firefox -P work --no-remote")
            app_box.pack_start(command_entry, False, False, 0)
            app_box.pack_start(label("Close the app first if it is already open: most apps hand a new launch to the "
                                     "window that is already running, and that window is not routed.", "hint", wrap=True),
                               False, False, 0)
            source_stack.add_named(app_box, "app")

        # -- name
        area.pack_start(label("NAME", "form-label"), False, False, 6)
        name_entry = Gtk.Entry()
        name_entry.set_placeholder_text("e.g.  Work Chrome")
        if editing:
            name_entry.set_text(route["name"])
        area.pack_start(name_entry, False, False, 0)
        name_touched = {"value": editing}
        name_entry.connect("changed", lambda *_: name_touched.update(value=bool(name_entry.get_text()) and name_entry.has_focus()) or None)

        def suggest_name(text):
            if not name_touched["value"]:
                name_entry.set_text(text)

        # -- link
        area.pack_start(label("THROUGH", "form-label"), False, False, 6)
        link_box = Gtk.FlowBox()
        link_box.set_selection_mode(Gtk.SelectionMode.NONE)
        link_box.set_homogeneous(True)
        link_box.set_max_children_per_line(2)
        link_box.set_column_spacing(8)
        link_box.set_row_spacing(8)
        link_buttons = []
        for device in links:
            info = self.details.get(device["device"], {})
            address = ", ".join(a.split("/")[0] for a in info.get("ip4", [])) or "not connected"
            extra = "  •  default" if device["device"] == self.route_default else ""
            button = self.choice_button(TYPE_ICONS.get(device["type"], "󰈀"), device["device"], f"{address}{extra}")
            button.iface = device["device"]
            link_buttons.append(button)
            link_box.add(button)
        self.exclusive(link_buttons)
        area.pack_start(link_box, False, False, 0)
        preferred = route["iface"] if editing else next(
            (d["device"] for d in links if d["state"] == "connected" and d["device"] != self.route_default),
            next((d["device"] for d in links if d["state"] == "connected"), links[0]["device"]),
        )
        for button in link_buttons:
            button.set_active(button.iface == preferred)

        # -- options
        launcher_check = Gtk.CheckButton(label="Show in the app launcher (Super+D)")
        launcher_check.set_active(route.get("launcher", True) if editing else True)
        area.pack_start(launcher_check, False, False, 4)
        launch_check = Gtk.CheckButton(label="Restart now on the new link" if editing else "Launch now")
        launch_check.set_active(not editing or route["id"] in self.route_running)
        area.pack_start(launch_check, False, False, 0)

        # -- wiring for new routes
        if not editing:
            def refresh_profiles(*_args):
                profile_combo.remove_all()
                browser = browsers[int(browser_combo.get_active_id() or 0)]
                for profile in browser_profiles(browser["config"]):
                    who = f" ({profile['email']})" if profile["email"] else ""
                    profile_combo.append(f"copy:{profile['dir']}", f"Copy of {profile['name']}{who}")
                profile_combo.append("fresh", "New empty profile (sign in once)")
                profile_combo.set_active(0)

            def profile_changed(*_args):
                active = profile_combo.get_active_id() or ""
                browser = browsers[int(browser_combo.get_active_id() or 0)]
                if active.startswith("copy:"):
                    profile = next((p for p in browser_profiles(browser["config"]) if p["dir"] == active[5:]), None)
                    nice = profile["name"] if profile else active[5:]
                    suggest_name(f"{browser['title']} · {nice}")
                    browser_hint.set_text("Copies that profile (bookmarks, logins, extensions) into a new separate "
                                          "window. Your original profile is not changed. Cache is skipped, so the copy is fast.")
                else:
                    suggest_name(f"{browser['title']} · routed")
                    browser_hint.set_text("Starts a clean profile; sign in once and it stays signed in.")

            def kind_changed(button):
                form["kind"] = "browser" if button is browser_choice else "app"
                source_stack.set_visible_child_name(form["kind"])
                if form["kind"] == "browser" and browsers:
                    profile_changed()

            def app_picked(_list, row):
                if row:
                    command_entry.set_text("")
                    suggest_name(row.app.get_display_name())

            if browsers:
                browser_combo.connect("changed", lambda *_: (refresh_profiles(), profile_changed()))
                profile_combo.connect("changed", profile_changed)
                browser_combo.set_active(0)
            app_list.connect("row-selected", app_picked)
            command_entry.connect("changed", lambda e: e.get_text() and app_list.unselect_all())
            self.exclusive([browser_choice, app_choice], kind_changed)
            (browser_choice if form["kind"] == "browser" else app_choice).set_active(True)
            source_stack.set_visible_child_name(form["kind"])

        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ok = dialog.add_button("Save" if editing else "Create route", Gtk.ResponseType.OK)
        ok.get_style_context().add_class("action")
        ok.get_style_context().add_class("primary")
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()

        while True:
            if dialog.run() != Gtk.ResponseType.OK:
                dialog.destroy()
                return
            iface = next((b.iface for b in link_buttons if b.get_active()), None)
            name = name_entry.get_text().strip()
            if not iface:
                self.status("Pick a link", "warn")
                continue
            if editing:
                spec = dict(route, name=name or route["name"], iface=iface, launcher=launcher_check.get_active())
                break
            spec = {"id": secrets.token_hex(4), "kind": form["kind"], "iface": iface,
                    "launcher": launcher_check.get_active()}
            if form["kind"] == "browser":
                if not browsers:
                    self.status("No supported browser installed", "warn")
                    continue
                browser = browsers[int(browser_combo.get_active_id() or 0)]
                source = profile_combo.get_active_id() or "fresh"
                spec.update(binary=browser["binary"], icon=browser["binary"],
                            data_dir=os.path.join(BROWSER_DATA_ROOT, spec["id"]),
                            source=source, config=browser["config"])
                spec["summary"] = f"{browser['title']}  •  " + (
                    profile_combo.get_active_text() if source != "fresh" else "fresh profile")
                spec["name"] = name or f"{browser['title']} · routed"
            else:
                row = app_list.get_selected_row()
                typed = command_entry.get_text().strip()
                if typed:
                    try:
                        command = shlex.split(typed)
                    except ValueError:
                        self.status("The command has unbalanced quotes", "warn")
                        continue
                    icon = os.path.basename(command[0]) if command else None
                    title = name or os.path.basename(command[0]) if command else name
                elif row:
                    command = desktop_command(row.app)
                    gicon = row.app.get_icon()
                    icon = gicon.to_string() if gicon else None
                    title = name or row.app.get_display_name()
                else:
                    self.status("Pick an app or type a command", "warn")
                    continue
                if not command or not shutil.which(command[0]):
                    self.status(f"Command not found: {command[0] if command else ''}", "warn")
                    continue
                spec.update(command=command, icon=icon, name=title, summary=" ".join(command))
            break

        launch = launch_check.get_active() and (not editing or spec["iface"] != route["iface"])
        dialog.destroy()
        self.save_route(spec, editing, launch)

    def save_route(self, spec, editing, launch):
        was_running = spec["id"] in self.route_running
        # Chromium-based browsers keep a SingletonLock link in the data folder while open.
        chrome_open = (
            spec.get("kind") == "browser" and not editing and spec.get("source", "fresh").startswith("copy:")
            and os.path.lexists(os.path.join(spec["config"], "SingletonLock"))
        )
        if chrome_open and not self.confirm(
            "The browser is open",
            "Copying a profile while the browser uses it can miss the last few minutes of changes. "
            "Close the browser first for a perfect copy, or copy anyway.",
            accept="Copy anyway",
        ):
            return

        def work():
            if spec.get("kind") == "browser" and not editing:
                source = spec.get("source", "fresh")
                if source.startswith("copy:"):
                    copy_browser_profile(spec["config"], source[5:], spec["data_dir"])
                else:
                    os.makedirs(spec["data_dir"], exist_ok=True)
            routes = load_routes()
            routes = [spec if r["id"] == spec["id"] else r for r in routes]
            if not editing:
                routes.append(spec)
            save_routes(routes)
            if spec.get("launcher"):
                write_launcher(spec)
            else:
                remove_launcher(spec["id"])
            return routes

        def done(routes, error):
            if error:
                self.status(f"Could not save route: {error}", "bad")
                return
            self.status(f"Saved {spec['name']} → {spec['iface']}", "good")
            self.render_routing(force=True)
            if self.route_helper == "missing":
                self.status("Route saved. Enable app routing (one password prompt) to launch it.", "warn")
                return
            if launch and editing and was_running:
                self.on_route_restart(spec)
            elif launch and not was_running:
                self.on_route_launch(spec)

        message = "Copying browser profile (cache is skipped)…" if spec.get("source", "").startswith("copy:") and not editing else "Saving route…"
        self.run_async(work, done, message)

    # ---- dialogs ---------------------------------------------------------- #

    def form_dialog(self, title, copy, fields, accept):
        dialog = Gtk.Dialog(transient_for=self.window, modal=True)
        dialog.set_title(title)
        dialog.set_default_size(420, -1)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ok = dialog.add_button(accept, Gtk.ResponseType.OK)
        ok.get_style_context().add_class("action")
        ok.get_style_context().add_class("primary")
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_spacing(8)
        box.set_margin_start(18)
        box.set_margin_end(18)
        box.set_margin_top(16)
        box.set_margin_bottom(10)
        box.pack_start(label(title, "section-title"), False, False, 0)
        box.pack_start(label(copy, "section-copy", wrap=True), False, False, 4)
        entries = []
        for name, secret in fields:
            box.pack_start(label(name.upper(), "form-label"), False, False, 0)
            entry = Gtk.Entry()
            entry.set_activates_default(True)
            if secret:
                entry.set_visibility(False)
                entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "view-reveal-symbolic")
                entry.connect("icon-press", lambda e, *_: e.set_visibility(not e.get_visibility()))
            box.pack_start(entry, False, False, 0)
            entries.append(entry)
        dialog.show_all()
        return dialog, entries

    def ask_password(self, ssid, security, retry=False):
        copy = f"{security} network." + (" The previous password did not work." if retry else "")
        dialog, entries = self.form_dialog(f"Connect to “{ssid}”", copy, [("Password", True)], "Connect")
        response = dialog.run()
        password = entries[0].get_text()
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            self.status("Connection cancelled")
            return None
        return password

    def confirm(self, title, copy, accept="Forget"):
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text=title,
        )
        dialog.format_secondary_text(copy)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button(accept, Gtk.ResponseType.ACCEPT)
        response = dialog.run()
        dialog.destroy()
        return response == Gtk.ResponseType.ACCEPT


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--adopt":
        sys.exit(adopt_processes(sys.argv[2], int(sys.argv[3])))
    if len(sys.argv) == 3 and sys.argv[1] == "--launch":
        sys.exit(cli_launch(sys.argv[2]))
    sys.exit(NetworkCenter().run(sys.argv))
