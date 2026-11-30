import unittest
from unittest.mock import AsyncMock, Mock

from rakmarket.avatar import AvatarCache, MAX_PHOTO_BYTES, image_mime
from rakmarket.bot import Bot

JPEG=b"\xff\xd8\xff"+b"test-image"


class FakeContent:
    def __init__(self,data): self.data=data
    async def iter_chunked(self,size):
        for i in range(0,len(self.data),size): yield self.data[i:i+size]


class FakeResponse:
    status=200
    def __init__(self,data):
        self.content=FakeContent(data)
        self.content_length=len(data)
    async def __aenter__(self): return self
    async def __aexit__(self,*args): pass


class AvatarTest(unittest.IsolatedAsyncioTestCase):
    async def test_photo_from_telegram_only(self):
        session=Mock();session.get.return_value=FakeResponse(JPEG)
        bot=Bot(session,"test-token","https://rakmarket.bothost.tech",None)
        bot.call=AsyncMock(side_effect=[
            {"photos":[[{"width":160,"height":160,"file_id":"small"},{"width":320,"height":320,"file_id":"medium"}]]},
            {"file_path":"photos/file_1.jpg","file_size":len(JPEG)}
        ])
        self.assertEqual(await bot.profile_photo(123),("image/jpeg",JPEG))
        bot.call.assert_any_await("getUserProfilePhotos",user_id=123,limit=1)
        bot.call.assert_any_await("getFile",file_id="medium")
        session.get.assert_called_once_with("https://api.telegram.org/file/bottest-token/photos/file_1.jpg",allow_redirects=False)

    async def test_invalid_paths_and_unavailable_photo(self):
        session=Mock()
        bot=Bot(session,"test-token","https://rakmarket.bothost.tech",None)
        bot.call=AsyncMock(side_effect=[{"photos":[[{"file_id":"x"}]]},{"file_path":"../other"}])
        self.assertIsNone(await bot.profile_photo(123))
        session.get.assert_not_called()
        bot.call=AsyncMock(return_value={"photos":[]})
        self.assertIsNone(await bot.profile_photo(123))

    async def test_non_image_and_oversize_responses(self):
        session=Mock();bot=Bot(session,"test-token","https://rakmarket.bothost.tech",None)
        for raw in (b"<svg>text</svg>",b"\xff\xd8\xff"+bytes(MAX_PHOTO_BYTES)):
            bot.call=AsyncMock(side_effect=[{"photos":[[{"file_id":"x"}]]},{"file_path":"photos/file_1.jpg"}])
            session.get.return_value=FakeResponse(raw)
            self.assertIsNone(await bot.profile_photo(123))
        self.assertIsNone(image_mime(b"<script>"))

    async def test_bounded_cache(self):
        bot=Mock();bot.profile_photo=AsyncMock(return_value=("image/jpeg",JPEG))
        cache=AvatarCache(bot,capacity=2)
        for _ in range(3): self.assertEqual(await cache.get(1),("image/jpeg",JPEG))
        self.assertEqual(bot.profile_photo.await_count,1)
        await cache.get(2); await cache.get(3)
        self.assertEqual(len(cache.entries),2)
        self.assertNotIn(1,cache.entries)
