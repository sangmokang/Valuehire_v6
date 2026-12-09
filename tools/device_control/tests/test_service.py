import unittest
from unittest.mock import Mock
from service import Control, Rejected


class ControlTest(unittest.TestCase):
    def setUp(self):
        self.run_probe = Mock()
        self.control = Control({k: {"udid": k, "test_enabled": True}
                                for k in ("android", "ipad")}, self.run_probe)

    def test_interlocks(self):
        c = self.control
        with self.assertRaises(Rejected):
            c.probe("android", "a")
        c.mode("android", "TEST", True)
        c.probe("android", "a")
        with self.assertRaises(Rejected):
            c.probe("android", "a")
        self.run_probe.side_effect = TimeoutError
        with self.assertRaises(Rejected):
            c.probe("android", "b")
        self.assertEqual(c.status()["android"]["mode"], "HALTED")
        self.assertEqual(c.status()["ipad"]["mode"], "MANUAL")
        with self.assertRaises(Rejected):
            c.mode("android", "TEST", True)
        c.mode("android", "MANUAL", True)

    def test_parallel_halt(self):
        c = self.control
        for d in ("ipad", "android"):
            c.mode(d, "TEST", True)
        def during(device, config, guard):
            if device == "ipad":
                return
            with self.assertRaises(Rejected):
                c.probe(device, "concurrent")
            with self.assertRaises(Rejected):
                c.mode(device, "MANUAL", True)
            c.probe("ipad", "parallel")
            c.mode(device, "HALTED", True)
            guard()
        self.run_probe.side_effect = during
        with self.assertRaises(Rejected):
            c.probe("android", "active")
        self.assertEqual(c.status()["ipad"]["mode"], "TEST")

    def test_http_roles(self):
        import http.client
        import json
        import threading
        from http.server import ThreadingHTTPServer
        from service import Handler
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.control = self.control
            server.tokens = {"owner": b"Bearer owner", "agent": b"Bearer agent"}
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                def post(role, mode):
                    conn = http.client.HTTPConnection(*server.server_address)
                    try:
                        conn.request("POST", "/v1/mode", json.dumps(dict(device="ipad", mode=mode, checked=True)),
                                     {"Authorization": "Bearer " + role, "Content-Type": "application/json"})
                        return conn.getresponse().status
                    finally:
                        conn.close()
                self.assertEqual(post("agent", "TEST"), 403)
                self.assertEqual(post("owner", "other"), 400)
                self.assertEqual(post("owner", "TEST"), 200)
            finally:
                server.shutdown()
                worker.join()

    def test_driver_protocol(self):
        from unittest.mock import patch
        from service import APP, ELEMENT, run_probe
        for device in ("ipad", "android"):
            for interrupted in (False, True):
                count = 0
                checks = 0
                def driver(port, method, path, data=None):
                    nonlocal count, checks
                    self.assertEqual(port, 4723 if device == "ipad" else 4725)
                    if path == "/session":
                        self.assertEqual(data["capabilities"]["alwaysMatch"]["appium:udid"], device)
                        return {"sessionId": "sid"}
                    if path.endswith("/execute/sync"):
                        checks += 1
                        pkg = "elsewhere" if interrupted and checks == 4 else APP
                        return {"bundleId": pkg} if device == "ipad" else pkg
                    if path.endswith("/element"):
                        return {ELEMENT: data["value"]}
                    if path.endswith("/increment/click"):
                        count += 1
                    elif "/counter/" in path:
                        return str(count)
                    else:
                        self.assertEqual((method, path), ("DELETE", "/session/sid"))
                with patch("service.attached", return_value=True), patch("service.command", side_effect=driver) as calls:
                    if interrupted:
                        with self.assertRaises(RuntimeError):
                            run_probe(device, {"udid": device}, lambda: None)
                    else:
                        run_probe(device, {"udid": device}, lambda: None)
                    self.assertEqual(count, 0 if interrupted else 1)
                    self.assertEqual(calls.call_args.args[1:], ("DELETE", "/session/sid"))
