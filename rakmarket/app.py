import asyncio
import contextlib
from datetime import datetime
import json
import logging
import uuid
from pathlib import Path

import aiohttp
from aiohttp import web

from .bot import Bot
from .avatar import AvatarCache
from .servers import options as server_options
from .config import Config
from .crypto import CryptoPay
from .security import authenticate, field, integer, listing_fields, money, rubles, UserError
from .store import Store
from .release import RELEASE

log = logging.getLogger(__name__)
WEB = Path(__file__).resolve().parent.parent / "web"


def json_default(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, uuid.UUID):
        return str(obj)
    if hasattr(obj, "items"):
        return dict(obj)
    raise TypeError(type(obj).__name__)


def respond(data, status=200):
    return web.json_response(data, status=status, dumps=lambda x:json.dumps(x, default=json_default,ensure_ascii=False))


@web.middleware
async def boundary(request, handler):
    try:
        response = await handler(request)
    except UserError as exc:
        response = respond({"error":str(exc)},exc.status)
    except web.HTTPException as exc:
        response = respond({"error":exc.reason},exc.status)
    except Exception:
        # Never log request data, headers, credentials, payment URLs or exception messages.
        log.error("Unhandled request error")
        response = respond({"error":"Внутренняя ошибка. Попробуйте позже."},500)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store" if request.path in ("/","/health") or request.path.startswith("/api/") else "no-cache, must-revalidate"
    response.headers["X-RakMarket-Release"] = RELEASE
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' https://telegram.org; style-src 'self'; "
        "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'"
    )
    return response


@web.middleware
async def authorization(request, handler):
    if request.path.startswith("/api/") and request.path != "/api/health":
        user = authenticate(request.headers.get("X-Telegram-Init-Data",""),request.app["cfg"].bot_token)
        request["user"] = await request.app["store"].user(user)
    return await handler(request)


async def body(request):
    try:
        if request.content_type != "application/json":
            raise ValueError()
        value = await request.json()
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except (ValueError,TypeError):
        raise UserError("Некорректные данные.") from None


def uid(req):
    return req["user"]["id"]


def path_id(req):
    return integer(req.match_info["id"],"ID",1,2**63-1)


def admin(req):
    return uid(req) in req.app["cfg"].admin_ids


def require_payments(req):
    if not req.app["cfg"].payments_enabled:
        raise UserError("Расчёты пока недоступны. Обратитесь в поддержку RakMarket.",503)


def require_admin(req):
    if not admin(req):
        raise UserError("Доступ запрещён.",403)


async def notify(app, user_id, text):
    await app["bot"].send(user_id,text,app["bot"].keyboard())


async def health(request):
    await request.app["store"].pool.fetchval("SELECT 1")
    cfg = request.app["cfg"]
    return respond({"status":"ok", "release":RELEASE,
                    "payment_network":"testnet" if cfg.crypto_testnet else "production",
                    "payments_enabled":cfg.payments_enabled})


async def index(request):
    return web.FileResponse(WEB/"index.html")


async def me(req):
    return respond(dict(req["user"]) | {"admin":admin(req),"testnet":req.app["cfg"].crypto_testnet,"payments_enabled":req.app["cfg"].payments_enabled})


async def servers(req):
    return respond(server_options())


async def avatar(req):
    account=path_id(req)
    if not await req.app["store"].can_view_avatar(uid(req),account):
        raise UserError("Аватар недоступен.",404)
    photo=await req.app["avatars"].get(account)
    if not photo:
        raise UserError("Фото профиля недоступно.",404)
    mime,data=photo
    return web.Response(body=data,content_type=mime)


async def public_profile(req):
    return respond(await req.app["store"].profile(path_id(req)))


async def edit_profile(req):
    bio=field(await body(req),"bio","О себе",0,300)
    return respond(await req.app["store"].edit_profile(uid(req),bio))


async def review_order(req):
    data=await body(req)
    rating=integer(data.get("rating"),"Оценка",1,5)
    comment=field(data,"comment","Отзыв",0,500)
    row=await req.app["store"].review(uid(req),path_id(req),rating,comment)
    await notify(req.app,row["seller_id"],f"Новый отзыв по сделке №{path_id(req)}. Оценка: {rating}/5.")
    return respond({"rating":row["rating"],"comment":row["comment"],"created_at":row["created_at"]},201)


