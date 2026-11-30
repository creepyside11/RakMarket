"""HTTP integration tests with a real test database and mock payment and Telegram services."""
import hashlib
import hmac
import json
import os
import time
import unittest
from urllib.parse import urlencode
from aiohttp.test_utils import TestClient,TestServer
from rakmarket.app import create_app
from rakmarket.config import Config
from rakmarket.store import Store
from rakmarket.release import RELEASE

DSN=os.environ.get("TEST_DATABASE_URL")
TOKEN="12345:dummy"

def auth(uid):
    data={"auth_date":str(int(time.time())),"user":json.dumps({"id":uid,"first_name":"Test","username":f"user{uid}"})}
    key=hmac.new(b"WebAppData",TOKEN.encode(),hashlib.sha256).digest()
    data["hash"]=hmac.new(key,"\n".join(f"{k}={v}" for k,v in sorted(data.items())).encode(),hashlib.sha256).hexdigest()
    return {"X-Telegram-Init-Data":urlencode(data)}

class FakeBot:
    def keyboard(self): return None
    async def send(self,*args): pass

class FakeAvatar:
    def __init__(self): self.calls=[]
    async def get(self,uid):
        self.calls.append(uid)
        if uid==7:return None
        return ("image/jpeg",b"\xff\xd8\xfftest")

class FakeCrypto:
    def __init__(self): self.deposit=None
    async def create_invoice(self,dep):
        self.deposit=dep
        return 501,"https://t.me/send?start=test"
    async def invoices(self,ids):
        return [{"invoice_id":501,"status":"paid","currency_type":"fiat","fiat":"RUB","amount":"100.00",
                 "payload":str(self.deposit["id"])}]

