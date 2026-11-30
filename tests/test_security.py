import hashlib
import hmac
import json
import unittest
from urllib.parse import urlencode
from uuid import uuid4

from rakmarket.security import authenticate, listing_fields, money, UserError, validate_invoice

TOKEN = "12345:test-token"

def sign(user, timestamp=1234567):
    data = {"auth_date":str(timestamp),"user":json.dumps(user,separators=(",",":")),"query_id":"test-query"}
    secret = hmac.new(b"WebAppData",TOKEN.encode(),hashlib.sha256).digest()
    data["hash"] = hmac.new(secret,"\n".join(f"{k}={v}" for k,v in sorted(data.items())).encode(),hashlib.sha256).hexdigest()
    return urlencode(data)


class SecurityTest(unittest.TestCase):
    def test_valid_telegram_auth(self):
        data=sign({"id":42,"first_name":"Test","username":"tester"})
        self.assertEqual(authenticate(data,TOKEN,1234567)["id"],42)

    def test_invalid_tampered_or_expired_auth(self):
        data=sign({"id":42,"first_name":"Test"})
        for bad, now in ((data.replace("Test","Fake"),1234567),(data,1234567+86401),
                         (data+"&auth_date=1234567",1234567),("",1234567),(data,1234567-61)):
            with self.assertRaises(UserError): authenticate(bad,TOKEN,now)

    def test_rubles_precision(self):
        self.assertEqual(money("100.01"),10001)
        self.assertEqual(money("12,34"),1234)
        for value in ("1.001","nan","inf","1e3","-1",True,1.2,[],None):
            with self.assertRaises(UserError): money(value)

    def test_listing(self):
        data={"title":"Account","description":"Description goes here","server":"01","nickname":"Test",
              "level":"10","game_money":"100000","price":"999.99","ownership":True}
        self.assertEqual(listing_fields(data)["price"],99999)
        self.assertEqual(listing_fields(data)["level"],10)
        with self.assertRaises(UserError): listing_fields(data|{"ownership":False})
        with self.assertRaises(UserError): listing_fields(data|{"level":"0"})

    def test_provider_payment_validation(self):
        deposit={"id":uuid4(),"invoice_id":8,"amount":10000}
        invoice={"status":"paid","currency_type":"fiat","fiat":"RUB","amount":"100","payload":str(deposit["id"]),"invoice_id":8}
        self.assertTrue(validate_invoice(invoice,deposit))
        for override in ({"amount":"99.99"},{"fiat":"USD"},{"status":"active"},{"payload":"bad"},{"invoice_id":9},{"currency_type":"crypto"}):
            self.assertFalse(validate_invoice(invoice|override,deposit))

if __name__=="__main__":
    unittest.main()
