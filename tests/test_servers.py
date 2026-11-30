import unittest
from rakmarket.servers import options, canonical_server
from rakmarket.security import listing_fields, UserError


class ServerListTest(unittest.TestCase):
    def test_complete_numbered_list(self):
        servers=options()
        self.assertEqual([s["id"] for s in servers],list(range(1,93)))
        self.assertEqual(len({s["name"] for s in servers}),92)
        self.assertEqual(servers[0]["label"],"01 · RED")
        self.assertEqual(servers[22]["label"],"23 · MOSCOW")
        self.assertEqual(servers[90]["label"],"91 · ASTANA")
        self.assertEqual(servers[91]["label"],"92 · TASHKENT")

    def test_validation_and_legacy_names(self):
        for value in ("23","023","23 · MOSCOW","moscow","Москва"):
            if value=="023":
                self.assertIsNone(canonical_server(value))
            else:
                self.assertEqual(canonical_server(value),"23 · MOSCOW")
        self.assertEqual(canonical_server("Зеленый"),"02 · GREEN")
        for value in ("0","93","99","other","23 · ASTANA",None,True,"<script>"):
            self.assertIsNone(canonical_server(value))

    def test_listing_server_must_be_valid(self):
        data={"title":"Account","description":"Description for test","server":"92",
              "nickname":"Test","level":"5","game_money":"0","price":"100","ownership":True}
        self.assertEqual(listing_fields(data)["server"],"92 · TASHKENT")
        with self.assertRaises(UserError):
            listing_fields(data|{"server":"unlisted"})