@unittest.skipUnless(DSN,"set TEST_DATABASE_URL to a dedicated empty test database")
class ApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store=await Store.connect(DSN)
        await self.store.pool.execute("TRUNCATE rakmarket_wallet_events,rakmarket_deposits,rakmarket_orders,rakmarket_listings,rakmarket_users RESTART IDENTITY CASCADE")
        app=create_app(Config(TOKEN,"test",DSN,"https://rakmarket.bothost.tech",3000,True,frozenset({99}),False))
        app.cleanup_ctx.clear()
        app["store"]=self.store
        app["bot"]=FakeBot()
        app["crypto"]=FakeCrypto()
        self.avatars=FakeAvatar()
        app["avatars"]=self.avatars
        self.client=TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        await self.store.pool.close()

    async def request(self,method,path,uid=None,data=None,status=200):
        response=await self.client.request(method,path,headers=auth(uid) if uid else {},json=data)
        self.assertEqual(response.status,status,await response.text())
        return await response.json()

    async def test_release_and_cache_headers(self):
        response=await self.client.get("/api/health")
        self.assertEqual(response.status,200)
        payload=await response.json()
        self.assertEqual(payload["release"],RELEASE)
        self.assertEqual(payload["payment_network"],"testnet")
        self.assertEqual(response.headers["X-RakMarket-Release"],RELEASE)
        self.assertEqual(response.headers["Cache-Control"],"no-store")
        alias=await self.client.get("/health")
        self.assertEqual(alias.status,200)
        self.assertEqual((await alias.json())["release"],RELEASE)
        page=await self.client.get("/")
        self.assertEqual(page.status,200)
        self.assertIn(RELEASE,await page.text())
        self.assertEqual(page.headers["Cache-Control"],"no-store")
        svg=await self.client.get("/assets/icons.svg")
        self.assertEqual(svg.status,200)
        self.assertIn("no-cache",svg.headers["Cache-Control"])
        self.assertIn('id="plus"',await svg.text())

    async def test_workflow(self):
        await self.request("GET","/api/health")
        await self.request("GET","/api/catalog",status=401)
        deposit=await self.request("POST","/api/deposits",2,{"amount":"100"},201)
        await self.request("POST","/api/deposits/"+deposit["id"]+"/check",3,{},404)
        await self.request("POST","/api/deposits/"+deposit["id"]+"/check",2,{})
        await self.request("POST","/api/deposits/"+deposit["id"]+"/check",2,{})
        self.assertEqual((await self.request("GET","/api/me",2))["balance"],10000)
        item=await self.request("POST","/api/listings",1,{"title":"Test Account","description":"Description for testing",
             "server":"01","nickname":"Test","level":"5","game_money":"10000","price":"50","ownership":True},201)
        catalog=await self.request("GET","/api/catalog",2)
        self.assertEqual(catalog[0]["id"],item["id"])
        order=await self.request("POST",f"/api/listings/{item['id']}/buy",2,{},201)
        self.assertEqual((await self.request("GET","/api/me",2))["balance"],5000)
        self.assertEqual((await self.request("GET","/api/orders",2))[0]["buyer_id"],2)
        await self.request("POST",f"/api/orders/{order['id']}/action",3,{"action":"confirm"},404)
        await self.request("POST",f"/api/orders/{order['id']}/action",1,{"action":"transfer"})
        await self.request("POST",f"/api/orders/{order['id']}/action",2,{"action":"confirm"})
        self.assertEqual((await self.request("GET","/api/me",1))["balance"],5000)
        await self.request("GET","/api/admin/queue",2,status=403)
        await self.request("GET","/api/admin/queue",99)

    async def test_server_selector_and_authorized_avatar(self):
        servers=await self.request("GET","/api/servers",1)
        self.assertEqual(len(servers),92)
        self.assertEqual(servers[-1]["name"],"TASHKENT")
        response=await self.client.get("/api/avatars/1",headers=auth(1))
        self.assertEqual(response.status,200)
        self.assertEqual(response.content_type,"image/jpeg")
        self.assertEqual(await response.read(),b"\xff\xd8\xfftest")
        self.assertIn("no-store",response.headers["Cache-Control"])
        await self.request("GET","/api/avatars/1",status=401)
        await self.request("GET","/api/avatars/1",2,status=404)
        self.assertEqual(self.avatars.calls,[1])
        await self.request("GET","/api/avatars/7",7,status=404)
        listing={"title":"Account","description":"Description for testing","server":"92","nickname":"Demo",
                 "level":"5","game_money":"10000","price":"50","ownership":True}
        await self.request("POST","/api/listings",1,listing|{"server":"999"},400)
        item=await self.request("POST","/api/listings",1,listing,201)
        self.assertEqual(item["server"],"92 · TASHKENT")
        response=await self.client.get("/api/avatars/1",headers=auth(2))
        self.assertEqual(response.status,200)
        self.assertTrue(await response.read())
        self.assertEqual(self.avatars.calls,[1,7,1])

    async def test_public_profiles_and_verified_review(self):
        await self.request("GET","/api/me",1)
        await self.request("POST","/api/profile",1,{"bio":"Аккуратный продавец"})
        await self.request("POST","/api/profile",1,{"bio":"x"*301},400)
        await self.request("GET","/api/profiles/1",status=401)
        public=await self.request("GET","/api/profiles/1",2)
        self.assertEqual(public["profile"]["bio"],"Аккуратный продавец")
        self.assertNotIn("balance",public["profile"])
        self.assertNotIn("username",public["profile"])
        self.assertIsNone(public["profile"]["rating"])
        await self.request("GET","/api/profiles/999",2,status=404)
        await self.store.pool.execute("UPDATE rakmarket_users SET balance=10000 WHERE id=2")
        listing={"title":"Test sale","description":"Description for testing","server":"01","nickname":"Demo",
                 "level":"5","game_money":"10000","price":"50","ownership":True}
        item=await self.request("POST","/api/listings",1,listing,201)
        order=await self.request("POST",f"/api/listings/{item['id']}/buy",2,{},201)
        review_path=f"/api/orders/{order['id']}/review"
        await self.request("POST",review_path,2,{"rating":5,"comment":"Хорошо"},409)
        await self.request("POST",f"/api/orders/{order['id']}/action",1,{"action":"transfer"})
        await self.request("POST",f"/api/orders/{order['id']}/action",2,{"action":"confirm"})
        await self.request("POST",review_path,1,{"rating":5},404)
        await self.request("POST",review_path,3,{"rating":5},404)
        await self.request("POST",review_path,2,{"rating":6},400)
        await self.request("POST",review_path,2,{"rating":5,"comment":"x"*501},400)
        await self.request("POST",review_path,2,{"rating":4,"comment":"Всё хорошо"},201)
        await self.request("POST",review_path,2,{"rating":5},409)
        profile=await self.request("GET","/api/profiles/1",3)
        self.assertEqual(profile["profile"]["rating"],4)
        self.assertEqual(profile["profile"]["review_count"],1)
        self.assertEqual(profile["profile"]["sales_count"],1)
        self.assertEqual(profile["reviews"][0]["comment"],"Всё хорошо")
        self.assertNotIn("reviewer_id",profile["reviews"][0])
        orders=await self.request("GET","/api/orders",2)
        self.assertEqual(orders[0]["review_rating"],4)
        await self.request("POST","/api/listings",1,listing,201)
        catalog=await self.request("GET","/api/catalog",3)
        self.assertEqual(catalog[0]["seller_rating"],4)
        self.assertEqual(catalog[0]["review_count"],1)
