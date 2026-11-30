import os
from dataclasses import dataclass
from urllib.parse import quote, urlparse


@dataclass(frozen=True)
class Config:
    bot_token: str
    crypto_token: str
    db_url: str
    web_url: str
    port: int
    crypto_testnet: bool
    admin_ids: frozenset[int]
    require_moderation: bool

    @property
    def payments_enabled(self):
        return self.crypto_testnet or bool(self.admin_ids)

    @classmethod
    def load(cls):
        env = os.environ
        token = env.get("BOT_TOKEN") or env.get("TELEGRAM_BOT_TOKEN") or env.get("API_TOKEN")
        crypto = env.get("CRYPTO_PAY_TOKEN") or env.get("CRYPTO_BOT_TOKEN")
        db = env.get("DATABASE_URL") or env.get("POSTGRES_URL")
        if not db:
            host = env.get("POSTGRES_HOST") or env.get("PGHOST")
            user = env.get("POSTGRES_USER") or env.get("PGUSER")
            pw = env.get("POSTGRES_PASSWORD") or env.get("PGPASSWORD")
            name = env.get("POSTGRES_DB") or env.get("PGDATABASE")
            port = env.get("POSTGRES_PORT") or env.get("PGPORT") or "5432"
            if all((host, user, pw, name)):
                db = f"postgresql://{quote(user, safe='')}:{quote(pw, safe='')}@{host}:{port}/{quote(name, safe='')}"
        if not token or not crypto or not db:
            raise RuntimeError("Required: BOT_TOKEN, CRYPTO_PAY_TOKEN, DATABASE_URL or PostgreSQL variables")
        admin_ids = frozenset(int(v.strip()) for v in env.get("ADMIN_IDS", "").split(",") if v.strip())
        network = env.get("CRYPTO_PAY_TESTNET", "0").strip()
        if network not in {"0", "1"}:
            raise RuntimeError("CRYPTO_PAY_TESTNET must be 0 (production) or 1 (testnet)")
        testnet = network == "1"
        moderation = env.get("REQUIRE_MODERATION", "0" if testnet else "1") == "1"
        web_url = env.get("WEB_APP_URL", "https://rakmarket.bothost.tech").rstrip("/")
        parsed = urlparse(web_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise RuntimeError("WEB_APP_URL must be an HTTPS base URL")
        return cls(token, crypto, db, web_url, int(env.get("PORT", "3000")),
                   testnet, admin_ids, moderation)
