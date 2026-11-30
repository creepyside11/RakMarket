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
        await self.store.pool.execute("TRUNCATE rakmarket_wallet_events, rakmarket_deposits, rakmarket_orders, rakmarket_listings, rakmarket_users RESTART IDENTITY CASCADE")
        for i in (1,2,3,4):
            await self.store.user({"id":i,"name":f"User {i}","username":f"user{i}"})
        await self.store.pool.execute("UPDATE rakmarket_users SET balance=10000 WHERE id IN (2,3)")

    async def asyncTearDown(self):
        await self.store.pool.close()

    async def balance(self,i):
        return await self.store.pool.fetchval("SELECT balance FROM rakmarket_users WHERE id=$1",i)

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

    async def test_single_review_per_completed_purchase_and_average(self):
        orders=[]
        for buyer in (2,3):
            item=await self.store.create_listing(1,FIELDS,False)
            order=await self.store.buy(buyer,item["id"])
            await self.store.order_action(1,order["id"],"transfer")
            await self.store.order_action(buyer,order["id"],"confirm")
            orders.append(order)
        first=orders[0]
        results=await asyncio.gather(*(self.store.review(2,first["id"],5,"Great") for _ in range(3)),return_exceptions=True)
        self.assertEqual(sum(not isinstance(x,Exception) for x in results),1)
        await self.store.review(3,orders[1]["id"],3,"Fine")
        profile=await self.store.profile(1)
        self.assertEqual(profile["profile"]["rating"],4)
        self.assertEqual(profile["profile"]["sales_count"],2)
        self.assertEqual(profile["profile"]["review_count"],2)
        self.assertEqual(len(profile["reviews"]),2)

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
        item=await self.store.create_listing(1,FIELDS,False)
        dep=await self.store.new_deposit(2,2500)
        await self.store.set_invoice(dep["id"],88,"https://t.me/send?start=test")
        production=await Store.connect(DSN,testnet=False)
        try:
            self.assertEqual(production.prefix,"rakmarket_live_")
            await production.pool.execute("TRUNCATE rakmarket_live_wallet_events, rakmarket_live_deposits, rakmarket_live_orders, rakmarket_live_listings, rakmarket_live_users RESTART IDENTITY CASCADE")
            self.assertEqual((await production.user({"id":2,"name":"Real user","username":"realuser"}))["balance"],0)
            self.assertEqual(await production.catalog(),[])
            self.assertEqual(await production.deposits(2),[])
            live_dep=await production.new_deposit(2,1000)
            await production.set_invoice(live_dep["id"],88,"https://t.me/send?start=live")
            self.assertEqual(await self.balance(2),10000)
            self.assertEqual((await self.store.catalog())[0]["id"],item["id"])
            self.assertEqual((await self.store.deposits(2))[0]["id"],dep["id"])
        finally:
            await production.pool.close()
        reopened=await Store.connect(DSN,testnet=False)
        try:
            self.assertEqual((await reopened.deposits(2))[0]["id"],live_dep["id"])
        finally:
            await reopened.pool.close()


@unittest.skipUnless(DSN,"set TEST_DATABASE_URL to a dedicated empty test database")
class LegacyConflictTest(unittest.IsolatedAsyncioTestCase):
    async def test_startup_with_incompatible_orders_table(self):
        import asyncpg
        connection = await asyncpg.connect(DSN)
        try:
            await connection.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY, legacy_note TEXT NOT NULL
                )
            """)
            await connection.execute("""
                INSERT INTO orders(id, legacy_note) VALUES(1, 'untouched')
                ON CONFLICT (id) DO NOTHING
            """)
            self.assertFalse(await connection.fetchval("""
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema=current_schema() AND table_name='orders'
                    AND column_name='listing_id'
                )
            """))
            store = await Store.connect(DSN)
            try:
                user = await store.user({"id":983456,"name":"Namespace test","username":"namespace_test"})
                self.assertEqual(user["id"],983456)
                self.assertTrue(await connection.fetchval("""
                    SELECT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_schema=current_schema() AND table_name='rakmarket_orders'
                        AND column_name='listing_id'
                    )
                """))
                self.assertEqual(await connection.fetchval("SELECT legacy_note FROM orders WHERE id=1"),"untouched")
            finally:
                await store.pool.close()
        finally:
            await connection.close()
