import uuid
from pathlib import Path
import asyncpg
from .security import UserError, validate_invoice

SCHEMA = Path(__file__).with_name("schema.sql").read_text()


class Store:
    def __init__(self, pool, prefix="rakmarket_"):
        self.pool = pool
        self.prefix = prefix

    @classmethod
    async def connect(cls, dsn, testnet=True):
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=8, command_timeout=20)
        try:
            async with pool.acquire() as con, con.transaction():
                await con.execute("SELECT pg_advisory_xact_lock(64502811)")
                await con.execute(SCHEMA)
                mode = "testnet" if testnet else "production"
                # Preserve existing accounts and records in their original payment network.
                # If this database started in another mode, initialize an isolated namespace
                # instead of repurposing balances, invoice IDs, or orders.
                await con.execute("INSERT INTO rakmarket_market_settings(key,value) VALUES('payment_mode',$1) ON CONFLICT DO NOTHING",mode)
                base_mode = await con.fetchval("SELECT value FROM rakmarket_market_settings WHERE key='payment_mode'")
                if base_mode not in {"testnet","production"}:
                    raise RuntimeError("Unknown payment mode in RakMarket PostgreSQL")
                prefix = "rakmarket_" if base_mode == mode else ("rakmarket_live_" if not testnet else "rakmarket_test_")
                if prefix != "rakmarket_":
                    await con.execute(SCHEMA.replace("rakmarket_",prefix))
                    # prefix is chosen solely from fixed application constants.
                    await con.execute(f"INSERT INTO {prefix}market_settings(key,value) VALUES('payment_mode',$1) ON CONFLICT DO NOTHING",mode)
                    actual_mode = await con.fetchval(f"SELECT value FROM {prefix}market_settings WHERE key='payment_mode'")
                    if actual_mode != mode:
                        raise RuntimeError("Payment namespaces have incompatible modes")
        except BaseException:
            await pool.close()
            raise
        return cls(pool,prefix)

    async def user(self, user):
        return await self.pool.fetchrow(f"""
            INSERT INTO {self.prefix}users(id,name,username) VALUES($1,$2,$3)
            ON CONFLICT(id) DO UPDATE SET name=excluded.name,username=excluded.username
            RETURNING id,name,username,balance
        """, user["id"], user["name"], user["username"])

    async def catalog(self):
        return await self.pool.fetch(f"""
            SELECT l.*,u.name AS seller_name,stats.rating AS seller_rating,stats.review_count
            FROM {self.prefix}listings l JOIN {self.prefix}users u ON l.seller_id=u.id
            LEFT JOIN LATERAL (
                SELECT ROUND(AVG(r.rating),2)::float8 AS rating,COUNT(*) AS review_count
                FROM {self.prefix}reviews r JOIN {self.prefix}orders o ON o.id=r.order_id
                WHERE o.seller_id=l.seller_id AND o.status='completed'
            ) stats ON TRUE
            WHERE l.status='active' ORDER BY l.created_at DESC LIMIT 250
        """)

    async def can_view_avatar(self, viewer, account):
        if viewer == account:
            return True
        # A registered seller is visible within the marketplace. Do not query
        # Telegram for arbitrary account IDs submitted by callers.
        return bool(await self.pool.fetchval(f"""
            SELECT EXISTS(SELECT 1 FROM {self.prefix}listings WHERE seller_id=$1 AND status IN ('active','reserved','sold'))
        """,account))

    async def profile(self, uid):
        profile = await self.pool.fetchrow(f"""
            SELECT u.id,u.name,u.bio,u.created_at,
                (SELECT COUNT(*) FROM {self.prefix}orders WHERE seller_id=u.id AND status='completed') AS sales_count,
                (SELECT COUNT(*) FROM {self.prefix}orders WHERE buyer_id=u.id AND status='completed') AS purchases_count,
                (SELECT COUNT(*) FROM {self.prefix}listings WHERE seller_id=u.id AND status='active') AS active_count,
                stats.rating,stats.review_count
            FROM {self.prefix}users u
            LEFT JOIN LATERAL (
                SELECT ROUND(AVG(r.rating),2)::float8 AS rating,COUNT(*) AS review_count
                FROM {self.prefix}reviews r JOIN {self.prefix}orders o ON o.id=r.order_id
                WHERE o.seller_id=u.id AND o.status='completed'
            ) stats ON TRUE
            WHERE u.id=$1
        """,uid)
        if not profile:
            raise UserError("Профиль не найден.",404)
        reviews = await self.pool.fetch(f"""
            SELECT r.rating,r.comment,r.created_at,b.name AS reviewer_name,l.title AS listing_title
            FROM {self.prefix}reviews r
            JOIN {self.prefix}orders o ON o.id=r.order_id
            JOIN {self.prefix}users b ON b.id=o.buyer_id
            JOIN {self.prefix}listings l ON l.id=o.listing_id
            WHERE o.seller_id=$1 AND o.status='completed'
            ORDER BY r.created_at DESC,r.order_id DESC LIMIT 50
        """,uid)
        listings = await self.pool.fetch(f"""
            SELECT l.*,u.name AS seller_name
            FROM {self.prefix}listings l JOIN {self.prefix}users u ON l.seller_id=u.id
            WHERE l.seller_id=$1 AND l.status='active' ORDER BY l.created_at DESC LIMIT 50
        """,uid)
        return {"profile":profile,"reviews":reviews,"listings":listings}

    async def edit_profile(self, uid, bio):
        await self.pool.execute(f"UPDATE {self.prefix}users SET bio=$2 WHERE id=$1",uid,bio)
        return await self.profile(uid)

    async def review(self, uid, oid, rating, comment):
        async with self.pool.acquire() as con, con.transaction():
            order=await con.fetchrow(f"""
                SELECT id,buyer_id,seller_id,status FROM {self.prefix}orders WHERE id=$1 FOR UPDATE
            """,oid)
            if not order or order["buyer_id"] != uid:
                raise UserError("Сделка не найдена.",404)
            if order["status"] != "completed":
                raise UserError("Отзыв можно оставить только после завершения покупки.",409)
            review=await con.fetchrow(f"""
                INSERT INTO {self.prefix}reviews(order_id,rating,comment) VALUES($1,$2,$3)
                ON CONFLICT(order_id) DO NOTHING RETURNING rating,comment,created_at
            """,oid,rating,comment)
            if not review:
                raise UserError("Отзыв по этой сделке уже опубликован.",409)
            return dict(review) | {"seller_id":order["seller_id"]}

    async def create_listing(self, uid, values, moderation):
        status = "pending" if moderation else "active"
        return await self.pool.fetchrow(f"""
            INSERT INTO {self.prefix}listings(seller_id,title,description,server,nickname,level,game_money,price,status)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9) RETURNING *
        """,uid,values["title"],values["description"],values["server"],values["nickname"],
           values["level"],values["game_money"],values["price"],status)

    async def own_listings(self, uid):
        return await self.pool.fetch(f"SELECT * FROM {self.prefix}listings WHERE seller_id=$1 ORDER BY created_at DESC LIMIT 250",uid)

    async def archive(self, uid, lid):
        row = await self.pool.fetchrow(f"""
            UPDATE {self.prefix}listings SET status='archived' WHERE seller_id=$1 AND id=$2
            AND status IN ('pending','active','rejected') RETURNING id
        """,uid,lid)
        if not row:
            raise UserError("Объявление нельзя снять.",409)

    async def buy(self, uid, lid):
        async with self.pool.acquire() as con, con.transaction():
            listing = await con.fetchrow(f"SELECT * FROM {self.prefix}listings WHERE id=$1 FOR UPDATE",lid)
            if not listing or listing["status"] != "active":
                raise UserError("Объявление уже недоступно.",409)
            if listing["seller_id"] == uid:
                raise UserError("Нельзя купить своё объявление.")
            updated = await con.fetchrow(f"""
                UPDATE {self.prefix}users SET balance=balance-$2 WHERE id=$1 AND balance >= $2 RETURNING id
            """,uid,listing["price"])
            if not updated:
                raise UserError("Недостаточно средств. Пополните баланс.",409)
            order = await con.fetchrow(f"""
                INSERT INTO {self.prefix}orders(listing_id,buyer_id,seller_id,amount,status)
                VALUES($1,$2,$3,$4,'reserved') RETURNING *
            """,lid,uid,listing["seller_id"],listing["price"])
            await con.execute(f"UPDATE {self.prefix}listings SET status='reserved' WHERE id=$1",lid)
            await con.execute(f"INSERT INTO {self.prefix}wallet_events(user_id,delta,kind,reference) VALUES($1,$2,'purchase',$3)",
                              uid,-listing["price"],str(order["id"]))
            return order

    async def orders(self, uid):
        return await self.pool.fetch(f"""
            SELECT o.*,l.title,l.server,l.nickname,
            b.username AS buyer_username,b.name AS buyer_name,
            s.username AS seller_username,s.name AS seller_name,
            r.rating AS review_rating,r.comment AS review_comment
            FROM {self.prefix}orders o JOIN {self.prefix}listings l ON l.id=o.listing_id JOIN {self.prefix}users b ON b.id=o.buyer_id
            JOIN {self.prefix}users s ON s.id=o.seller_id
            LEFT JOIN {self.prefix}reviews r ON r.order_id=o.id
            WHERE o.buyer_id=$1 OR o.seller_id=$1
            ORDER BY o.created_at DESC LIMIT 250
        """,uid)

    async def order_action(self, uid, oid, action, reason="", admin=False):
        async with self.pool.acquire() as con, con.transaction():
            order = await con.fetchrow(f"SELECT * FROM {self.prefix}orders WHERE id=$1 FOR UPDATE",oid)
            if not order:
                raise UserError("Сделка не найдена.",404)
            buyer, seller = order["buyer_id"],order["seller_id"]
            if uid not in (buyer,seller) and not admin:
                raise UserError("Сделка не найдена.",404)
            status = order["status"]
            new = None
            recipient = None
            kind = None
            if action == "transfer" and uid == seller and status == "reserved":
                new = "transferred"
            elif action == "confirm" and uid == buyer and status == "transferred":
                new,recipient,kind = "completed",seller,"sale"
            elif action == "dispute" and uid in (buyer,seller) and status in ("reserved","transferred"):
                new = "disputed"
                await con.execute(f"UPDATE {self.prefix}orders SET dispute=$2 WHERE id=$1",oid,reason)
            elif action == "cancel" and uid == seller and status == "reserved":
                new,recipient,kind = "refunded",buyer,"refund"
            elif admin and status == "disputed" and action in ("resolve_release","resolve_refund"):
                if action == "resolve_release":
                    new,recipient,kind = "completed",seller,"sale"
                else:
                    new,recipient,kind = "refunded",buyer,"refund"
            else:
                raise UserError("Это действие сейчас недоступно.",409)
            if recipient:
                await con.execute(f"UPDATE {self.prefix}users SET balance=balance+$2 WHERE id=$1",recipient,order["amount"])
                await con.execute(f"INSERT INTO {self.prefix}wallet_events(user_id,delta,kind,reference) VALUES($1,$2,$3,$4)",
                                  recipient,order["amount"],kind,str(oid))
                await con.execute(f"UPDATE {self.prefix}listings SET status=$2 WHERE id=$1",
                                  order["listing_id"],"sold" if new=="completed" else "archived")
            await con.execute(f"UPDATE {self.prefix}orders SET status=$2,updated_at=now() WHERE id=$1",oid,new)
            return dict(order) | {"status":new}

    async def deposits(self, uid):
        return await self.pool.fetch(f"""
            SELECT id,amount,status,invoice_url,created_at,paid_at FROM {self.prefix}deposits
            WHERE user_id=$1 ORDER BY created_at DESC LIMIT 50
        """,uid)

    async def new_deposit(self, uid, amount):
        async with self.pool.acquire() as con, con.transaction():
            await con.execute(f"SELECT id FROM {self.prefix}users WHERE id=$1 FOR UPDATE",uid)
            active = await con.fetchval(f"""
                SELECT count(*) FROM {self.prefix}deposits WHERE user_id=$1 AND status IN ('creating','active')
                AND created_at > now()-interval '35 minutes'
            """,uid)
            if active >= 5:
                raise UserError("У вас уже есть 5 неоплаченных счетов. Оплатите один или дождитесь истечения.",429)
            return await con.fetchrow(f"""
                INSERT INTO {self.prefix}deposits(id,user_id,amount,status) VALUES($1,$2,$3,'creating') RETURNING *
            """,uuid.uuid4(),uid,amount)

    async def set_invoice(self, did, invoice_id, url):
        return await self.pool.fetchrow(f"""
            UPDATE {self.prefix}deposits SET invoice_id=$2,invoice_url=$3,status='active' WHERE id=$1
            RETURNING id,amount,status,invoice_url,created_at
        """,did,invoice_id,url)

    async def fail_deposit(self, did):
        await self.pool.execute(f"UPDATE {self.prefix}deposits SET status='failed' WHERE id=$1 AND status='creating'",did)

    async def deposit(self, uid, did):
        row = await self.pool.fetchrow(f"SELECT * FROM {self.prefix}deposits WHERE id=$1 AND user_id=$2",did,uid)
        if not row:
            raise UserError("Счёт не найден.",404)
        return row

    async def pollable(self):
        return await self.pool.fetch(f"""
            SELECT * FROM {self.prefix}deposits WHERE status='active' ORDER BY created_at ASC
        """)

    async def process_invoice(self, did, invoice):
        async with self.pool.acquire() as con, con.transaction():
            dep = await con.fetchrow(f"SELECT * FROM {self.prefix}deposits WHERE id=$1 FOR UPDATE",did)
            if not dep or dep["status"] != "active":
                return False
            if invoice.get("status") == "expired" and str(invoice.get("invoice_id")) == str(dep["invoice_id"]):
                await con.execute(f"UPDATE {self.prefix}deposits SET status='expired' WHERE id=$1",did)
                return False
            if not validate_invoice(invoice,dep):
                return False
            await con.execute(f"UPDATE {self.prefix}users SET balance=balance+$2 WHERE id=$1",dep["user_id"],dep["amount"])
            await con.execute(f"INSERT INTO {self.prefix}wallet_events(user_id,delta,kind,reference) VALUES($1,$2,'deposit',$3)",
                              dep["user_id"],dep["amount"],str(did))
            await con.execute(f"UPDATE {self.prefix}deposits SET status='paid',paid_at=now() WHERE id=$1",did)
            return True

    async def ledger(self, uid):
        return await self.pool.fetch(f"""
            SELECT delta,kind,reference,created_at FROM {self.prefix}wallet_events WHERE user_id=$1
            ORDER BY created_at DESC LIMIT 100
        """,uid)

    async def admin_queue(self):
        return {
            "listings": await self.pool.fetch(f"""
                SELECT l.*,u.name AS seller_name FROM {self.prefix}listings l JOIN {self.prefix}users u ON l.seller_id=u.id
                WHERE l.status='pending' ORDER BY l.created_at LIMIT 100
            """),
            "disputes": await self.pool.fetch(f"""
                SELECT o.*,l.title FROM {self.prefix}orders o JOIN {self.prefix}listings l ON l.id=o.listing_id
                WHERE o.status='disputed' ORDER BY o.created_at LIMIT 100
            """)
        }

    async def moderate(self, lid, approve):
        row = await self.pool.fetchrow(f"""
            UPDATE {self.prefix}listings SET status=$2 WHERE id=$1 AND status='pending' RETURNING seller_id,title
        """,lid,"active" if approve else "rejected")
        if not row:
            raise UserError("Объявление уже обработано.",409)
        return row
