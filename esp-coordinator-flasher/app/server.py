#!/usr/bin/env python3
"""Ingress web UI for the ESP32-C6 Zigbee coordinator, running as an HA app.

A port of the macOS app's Flasher and FlashWindow. The feature is the same
one: every serial operation is bracketed by stopping the ESP2ZigBee app and
starting it again, because ESP2ZigBee holds the port open while it runs. One
operation at a time, under a non-blocking lock - a second one is refused and
reported, never queued behind a four-minute flash.

stdlib only, apart from esptool itself.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
OPTIONS = Path(os.environ.get("FLASHER_OPTIONS", "/data/options.json"))
UPLOAD_DIR = Path(os.environ.get("FLASHER_UPLOAD_DIR", "/data/upload"))
LISTEN_PORT = int(os.environ.get("FLASHER_PORT", "8099"))
# Ingress is the only way in: HA proxies from this address and authenticates
# the user before it does. FLASHER_ALLOW_ANY exists for running off-box.
INGRESS_PEER = "172.30.32.2"
ALLOW_ANY = os.environ.get("FLASHER_ALLOW_ANY") == "1"

CHIP = "esp32c6"
BAUD = "460800"
MAX_IMAGE = 16 * 1024 * 1024
ESP_IMAGE_MAGIC = 0xE9

TARGETS = {
    "app": {
        "offset": "0x20000",
        "title": "App only",
        "blurb": "Writes ota_0 at 0x20000. NVS and zb_storage are untouched, so the "
                 "Zigbee network, its key and the paired devices all survive. This is "
                 "how you update firmware on a live network.",
    },
    "full": {
        "offset": "0x0",
        "title": "Full flash",
        "blurb": "Writes from 0x0, erasing NVS and zb_storage - the Zigbee network "
                 "itself. Paired devices are orphaned unless ESP2ZigBee restores a "
                 "recent NVRAM snapshot, and a stale one is rejected on replay protection.",
    },
}


class OpError(Exception):
    """A failure worth showing the user verbatim."""


# --------------------------------------------------------------------------
# options


def option(key: str, default: str = "") -> str:
    """Apply defaults to omitted options only. Never guess from a broken file."""
    try:
        settings = json.loads(OPTIONS.read_text(encoding="utf-8"))
        if not isinstance(settings, dict):
            raise ValueError
    except (OSError, ValueError):
        raise OpError("Cannot read Flasher settings. Save the Configuration tab and restart the Flasher.") from None
    value = settings.get(key, default)
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise OpError(f"Set {key} in the Flasher Configuration tab")
    return value.strip()


def serial_port() -> str:
    port = option("serial_port")
    if not port.startswith("/dev/"):
        raise OpError("Select a local USB device for serial_port. TCP bridges are unsupported.")
    if not os.path.exists(port):
        raise OpError(f"{port} does not exist - is the coordinator plugged in?")
    return port


def backup_dir() -> Path:
    folder = Path(option("backup_dir", "/share/esp-coordinator"))
    if not folder.is_absolute():
        raise OpError("Set backup_dir to an absolute path such as /share/esp-coordinator")
    return folder


# --------------------------------------------------------------------------
# Supervisor API


def supervisor(method: str, path: str, timeout: float = 30) -> dict:
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise OpError("no SUPERVISOR_TOKEN - not running under the Home Assistant Supervisor")
    req = urllib.request.Request(
        "http://supervisor" + path,
        method=method,
        data=b"" if method == "POST" else None,
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise OpError(f"Supervisor {method} {path}: HTTP {e.code}. Check the Supervisor log.") from None
    except (OSError, HTTPException):
        raise OpError(f"Supervisor {method} {path}: connection failed or timed out") from None
    except ValueError:
        raise OpError(f"Supervisor {method} {path}: unreadable response") from None
    if not isinstance(body, dict) or body.get("result", "ok") != "ok":
        raise OpError(f"Supervisor {method} {path} failed. Check the Supervisor log.")
    if method == "POST":
        return {}  # Only the result is used for start and stop requests.
    if body.get("data") is not None and not isinstance(body["data"], dict):
        raise OpError(f"Supervisor {method} {path}: unexpected response")
    return body.get("data") or {}


def stack_slug() -> str:
    want = option("stack_app", "auto")
    if want != "auto":
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", want):
            raise OpError("Set stack_app to auto or the full app ID from Home Assistant")
        return want
    data = supervisor("GET", "/addons")
    apps = data.get("addons") or data.get("apps") or []
    if not isinstance(apps, list) or not all(
        isinstance(app, dict) and isinstance(app.get("slug"), str) for app in apps
    ):
        raise OpError("Cannot identify ESP2ZigBee from the Supervisor app list. Check the Supervisor log.")
    hits = sorted(a["slug"] for a in apps if a.get("slug", "").endswith("zigbee2mqtt_esp32"))
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise OpError("no ESP2ZigBee app installed - set stack_app to its slug")
    raise OpError(f"several ESP2ZigBee apps installed ({', '.join(hits)}) - set stack_app")


def stack_state(slug: str) -> str:
    return supervisor("GET", f"/addons/{slug}/info").get("state", "unknown")


# --------------------------------------------------------------------------
# esptool output parsing (same rules as Flasher.swift)

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*%")


def percentage(line: str) -> float | None:
    """v5 draws `[====>  ]  37.5% 24576/65536 bytes`, v4 `(12 %)`: take the last N%."""
    hits = PERCENT.findall(line)
    if not hits:
        return None
    v = float(hits[-1])
    return v / 100 if 0 <= v <= 100 else None


def parse_chip(line: str, info: dict) -> None:
    """Prefix matching: a `contains` check for "MAC:" also fires on "BASE MAC:"."""
    t = line.strip()

    def value(label: str) -> str | None:
        if not t.startswith(label):
            return None
        return t[len(label):].strip() or None

    if v := value("Chip type:"):            # esptool v5
        info["chip"] = v
    if v := value("Chip is"):               # esptool v4
        info["chip"] = v
    if v := value("Features:"):
        info["features"] = v
    # BASE MAC is the EUI-64 the coordinator's IEEE address derives from.
    if v := value("BASE MAC:"):
        info["mac"] = v
    if (v := value("MAC:")) and "mac" not in info:
        info["mac"] = v
    if v := value("Detected flash size:"):
        info["flash_size"] = v
    if v := value("Flash size:"):
        info["flash_size"] = v


# --------------------------------------------------------------------------
# state


class State:
    def __init__(self) -> None:
        self.mu = threading.Lock()
        self.holder: str | None = None       # the stack lock
        self.phase = ""
        self.result: dict | None = None
        self.restart_failed = False
        self.progress: float | None = None
        self.log: deque[str] = deque(maxlen=500)
        self.chip: dict = {}
        self.upload: dict | None = None
        self.last_backup: str | None = None
        self._stack_cache: tuple[float, dict] = (0.0, {})

    # The lock: non-blocking, held for the whole stop -> work -> start bracket.
    def acquire(self, name: str) -> None:
        with self.mu:
            if self.holder:
                raise OpError(f"{self.holder} is already running")
            self.holder = name
            self.phase = name
            self.result = None
            self.restart_failed = False
            self.progress = None
            self.log.clear()

    def release(self, ok: bool, message: str) -> None:
        with self.mu:
            self.holder = None
            self.phase = ""
            self.result = {"ok": ok, "message": message, "restart_failed": self.restart_failed}
            if ok and self.progress is not None:
                self.progress = 1.0
        self._stack_cache = (0.0, {})

    def line(self, s: str) -> None:
        s = ANSI.sub("", s).rstrip()
        if s:
            with self.mu:
                self.log.append(s)
            print(f"[flasher] {s}", flush=True)

    def set_phase(self, s: str, progress: float | None = None) -> None:
        with self.mu:
            self.phase = s
            self.progress = progress
        self.line(f"-- {s}")

    def set_progress(self, p: float) -> None:
        with self.mu:
            self.progress = p

    def stack(self) -> dict:
        at, cached = self._stack_cache
        if time.monotonic() - at < 3:
            return cached
        try:
            slug = stack_slug()
            info = {"slug": slug, "state": stack_state(slug)}
        except OpError as e:
            info = {"error": str(e)}
        self._stack_cache = (time.monotonic(), info)
        return info

    def snapshot(self) -> dict:
        try:
            port, port_error = serial_port(), None
        except OpError as e:
            port, port_error = None, str(e)
        with self.mu:
            snap = {
                "holder": self.holder,
                "phase": self.phase,
                "result": self.result,
                "progress": self.progress,
                "log": list(self.log),
                "chip": self.chip,
                "upload": self.upload,
                "last_backup": self.last_backup,
            }
        snap["serial_port"] = port
        snap["serial_error"] = port_error
        snap["stack"] = self.stack()
        snap["targets"] = TARGETS
        return snap


STATE = State()


# --------------------------------------------------------------------------
# operations


def run_esptool(args: list[str], timeout: float, on_line=None) -> int:
    cmd = [sys.executable, "-m", "esptool", "--chip", CHIP, *args]
    STATE.line("$ esptool " + " ".join(["--chip", CHIP, *args]))
    env = dict(os.environ, PYTHONUNBUFFERED="1", NO_COLOR="1", TERM="dumb")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0, env=env)
    killer = threading.Timer(timeout, proc.kill)
    killer.start()
    buf = b""
    try:
        while chunk := proc.stdout.read(512):
            buf += chunk
            # Progress is redrawn with \r, so both separators end a line.
            *lines, buf = re.split(rb"[\r\n]", buf)
            for raw in lines:
                line = raw.decode("utf-8", "replace")
                if (p := percentage(line)) is not None:
                    STATE.set_progress(p)
                    continue  # don't flood the log with bar redraws
                STATE.line(line)
                if on_line:
                    on_line(line)
        if buf:
            STATE.line(buf.decode("utf-8", "replace"))
        return proc.wait()
    finally:
        killer.cancel()


def with_stack_stopped(body):
    """Attempt to restore a previously running app even if body raised.
    Preserve the serial result separately so users don't repeat a successful
    operation just because the restart request failed."""
    port = serial_port()
    slug = stack_slug()
    was = stack_state(slug)
    STATE.line(f"ESP2ZigBee app {slug} is {was}")

    if was not in ("started", "stopped"):
        raise OpError(f"Cannot confirm serial access while ESP2ZigBee is {was}")
    if was == "started":
        # Stopping blocks while ESP2ZigBee writes coordinator_backup.json from NVRAM.
        STATE.set_phase("Stopping ESP2ZigBee…")
        supervisor("POST", f"/addons/{slug}/stop", timeout=330)
        now = stack_state(slug)
        if now != "stopped":
            raise OpError("ESP2ZigBee did not stop")
        STATE.line(f"ESP2ZigBee is {now}")
        time.sleep(1.5)  # the port can linger for a moment

    try:
        return body(port)
    finally:
        if was == "started":
            STATE.set_phase("Starting ESP2ZigBee…")
            try:
                supervisor("POST", f"/addons/{slug}/start", timeout=330)
                STATE.line("ESP2ZigBee started")
            except OpError as e:
                with STATE.mu:
                    STATE.restart_failed = True
                STATE.line(f"WARNING: could not confirm the ESP2ZigBee restart: {e}")
        else:
            STATE.line("ESP2ZigBee was not running, so it was left stopped")


def identify(port: str) -> str:
    info: dict = {}
    STATE.set_phase("Reading chip ID…")
    code = run_esptool(["--port", port, "chip-id"], 90, lambda l: parse_chip(l, info))
    if code != 0:
        raise OpError(f"chip-id failed (exit {code})")
    # chip-id does not report flash size; flash-id does.
    STATE.set_phase("Reading flash ID…")
    run_esptool(["--port", port, "flash-id"], 90, lambda l: parse_chip(l, info))
    with STATE.mu:
        STATE.chip = info
    return " · ".join(filter(None, [info.get("chip"),
                                    info.get("mac") and f"MAC {info['mac']}",
                                    info.get("flash_size") and f"flash {info['flash_size']}"]))


def backup(port: str) -> str:
    """The whole flash, NVS and zb_storage included - what makes a write reversible."""
    folder = backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"coordinator-{datetime.now():%Y%m%d-%H%M%S}.bin"
    STATE.set_phase("Backing up flash…", 0.0)
    code = run_esptool(["--port", port, "--baud", BAUD, "read-flash", "0x0", "ALL", str(path)], 900)
    if code != 0:
        path.unlink(missing_ok=True)
        raise OpError(f"read-flash failed (exit {code})")
    with STATE.mu:
        STATE.last_backup = path.name
    STATE.line(f"backup saved to {path}")
    return f"Saved {path.name} · {path.stat().st_size // 1_048_576} MB"


def write(port: str, image: Path, offset: str) -> None:
    STATE.set_phase("Writing firmware…", 0.0)
    code = run_esptool(["--port", port, "--baud", BAUD, "write-flash", offset, str(image)], 900)
    if code != 0:
        raise OpError(f"write-flash failed (exit {code})")


def start_op(name: str, work) -> None:
    """Take the lock now (so the HTTP caller hears "busy" synchronously), then
    run the work on a thread."""
    STATE.acquire(name)

    def run():
        try:
            message = work()
            STATE.release(True, message or "Done")
        except OpError as e:
            STATE.line(f"ERROR: {e}")
            STATE.release(False, str(e))
        except Exception as e:  # noqa: BLE001 - surface anything, never wedge the lock
            STATE.line(f"ERROR: {type(e).__name__}: {e}")
            STATE.release(False, f"{type(e).__name__}: {e}")

    threading.Thread(target=run, name=name, daemon=True).start()


def op_identify() -> None:
    start_op("Identify", lambda: with_stack_stopped(identify))


def op_backup() -> None:
    backup_dir()  # Validate the setting before interrupting Zigbee service.
    start_op("Backup", lambda: with_stack_stopped(backup))


def op_flash(target: str, backup_first: bool, confirm_full: bool) -> None:
    if target not in TARGETS:
        raise OpError(f"unknown target {target!r}")
    with STATE.mu:
        upload = STATE.upload
    if not upload:
        raise OpError("upload a firmware image first")
    image = UPLOAD_DIR / upload["name"]
    if not image.exists():
        raise OpError("the uploaded image is gone - upload it again")
    if target == "full" and not confirm_full:
        raise OpError("a full flash erases the Zigbee network - confirm it first")
    if backup_first:
        backup_dir()
    offset = TARGETS[target]["offset"]

    def work():
        def body(port):
            if backup_first:
                backup(port)
            write(port, image, offset)
        with_stack_stopped(body)
        return f"Flashed {image.name} at {offset}"

    start_op("Flashing", work)


def store_upload(name: str, data: bytes) -> dict:
    name = Path(name).name
    if not re.fullmatch(r"[\w.\-]{1,120}", name) or not name.endswith(".bin"):
        raise OpError("expected a .bin file with a plain name")
    if not data or data[0] != ESP_IMAGE_MAGIC:
        raise OpError("not an ESP firmware image (first byte is not 0xE9)")
    with STATE.mu:
        if STATE.holder:
            raise OpError(f"{STATE.holder} is already running")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    for old in UPLOAD_DIR.glob("*.bin"):
        old.unlink()
    (UPLOAD_DIR / name).write_bytes(data)
    info = {"name": name, "size": len(data), "looks_factory": "factory" in name.lower()}
    with STATE.mu:
        STATE.upload = info
    return info


def list_backups() -> list[dict]:
    folder = backup_dir()
    if not folder.is_dir():
        return []
    files = sorted(folder.glob("*.bin"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"name": p.name, "size": p.stat().st_size,
             "time": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")}
            for p in files]


def restore_upload_state() -> None:
    """The upload survives an app restart in /data; so should the UI's view of it."""
    files = sorted(UPLOAD_DIR.glob("*.bin")) if UPLOAD_DIR.is_dir() else []
    if files:
        p = files[0]
        STATE.upload = {"name": p.name, "size": p.stat().st_size,
                        "looks_factory": "factory" in p.name.lower()}


