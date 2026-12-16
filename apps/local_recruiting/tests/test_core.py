import unittest


class Contract(unittest.TestCase):
    def test_contract(self):
        from engine import months, combine

        self.assertEqual(months([(202001, 202012), (202010, 202103)]), 15)
        self.assertIsNone(months([]))
        self.assertEqual(combine(["UNKNOWN", "NOT_MET"], "OR"), "UNKNOWN")
        self.assertEqual(combine(["CONFIRMED", "UNKNOWN"], "OR"), "CONFIRMED")
        self.assertEqual(combine(["CONFIRMED", "UNKNOWN"], "AND"), "PARTIAL")
