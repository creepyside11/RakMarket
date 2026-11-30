import asyncio
import logging
import re
import aiohttp
from .security import rubles
from .avatar import MAX_PHOTO_BYTES, image_mime
from .release import mini_app_url

log = logging.getLogger(__name__)


class Bot:
    def __init__(self, session, token, web_url, store):
        self.session = session
        self.base = f"https://api.telegram.org/bot{token}"
        self.file_base = f"https://api.telegram.org/file/bot{token}"
        self.web_url = web_url
        self.store = store

    async def call(self, method, **data):
        async with self.session.post(f"{self.base}/{method}",json=data) as resp:
            result = await resp.json()
            if not result.get("ok"):
                raise RuntimeError(f"Telegram {method}: error {result.get('error_code')}")
            return result.get("result")

    async def profile_photo(self, uid):
        """Fetch only Telegram's own permitted profile photo, never arbitrary URLs."""
        try:
            result=await self.call("getUserProfilePhotos",user_id=uid,limit=1)
            sizes=result.get("photos",[])
            if not sizes or not sizes[0]:
                return None
            candidates=[p for p in sizes[0] if p.get("file_size",0)<=MAX_PHOTO_BYTES]
            if not candidates:
                return None
            # Prefer a thumbnail near 320 px instead of downloading the original.
            photo=min(candidates,key=lambda p:abs(max(p.get("width",0),p.get("height",0))-320))
            file=await self.call("getFile",file_id=photo["file_id"])
            path=file.get("file_path","")
            if not isinstance(path,str) or not re.fullmatch(r"photos/[A-Za-z0-9_.-]{1,160}",path) or ".." in path:
                return None
            if file.get("file_size",0)>MAX_PHOTO_BYTES:
                return None
            async with self.session.get(f"{self.file_base}/{path}",allow_redirects=False) as response:
                if response.status!=200 or (response.content_length or 0)>MAX_PHOTO_BYTES:
                    return None
                data=bytearray()
                async for chunk in response.content.iter_chunked(16384):
                    data.extend(chunk)
                    if len(data)>MAX_PHOTO_BYTES:
                        return None
            raw=bytes(data)
            mime=image_mime(raw)
            return (mime,raw) if mime else None
        except (aiohttp.ClientError,RuntimeError,TimeoutError,ValueError,KeyError,TypeError,AttributeError):
            # Never log the Bot API file URL (it contains the token).
            return None

    def keyboard(self, page="market"):
        return {"inline_keyboard":[
            [{"text":"🛒 Открыть RakMarket","web_app":{"url":mini_app_url(self.web_url,page)}}],
            [{"text":"🛟 Поддержка","url":"https://t.me/rakcrmp_support"}]
        ]}

    async def send(self, uid, text, keyboard=None):
        try:
            await self.call("sendMessage",chat_id=uid,text=text,**({"reply_markup":keyboard} if keyboard else {}))
        except (aiohttp.ClientError, RuntimeError, TimeoutError, ValueError):
            log.warning("Telegram notification could not be sent")

    async def run(self):
        offset = None
        configured = False
        while True:
            try:
                if not configured:
                    await self.call("deleteWebhook",drop_pending_updates=False)
                    await self.call("setMyCommands",commands=[
                        {"command":"start","description":"Открыть RakMarket"},
                        {"command":"market","description":"Маркетплейс"},
                        {"command":"balance","description":"Баланс и пополнение"},
                        {"command":"sell","description":"Выставить аккаунт"},
                        {"command":"orders","description":"Мои сделки"},
                        {"command":"support","description":"Поддержка"}])
                    await self.call("setChatMenuButton",menu_button={
                        "type":"web_app","text":"RakMarket","web_app":{"url":mini_app_url(self.web_url)}})
                    configured = True
                params = {"timeout":25,"allowed_updates":["message"]}
                if offset is not None:
                    params["offset"] = offset
                updates = await self.call("getUpdates",**params)
                for update in updates:
                    offset = update["update_id"]+1
                    msg = update.get("message",{})
                    if msg.get("chat",{}).get("type") != "private":
                        continue
                    uid = msg["chat"]["id"]
                    text = msg.get("text","").split(" ",1)[0].split("@",1)[0]
                    if text == "/support":
                        await self.send(uid,"Поддержка RakMarket: @rakcrmp_support",self.keyboard())
                    elif text == "/balance":
                        sender = msg.get("from",{})
                        profile = await self.store.user({"id":uid,"name":sender.get("first_name","Пользователь")[:100],
                                                         "username":sender.get("username","")})
                        await self.send(uid,f"Доступный баланс: {rubles(profile['balance'])} ₽.\nПополнение через Crypto Pay.",self.keyboard("wallet"))
                    elif text == "/sell":
                        await self.send(uid,"Заполните данные объявления в мини-приложении.",self.keyboard("sell"))
                    elif text == "/orders":
                        await self.send(uid,"Покупки, продажи, подтверждения и споры.",self.keyboard("orders"))
                    elif text in ("/start","/market","/help"):
                        await self.send(uid,"RakMarket • Маркетплейс игровых аккаунтов\n\n"
                            "Покупайте и продавайте аккаунты, следите за сделками и пополняйте баланс через Crypto Pay.\n"
                            "Для начала откройте мини-приложение.",self.keyboard())
            except Exception:
                log.warning("Telegram polling temporarily unavailable; retrying")
                await asyncio.sleep(5)
