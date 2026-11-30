from urllib.parse import urlparse
import aiohttp
from .security import UserError, rubles


class CryptoPay:
    def __init__(self, session, token, testnet):
        self.session = session
        self.token = token
        self.base = "https://testnet-pay.crypt.bot/api" if testnet else "https://pay.crypt.bot/api"

    async def call(self, method, **params):
        try:
            async with self.session.post(f"{self.base}/{method}", json=params,
                    headers={"Crypto-Pay-API-Token": self.token}) as response:
                if response.status != 200:
                    raise UserError("Crypto Pay временно недоступен. Попробуйте позже.", 503)
                result = await response.json()
                if not result.get("ok"):
                    raise UserError("Crypto Pay отклонил запрос. Попробуйте позже.", 503)
                return result["result"]
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError):
            raise UserError("Не удалось связаться с Crypto Pay. Попробуйте позже.", 503) from None

    async def create_invoice(self, deposit):
        result = await self.call("createInvoice",
            currency_type="fiat", fiat="RUB", amount=rubles(deposit["amount"]),
            description="Пополнение баланса RakMarket", payload=str(deposit["id"]),
            allow_comments=False, allow_anonymous=False, expires_in=1800)
        try:
            url = result.get("bot_invoice_url") or result.get("pay_url")
            parsed = urlparse(url)
            if parsed.scheme != "https" or parsed.hostname not in {"t.me", "telegram.me"}:
                raise ValueError()
            return int(result["invoice_id"]), url
        except (ValueError, TypeError, KeyError, AttributeError):
            raise UserError("Crypto Pay вернул некорректный счёт.", 503) from None

    async def invoices(self, ids):
        result = await self.call("getInvoices", invoice_ids=",".join(str(i) for i in ids), count=len(ids))
        return result.get("items", [])
