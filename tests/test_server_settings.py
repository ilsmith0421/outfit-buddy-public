"""The closet server's settings: GET and PATCH /settings."""

import unittest

from tests.test_server import ServerCase


class SettingsTest(ServerCase):
    def test_settings(self):
        status, settings = self.c.call("GET", "/settings")
        self.assertEqual(status, 200)
        self.assertEqual(set(settings["repeat_days"]), {"shirt", "pants", "shoes", "jacket", "belt", "watch"})
        status, out = self.c.call("PATCH", "/settings", {"repeat_days": {"shoes": 1, "watch": 3}})
        self.assertEqual(status, 200, out)
        self.assertEqual((out["repeat_days"]["shoes"], out["repeat_days"]["watch"]), (1, 3))
        self.assertEqual(self.c.call("GET", "/settings")[1], out)
        for bad in ({"repeat_days": {"hat": 1}}, {"repeat_days": {"shirt": -1}},
                    {"repeat_days": {"shirt": "3"}}, {"color": "red"}, {"repeat_days": [1]}):
            self.assertEqual(self.c.call("PATCH", "/settings", bad)[0], 400, bad)
        self.c.call("PATCH", "/settings", {"repeat_days": {"shoes": 0}})

    def test_profile(self):
        status, settings = self.c.call("GET", "/settings")
        self.assertEqual(settings["profile"], {})
        self.c.call("PUT", "/settings", {"profile": {"gender": "male"}})
        status, out = self.c.call("PUT", "/settings", {"profile": {"born": "1998-03-15"}})
        self.assertEqual(status, 200, out)
        self.assertEqual(out["profile"], {"born": "1998-03-15", "gender": "male"})
        self.assertEqual(self.c.call("GET", "/settings")[1]["profile"], out["profile"])
        for bad in ({"profile": {"born": "March 1998"}}, {"profile": {"born": "1998-13"}},
                    {"profile": {"born": "2999-01"}}, {"profile": {"gender": "robot"}},
                    {"profile": {"age": 22}}, {"profile": "male"},
                    {"profile": {"gender": "female"}, "repeat_days": {"hat": 1}},
                    {"profile": {"gender": "x"}, "repeat_days": {"shoes": 5}}):
            self.assertEqual(self.c.call("PATCH", "/settings", bad)[0], 400, bad)
        # A refused change saved nothing.
        after = self.c.call("GET", "/settings")[1]
        self.assertEqual(after["profile"], {"born": "1998-03-15", "gender": "male"})
        self.assertNotEqual(after["repeat_days"]["shoes"], 5)
        self.c.call("PATCH", "/settings", {"profile": {"born": "1998-03"}})


if __name__ == "__main__":
    unittest.main()