# --------------------------------------------------------------------------
# HTTP


class Handler(BaseHTTPRequestHandler):
    server_version = "esp-coordinator-flasher"

    def log_message(self, fmt, *args):  # keep the app log for operations
        pass

    def _allowed(self) -> bool:
        if ALLOW_ANY or self.client_address[0] == INGRESS_PEER:
            return True
        self.send_error(403)
        return False

    def _json(self, code: int, obj) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self, limit: int) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise OpError(f"request too large ({n} bytes, limit {limit})")
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        if not self._allowed():
            return
        try:
            self._get(urlparse(self.path).path)
        except OpError as e:
            self._json(409, {"error": str(e)})

    def _get(self, path: str):
        if path in ("/", "/index.html"):
            body = (HERE / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/status":
            self._json(200, STATE.snapshot())
        elif path == "/api/backups":
            self._json(200, list_backups())
        elif m := re.fullmatch(r"/backups/([\w.\-]+\.bin)", path):
            f = backup_dir() / m.group(1)
            if not f.is_file():
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{f.name}"')
            self.send_header("Content-Length", str(f.stat().st_size))
            self.end_headers()
            with f.open("rb") as fh:
                while chunk := fh.read(65536):
                    self.wfile.write(chunk)
        else:
            self.send_error(404)

    def do_POST(self):
        if not self._allowed():
            return
        url = urlparse(self.path)
        try:
            if url.path == "/api/upload":
                name = (parse_qs(url.query).get("name") or [""])[0]
                self._json(200, store_upload(name, self._body(MAX_IMAGE)))
                return
            req = json.loads(self._body(64 * 1024) or b"{}")
            if url.path == "/api/identify":
                op_identify()
            elif url.path == "/api/backup":
                op_backup()
            elif url.path == "/api/flash":
                op_flash(str(req.get("target")), bool(req.get("backup_first", True)),
                         bool(req.get("confirm_full")))
            else:
                self.send_error(404)
                return
            self._json(202, {"ok": True})
        except OpError as e:
            self._json(409, {"ok": False, "error": str(e)})
        except ValueError as e:
            self._json(400, {"ok": False, "error": f"bad request: {e}"})


def adopt_ha_timezone() -> None:
    """Backup file names carry a timestamp; make it HA's local time, not UTC."""
    try:
        tz = supervisor("GET", "/info", timeout=5).get("timezone")
    except OpError:
        return
    if isinstance(tz, str) and tz:
        os.environ["TZ"] = tz
        time.tzset()


def main() -> None:
    adopt_ha_timezone()
    restore_upload_state()
    server = ThreadingHTTPServer(("0.0.0.0", LISTEN_PORT), Handler)
    print(f"[flasher] listening on :{LISTEN_PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
