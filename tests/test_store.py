"""Integration tests — use only a dedicated, empty development PostgreSQL database."""
import asyncio
import os
import unittest

from rakmarket.security import UserError
from rakmarket.store import Store

DSN=os.environ.get("TEST_DATABASE_URL")
FIELDS={"title":"Account","description":"Example account description","server":"01","nickname":"Demo",
        "level":10,"game_money":1000000,"price":5000}

@unittest.skipUnless(DSN,"set TEST_DATABASE_URL to a dedicated empty test database")
class StoreTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store=await Store.connect(DSN)
        await self.store.pool.execute("TRUNCATE wallet_events, deposits, orders, listings, users RESTART IDENTITY CASCADE")
        for i in (1,2,3,4):
            await self.store.user({"id":i,"name":f"User {i}","username":f"user{i}"})
        await self.store.pool.execute("UPDATE users SET balance=10000 WHERE id IN (2,3)")

    async def asyncTearDown(self):
        await self.store.pool.close()

    async def balance(self,i):
        return await self.store.pool.fetchval("SELECT balance FROM users WHERE id=$1",i)

    async def test_buy_concurrency_and_confirm(self):
        item=await self.store.create_listing(1,FIELDS,False)
        results=await asyncio.gather(*(self.store.buy(i,item["id"]) for i in (2,3)),return_exceptions=True)
        wins=[i for i in results if not isinstance(i,Exception)]
        self.assertEqual(len(wins),1)
        order=wins[0]
        buyer=order["buyer_id"]
        self.assertEqual(await self.balance(buyer),5000)
        self.assertEqual(await self.balance(1),0)
        with self.assertRaises(UserError):
            await self.store.order_action(buyer,order["id"],"confirm")
        with self.assertRaises(UserError):
            await self.store.order_action(4,order["id"],"transfer")
        await self.store.order_action(1,order["id"],"transfer")
        await self.store.order_action(buyer,order["id"],"confirm")
        self.assertEqual(await self.balance(1),5000)
        with self.assertRaises(UserError):
            await self.store.order_action(buyer,order["id"],"confirm")

    async def test_dispute_and_refund(self):
        item=await self.store.create_listing(1,FIELDS,False)
        order=await self.store.buy(2,item["id"])
        await self.store.order_action(2,order["id"],"dispute","Transfer failed")
        with self.assertRaises(UserError):
            await self.store.order_action(2,order["id"],"resolve_refund")
        await self.store.order_action(4,order["id"],"resolve_refund",admin=True)
        self.assertEqual(await self.balance(2),10000)
        self.assertEqual(await self.balance(1),0)

    async def test_payment_idempotency(self):
        deposit=await self.store.new_deposit(2,2500)
        await self.store.set_invoice(deposit["id"],88,"https://t.me/send?start=test")
        invoice={"invoice_id":88,"status":"paid","currency_type":"fiat","fiat":"RUB","amount":"25",
                 "payload":str(deposit["id"])}
        self.assertFalse(await self.store.process_invoice(deposit["id"],invoice|{"amount":"24"}))
        results=await asyncio.gather(*(self.store.process_invoice(deposit["id"],invoice) for _ in range(3)))
        self.assertEqual(sum(results),1)
        self.assertEqual(await self.balance(2),12500)
        self.assertEqual(len(await self.store.ledger(2)),1)

    async def test_moderation(self):
        item=await self.store.create_listing(1,FIELDS,True)
        self.assertEqual(await self.store.catalog(),[])
        await self.store.moderate(item["id"],True)
        self.assertEqual(len(await self.store.catalog()),1)
        await self.store.archive(1,item["id"])
        self.assertEqual(await self.store.catalog(),[])

    async def test_separate_payment_modes(self):
        with self.assertRaises(RuntimeError):
            await Store.connect(DSN,testnet=False)