async def catalog(req):
    return respond(await req.app["store"].catalog())


async def own(req):
    return respond(await req.app["store"].own_listings(uid(req)))


async def create_listing(req):
    if not req["user"]["username"]:
        raise UserError("Для сделки укажите username в настройках Telegram и откройте приложение заново.")
    values = listing_fields(await body(req))
    row = await req.app["store"].create_listing(uid(req),values,req.app["cfg"].require_moderation)
    if row["status"] == "pending":
        for moderator in req.app["cfg"].admin_ids:
            await notify(req.app, moderator, f"Новое объявление №{row['id']} ожидает модерации.")
    return respond(row,201)


async def archive(req):
    await req.app["store"].archive(uid(req),path_id(req))
    return respond({"ok":True})


async def buy(req):
    require_payments(req)
    if not req["user"]["username"]:
        raise UserError("Для сделки укажите username в настройках Telegram и откройте приложение заново.")
    order = await req.app["store"].buy(uid(req),path_id(req))
    await notify(req.app,order["seller_id"],f"Новая сделка №{order['id']}. Откройте RakMarket → Сделки.")
    return respond(order,201)


async def orders(req):
    return respond(await req.app["store"].orders(uid(req)))


async def order_action(req):
    data = await body(req)
    action = data.get("action")
    reason = field(data,"reason","Причина спора",10,800) if action=="dispute" else ""
    if action not in ("transfer","confirm","dispute","cancel"):
        raise UserError("Неизвестное действие.")
    order = await req.app["store"].order_action(uid(req),path_id(req),action,reason)
    peer = order["buyer_id"] if uid(req)==order["seller_id"] else order["seller_id"]
    texts = {"transfer":"Продавец отметил передачу аккаунта. Проверьте её перед подтверждением.",
             "confirm":"Сделка завершена. Средства зачислены продавцу.",
             "dispute":"Открыт спор. Обратитесь к @rakcrmp_support.",
             "cancel":"Сделка отменена, средства возвращены покупателю."}
    await notify(req.app,peer,f"Сделка №{order['id']}: {texts[action]}")
    if action == "dispute":
        for moderator in req.app["cfg"].admin_ids:
            await notify(req.app,moderator,f"Открыт спор по сделке №{order['id']}.")
    return respond(order)


async def wallet(req):
    store = req.app["store"]
    return respond({"balance":req["user"]["balance"],"deposits":await store.deposits(uid(req)),
                    "events":await store.ledger(uid(req)),"testnet":req.app["cfg"].crypto_testnet,"payments_enabled":req.app["cfg"].payments_enabled})


async def create_deposit(req):
    require_payments(req)
    amount = money((await body(req)).get("amount"),1000,10_000_000)
    store = req.app["store"]
    dep = await store.new_deposit(uid(req),amount)
    try:
        invoice_id,url = await req.app["crypto"].create_invoice(dep)
    except UserError:
        await store.fail_deposit(dep["id"])
        raise
    row = await store.set_invoice(dep["id"],invoice_id,url)
    return respond(row,201)


async def verify_deposit(app, dep, invoice):
    if await app["store"].process_invoice(dep["id"],invoice):
        await notify(app,dep["user_id"],f"Баланс пополнен на {rubles(dep['amount'])} ₽.")


async def check_deposit(req):
    try:
        did = uuid.UUID(req.match_info["id"])
    except ValueError:
        raise UserError("Счёт не найден.",404) from None
    store = req.app["store"]
    dep = await store.deposit(uid(req),did)
    if dep["status"] == "active":
        items = await req.app["crypto"].invoices([dep["invoice_id"]])
        for item in items:
            if str(item.get("invoice_id")) == str(dep["invoice_id"]):
                await verify_deposit(req.app,dep,item)
    dep = await store.deposit(uid(req),did)
    return respond({"id":dep["id"],"status":dep["status"],"amount":dep["amount"]})


async def admin_queue(req):
    require_admin(req)
    return respond(await req.app["store"].admin_queue())


