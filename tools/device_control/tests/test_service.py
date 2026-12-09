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
