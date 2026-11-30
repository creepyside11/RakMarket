from .servers import canonical_server
import hashlib
import hmac
import json
import re
import time
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qsl


class UserError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def authenticate(init_data, token, now=None):
    if not init_data or len(init_data) > 16384:
        raise UserError("Откройте приложение через Telegram.", 401)
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
        if len(dict(pairs)) != len(pairs):
            raise ValueError()
        data = dict(pairs)
        claimed = data.pop("hash")
        if not re.fullmatch(r"[0-9a-f]{64}", claimed):
            raise ValueError()
        check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        expected = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, claimed):
            raise ValueError()
        now = time.time() if now is None else now
        age = now - int(data["auth_date"])
        if age > 86400 or age < -60:
            raise ValueError()
        user = json.loads(data["user"])
        if type(user.get("id")) is not int or not 0 < user["id"] < 2**63:
            raise ValueError()
        username = user.get("username", "")
        if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,32}", username):
            username = ""
        name = str(user.get("first_name", "Пользователь"))[:100]
        return {"id": user["id"], "name": name, "username": username}
    except (KeyError, ValueError, TypeError, AttributeError):
        raise UserError("Сессия Telegram недействительна. Откройте Mini App заново.", 401) from None


def money(value, minimum=1, maximum=100_000_000):
    # Integers are kopecks internally, all public inputs are decimal rubles.
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise UserError("Укажите сумму в рублях, не более двух знаков после запятой.")
    raw = str(value).strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", raw):
        raise UserError("Некорректная сумма.")
    try:
        amount = int(Decimal(raw) * 100)
    except InvalidOperation:
        raise UserError("Некорректная сумма.") from None
    if not minimum <= amount <= maximum:
        raise UserError(f"Сумма должна быть от {minimum / 100:g} до {maximum / 100:g} ₽.")
    return amount


def rubles(kopecks):
    return f"{kopecks // 100}.{kopecks % 100:02d}"


def integer(value, label, low, high):
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]{1,15}", str(value)):
        raise UserError(f"Некорректное поле: {label}.")
    n = int(value)
    if not low <= n <= high:
        raise UserError(f"{label}: от {low} до {high}.")
    return n


def field(data, key, label, minimum, maximum):
    value = data.get(key, "")
    if not isinstance(value, str):
        raise UserError(f"Некорректное поле: {label}.")
    value = value.strip()
    if not minimum <= len(value) <= maximum:
        raise UserError(f"{label}: от {minimum} до {maximum} символов.")
    return value


def listing_fields(data):
    if data.get("ownership") is not True:
        raise UserError("Подтвердите право владения и разрешённость передачи аккаунта.")
    server=canonical_server(field(data,"server","Сервер",1,60))
    if server is None:
        raise UserError("Выберите сервер из списка.")
    return {
        "title": field(data, "title", "Название", 3, 100),
        "description": field(data, "description", "Описание", 10, 1800),
        "server": server,
        "nickname": field(data, "nickname", "Игровой ник", 1, 80),
        "level": integer(data.get("level"), "Уровень", 1, 10000),
        "game_money": integer(data.get("game_money"), "Игровые деньги", 0, 999_999_999_999),
        "price": money(data.get("price"), 100, 100_000_000),
    }


def validate_invoice(invoice, deposit):
    try:
        return (
            int(invoice["invoice_id"]) == deposit["invoice_id"]
            and invoice["status"] == "paid"
            and invoice["currency_type"] == "fiat"
            and invoice["fiat"] == "RUB"
            and Decimal(str(invoice["amount"])) == Decimal(rubles(deposit["amount"]))
            and invoice.get("payload") == str(deposit["id"])
        )
    except (KeyError, ValueError, TypeError, InvalidOperation):
        return False