async def moderate(req):
    require_admin(req)
    data = await body(req)
    if type(data.get("approve")) is not bool:
        raise UserError("Неизвестное действие.")
    row = await req.app["store"].moderate(path_id(req),data["approve"])
    await notify(req.app,row["seller_id"],"Объявление одобрено." if data["approve"] else
                 "Объявление отклонено. Обратитесь в поддержку.")
    return respond({"ok":True})


async def resolve(req):
    require_admin(req)
    data = await body(req)
    action = data.get("action")
    if action not in ("resolve_release","resolve_refund"):
        raise UserError("Неизвестное действие.")
    order = await req.app["store"].order_action(uid(req),path_id(req),action,admin=True)
    for party in (order["buyer_id"],order["seller_id"]):
        await notify(req.app,party,f"Спор по сделке №{order['id']} разрешён: "+
            ("средства зачислены продавцу." if action=="resolve_release" else "средства возвращены покупателю."))
    return respond({"ok":True})


async def poll_deposits(app):
    while True:
        try:
            rows = await app["store"].pollable()
            for offset in range(0,len(rows),100):
                batch = rows[offset:offset+100]
                items = await app["crypto"].invoices([d["invoice_id"] for d in batch])
                by_id = {str(i["invoice_id"]):i for i in items}
                for dep in batch:
                    item = by_id.get(str(dep["invoice_id"]))
                    if item:
                        await verify_deposit(app,dep,item)
        except (UserError, aiohttp.ClientError, TimeoutError):
            log.warning("Crypto Pay polling temporarily unavailable")
        except Exception:
            log.error("Deposit synchronization failed; will retry")
        await asyncio.sleep(30)


async def lifecycle(app):
    cfg = app["cfg"]
    log.info("RakMarket release %s | Crypto Pay: %s", RELEASE, "testnet" if cfg.crypto_testnet else "production")
    if not cfg.payments_enabled:
        log.warning("Real payments are paused until ADMIN_IDS is configured")
    app["store"] = await Store.connect(cfg.db_url,cfg.crypto_testnet)
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as session:
            app["crypto"] = CryptoPay(session,cfg.crypto_token,cfg.crypto_testnet)
            app["bot"] = Bot(session,cfg.bot_token,cfg.web_url,app["store"])
            app["avatars"] = AvatarCache(app["bot"])
            tasks = [asyncio.create_task(app["bot"].run()),asyncio.create_task(poll_deposits(app))]
            try:
                yield
            finally:
                for task in tasks:
                    task.cancel()
                for task in tasks:
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
    finally:
        await app["store"].pool.close()


def create_app(cfg):
    app = web.Application(middlewares=[boundary,authorization],client_max_size=32*1024)
    app["cfg"] = cfg
    app.cleanup_ctx.append(lifecycle)
    app.add_routes([
        web.get("/",index),web.get("/health",health),web.get("/api/health",health),web.get("/api/me",me),
        web.get("/api/servers",servers),web.get("/api/avatars/{id}",avatar),
        web.get("/api/profiles/{id}",public_profile),web.post("/api/profile",edit_profile),
        web.get("/api/catalog",catalog),web.get("/api/listings/mine",own),
        web.post("/api/listings",create_listing),web.post("/api/listings/{id}/archive",archive),
        web.post("/api/listings/{id}/buy",buy),web.get("/api/orders",orders),
        web.post("/api/orders/{id}/action",order_action),web.post("/api/orders/{id}/review",review_order),web.get("/api/wallet",wallet),
        web.post("/api/deposits",create_deposit),web.post("/api/deposits/{id}/check",check_deposit),
        web.get("/api/admin/queue",admin_queue),web.post("/api/admin/listings/{id}",moderate),
        web.post("/api/admin/orders/{id}",resolve)
    ])
    app.router.add_static("/assets",WEB,show_index=False,follow_symlinks=False)
    return app


def main():
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config.load()
    # Validate the presence of the web UI before starting the long-polling bot.
    for asset in ("index.html","style.css","app.js","icons.svg"):
        if not (WEB/asset).is_file():
            raise RuntimeError(f"Missing Mini App asset: {asset}")
    log.info("Starting RakMarket HTTP on 0.0.0.0:%s | public URL: %s", cfg.port, cfg.web_url)
    web.run_app(create_app(cfg),host="0.0.0.0",port=cfg.port,access_log=None,
                print=lambda message: log.info("RakMarket HTTP ready: %s",message))
