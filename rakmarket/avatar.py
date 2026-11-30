"""Bounded, in-memory cache of photos Telegram permits this bot to access."""
import asyncio
from collections import OrderedDict
import time

MAX_PHOTO_BYTES = 512 * 1024


def image_mime(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    return None


class AvatarCache:
    def __init__(self, bot, capacity=48):
        self.bot=bot
        self.capacity=capacity
        self.entries=OrderedDict()
        self.semaphore=asyncio.Semaphore(4)

    def cached(self, uid):
        result=self.entries.get(uid)
        if result and result[0] > time.monotonic():
            self.entries.move_to_end(uid)
            return True,result[1]
        self.entries.pop(uid,None)
        return False,None

    async def get(self, uid):
        found,data=self.cached(uid)
        if found:
            return data
        async with self.semaphore:
            found,data=self.cached(uid)
            if found:
                return data
            try:
                data=await asyncio.wait_for(self.bot.profile_photo(uid), timeout=10)
            except (TimeoutError, OSError, RuntimeError):
                data=None
            self.entries[uid]=(time.monotonic()+(600 if data else 60),data)
            self.entries.move_to_end(uid)
            while len(self.entries)>self.capacity:
                self.entries.popitem(last=False)
            return data
