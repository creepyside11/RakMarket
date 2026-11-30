import os
import unittest
from unittest.mock import patch
from rakmarket.config import Config
from rakmarket.crypto import CryptoPay

ENV={"BOT_TOKEN":"123:test","CRYPTO_PAY_TOKEN":"dummy","DATABASE_URL":"postgresql://localhost/test"}

class ConfigTest(unittest.TestCase):
    def test_live_by_default(self):
        with patch.dict(os.environ,ENV|{"ADMIN_IDS":"123"},clear=True):
            cfg=Config.load()
            self.assertFalse(cfg.crypto_testnet)
            self.assertTrue(cfg.payments_enabled)
            self.assertTrue(cfg.require_moderation)
            self.assertEqual(CryptoPay(None,cfg.crypto_token,cfg.crypto_testnet).base,"https://pay.crypt.bot/api")

    def test_no_admin_pauses_live_payments_not_app(self):
        with patch.dict(os.environ,ENV,clear=True):
            cfg=Config.load()
            self.assertFalse(cfg.crypto_testnet)
            self.assertFalse(cfg.payments_enabled)

    def test_testnet_explicit(self):
        with patch.dict(os.environ,ENV|{"CRYPTO_PAY_TESTNET":"1"},clear=True):
            cfg=Config.load()
            self.assertTrue(cfg.crypto_testnet)
            self.assertTrue(cfg.payments_enabled)
            self.assertEqual(CryptoPay(None,cfg.crypto_token,cfg.crypto_testnet).base,"https://testnet-pay.crypt.bot/api")

    def test_invalid_mode(self):
        with patch.dict(os.environ,ENV|{"CRYPTO_PAY_TESTNET":"yes"},clear=True):
            with self.assertRaises(RuntimeError):
                Config.load()
