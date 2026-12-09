"""Local, owner-gated DeviceProbe smoke service."""
import argparse
import hmac
import http.client
import json
import os
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP = "kr.valueconnect.deviceprobe"
ELEMENT = "element-6066-11e4-a52e-4f735466cecf"


class Rejected(Exception):
    def __init__(self, code, reason):
        self.code = code
        super().__init__(reason)


def attached(device, udid):
    try:
        if device == "android":
            listing = subprocess.check_output(["adb", "devices", "-l"], timeout=5, text=True)
            return any(parts[:2] == [udid, "device"] and any(x.startswith("usb:") for x in parts[2:])
                       for parts in map(str.split, listing.splitlines()))
        listing = subprocess.check_output(["system_profiler", "SPUSBDataType", "-json"],
                                          timeout=15, text=True)
        def contains(node):
            if isinstance(node, list):
                return any(map(contains, node))
            if isinstance(node, dict):
                serial = node.get("serial_num", "")
                return (serial.lower().replace("-", "") == udid.lower().replace("-", "")
                        or contains(node.get("_items", [])))
            return False
        return contains(json.loads(listing)["SPUSBDataType"])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return False


def command(port, method, path, data=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    try:
        conn.request(method, path, None if data is None else json.dumps(data),
                     {"Content-Type": "application/json"})
        res = conn.getresponse()
        if res.status != 200:
            raise RuntimeError("driver error")
        return json.loads(res.read(65536))["value"]
    finally:
        conn.close()


def run_probe(device, config, guard):
    ios = device == "ipad"
    if not attached(device, config["udid"]):
        raise RuntimeError("USB unverified")
    port = 4723 if ios else 4725
    caps = {"platformName": "iOS" if ios else "Android", "appium:udid": config["udid"],
            "appium:automationName": "XCUITest" if ios else "UiAutomator2", "appium:noReset": True}
    if ios:
        caps.update({"appium:bundleId": APP, "appium:wdaLocalPort": 8100,
                     "appium:disableAutomaticScreenshots": True})
        if config.get("team"):
            caps["appium:xcodeOrgId"] = config["team"]
            caps["appium:xcodeSigningId"] = "Apple Development"
    else:
        caps.update({"appium:appPackage": APP, "appium:appActivity": ".MainActivity",
                     "appium:systemPort": 8200, "appium:skipUnlock": True,
                     "appium:skipLogcatCapture": True})
    guard()
    sid = command(port, "POST", "/session", {"capabilities": {"alwaysMatch": caps}})["sessionId"]
    if not re.fullmatch(r"[\w-]+", sid):
        raise RuntimeError("invalid session")
    base = "/session/" + sid

    def call(method, path, data=None):
        guard()
        return command(port, method, base + path, data)

    def foreground():
        script = "mobile: activeAppInfo" if ios else "mobile: getCurrentPackage"
        result = call("POST", "/execute/sync", {"script": script, "args": []})
        if (result["bundleId"] if ios else result) != APP:
            raise RuntimeError("handoff lost")

    def element(name):
        foreground()
        eid = call("POST", "/element", {"using": "accessibility id", "value": name})[ELEMENT]
        if not re.fullmatch(r"[\w-]+", eid):
            raise RuntimeError("invalid element")
        return "/element/" + eid

    def count():
        path = element("counter")
        foreground()
        return int(call("GET", path + ("/attribute/value" if ios else "/text")))

    try:
        before = count()
        button = element("increment")
        foreground()
        call("POST", button + "/click", {})
        if count() != before + 1:
            raise RuntimeError("counter mismatch")
    finally:
        command(port, "DELETE", base)


class Control:
    def __init__(self, config, runner=run_probe):
        if set(config) != {"ipad", "android"}:
            raise ValueError("configure ipad and android")
        for item in config.values():
            if type(item["test_enabled"]) is not bool or not re.fullmatch(r"[A-Za-z0-9-]{1,128}", item["udid"]):
                raise ValueError("invalid device configuration")
        self.config = config
        self.runner = runner
        self.lock = threading.Lock()
        self.seen = set()
        self.states = {k: {"mode": "MANUAL", "busy": False, "test_enabled": v["test_enabled"]}
                       for k, v in config.items()}

    def status(self):
        with self.lock:
            return {k: dict(v) for k, v in self.states.items()}

    def mode(self, device, mode, checked):
        with self.lock:
            s = self.states[device]
            if mode not in ("TEST", "HALTED", "MANUAL") or checked is not True:
                raise Rejected(400, "invalid handoff")
            if mode != "HALTED" and s["busy"]:
                raise Rejected(409, "busy")
            if mode == "TEST" and (s["mode"] == "HALTED" or not s["test_enabled"]):
                raise Rejected(409, "test unavailable")
            s["mode"] = mode

    def probe(self, device, rid):
        if not isinstance(rid, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", rid):
            raise Rejected(400, "invalid request id")
        with self.lock:
            s = self.states[device]
            if s["busy"] or s["mode"] != "TEST" or rid in self.seen:
                raise Rejected(409, "probe refused")
            self.seen.add(rid)
            s["busy"] = True

        def guard():
            if self.status()[device]["mode"] != "TEST":
                raise RuntimeError("halted")
        try:
            self.runner(device, self.config[device], guard)
            guard()
        except Exception:
            with self.lock:
                s["mode"] = "HALTED"
            raise Rejected(409, "halted; inspect device and driver session") from None
        finally:
            with self.lock:
                s["busy"] = False


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def handle_api(self):
        try:
            routes = {("GET", "/v1/devices"): "agent", ("POST", "/v1/mode"): "owner",
                      ("POST", "/v1/probe"): "agent"}
            role = routes.get((self.command, self.path))
            if not role:
                raise Rejected(404, "unknown route")
            auth = self.headers.get("Authorization", "")
            if not hmac.compare_digest(auth.encode(), self.server.tokens[role]):
                raise Rejected(403, "forbidden")
            control = self.server.control
            if self.command == "GET":
                result = control.status()
                for device, state in result.items():
                    state["usb_listed"] = attached(device, control.config[device]["udid"])
            else:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 or self.headers.get_content_type() != "application/json":
                    raise Rejected(400, "invalid body")
                body = json.loads(self.rfile.read(length))
                fields = {"device", "mode", "checked"} if role == "owner" else {"device", "request_id"}
                if not isinstance(body, dict) or set(body) != fields or body["device"] not in ("ipad", "android"):
                    raise Rejected(400, "invalid fields")
                if role == "owner":
                    control.mode(**body)
                else:
                    control.probe(body["device"], body["request_id"])
                result = {"ok": True}
            code = 200
        except Rejected as exc:
            code, result = exc.code, {"error": str(exc)}
        except (ValueError, RecursionError, TimeoutError):
            code, result = 400, {"error": "invalid request"}
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())

    do_GET = do_POST = handle_api


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    with open(args.config) as f:
        control = Control(json.load(f))
    tokens = {r: os.environ["VC_" + r.upper() + "_TOKEN"] for r in ("owner", "agent")}
    if len(set(tokens.values())) != 2 or any(not re.fullmatch(r"[\w-]{32,128}", t, re.ASCII) for t in tokens.values()):
        parser.error("set distinct random owner and agent tokens")
    with ThreadingHTTPServer(("127.0.0.1", 8765), Handler) as server:
        server.tokens = {r: ("Bearer " + t).encode() for r, t in tokens.items()}
        server.control = control
        server.serve_forever()
