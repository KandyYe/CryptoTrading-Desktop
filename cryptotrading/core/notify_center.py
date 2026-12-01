# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""通知中心（F20b）：统一 send_notification(title, content, level)。

渠道：Telegram / 钉钉（Webhook + 加签）/ 微信（iLink 扫码绑定）。
凭据用 Fernet 加密存本地（CRYPTOTRADING_HOME/notify.enc.json，密钥 accounts.key），绝不入库。
HTTP 通过可注入的 http(method, url, json=None, headers=None) -> dict，便于测试。
"""
from __future__ import annotations
from ..i18n import tr

import base64
import hashlib
import hmac
import json
import logging
import threading
import time
import urllib.parse
import urllib.request
from cryptography.fernet import Fernet

from ..config import config_dir

log = logging.getLogger("cryptotrading.notify")
ILINK = "https://ilinkai.weixin.qq.com"
LEVELS = ("info", "warning", "error")
EVENTS = ("strategy_start", "strategy_stop", "strategy_error", "trade", "risk", "price_alert", "asset_change", "daily_report")
WECHAT_EXPIRED = (-14,)


def default_http(method, url, json_body=None, headers=None):
    data = json.dumps(json_body).encode() if json_body is not None else None
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode() or "{}")


def dingtalk_sign_url(webhook: str, secret: str, ts_ms: int | None = None) -> str:
    if not secret:
        return webhook
    ts = str(ts_ms or int(time.time() * 1000))
    sig = base64.b64encode(hmac.new(secret.encode(), f"{ts}\n{secret}".encode(), hashlib.sha256).digest()).decode()
    sep = "&" if "?" in webhook else "?"
    return f"{webhook}{sep}timestamp={ts}&sign={urllib.parse.quote_plus(sig)}"


class NotifyConfig:
    """各渠道配置（加密落盘）。结构：{channel: {enabled, ...}, interval: 秒, events: [...]}"""

    def __init__(self, path=None, key_path=None):
        d = config_dir()
        self.path = path or d / "notify.enc.json"
        self.key_path = key_path or d / "accounts.key"
        if not self.key_path.exists():
            self.key_path.parent.mkdir(parents=True, exist_ok=True)
            self.key_path.write_bytes(Fernet.generate_key())
        self._f = Fernet(self.key_path.read_bytes())
        self.data = {"interval": 60, "events": list(EVENTS),
                     "telegram": {"enabled": False}, "dingtalk": {"enabled": False}, "wechat": {"enabled": False}}
        self.load()

    def load(self):
        try:
            self.data.update(json.loads(self._f.decrypt(self.path.read_bytes()).decode()))
        except Exception:
            pass

    def save(self):
        self.path.write_bytes(self._f.encrypt(json.dumps(self.data, ensure_ascii=False).encode()))

    def channel(self, name):
        return self.data.setdefault(name, {"enabled": False})

    def set_channel(self, name, **kw):
        self.channel(name).update(kw)
        self.save()


class NotifyCenter:
    def __init__(self, config: NotifyConfig | None = None, http=None, clock=time.time):
        self.cfg = config or NotifyConfig()
        self.http = http or default_http
        self.clock = clock
        self.pending: dict[str, list[str]] = {}
        self.last_sent: dict[str, float] = {}
        self.logs: list[str] = []
        self.wechat_expired = False
        self.on_wechat_expired = None
        self._lock = threading.Lock()

    # ---- 渠道发送（单条） ----
    def _send_telegram(self, text):
        c = self.cfg.channel("telegram")
        r = self.http("POST", f"https://api.telegram.org/bot{c['bot_token']}/sendMessage",
                      {"chat_id": c["chat_id"], "text": text})
        return bool(r.get("ok"))

    def _send_dingtalk(self, text):
        c = self.cfg.channel("dingtalk")
        r = self.http("POST", dingtalk_sign_url(c["webhook"], c.get("secret", "")),
                      {"msgtype": "text", "text": {"content": text}})
        return r.get("errcode", 0) == 0

    def _send_wechat(self, text):
        c = self.cfg.channel("wechat")
        base = c.get("baseurl") or ILINK
        body = {"msg": {"to_user_id": c.get("ilink_user_id", ""), "message_type": 2, "message_state": 2,
                        "context_token": c.get("context_token", ""),
                        "item_list": [{"type": 1, "text_item": {"text": text}}]}}
        r = self.http("POST", base + "/ilink/bot/sendmessage", body,
                      {"Authorization": "Bearer " + c.get("bot_token", ""), "AuthorizationType": "ilink_bot_token"})
        code = r.get("ret", r.get("errcode", 0)) or 0
        if code in WECHAT_EXPIRED:
            self.wechat_expired = True
            self.cfg.set_channel("wechat", enabled=False)
            log.warning("微信会话已过期，请重新扫码")
            self.logs.append(tr("微信会话已过期，请重新扫码"))
            if self.on_wechat_expired:
                self.on_wechat_expired(tr("微信会话已过期，请重新扫码"))
            return False
        if code:
            raise RuntimeError(f"wechat ret={code} {r.get('errmsg', '')}")
        return True

    SENDERS = {"telegram": "_send_telegram", "dingtalk": "_send_dingtalk", "wechat": "_send_wechat"}

    def send_channel(self, name: str, text: str, retries: int = 2) -> bool:
        fn = getattr(self, self.SENDERS[name])
        for i in range(retries + 1):
            try:
                if fn(text):
                    return True
            except Exception as e:  # noqa
                self.logs.append(tr('{v0} 发送失败({v1}): {v2}', v0=name, v1=i + 1, v2=e))
                log.warning("%s send failed: %s", name, e)
            if self.wechat_expired and name == "wechat":
                return False
        return False

    def test_send(self, name: str) -> bool:
        return self.send_channel(name, tr("CryptoTrading 测试消息：通知渠道连通正常"), retries=0)

    # ---- 统一入口（带间隔合并） ----
    @staticmethod
    def format(title, content, level):
        icon = {"info": "ℹ️", "warning": "⚠️", "error": "❌"}.get(level, "")
        return f"{icon}【{title}】{content}"

    def send_notification(self, title: str, content: str, level: str = "info", event: str | None = None, async_=False):
        if event and event not in self.cfg.data.get("events", EVENTS):
            return
        text = self.format(title, content, level)
        if async_:
            threading.Thread(target=self.send_notification, args=(title, content, level, event), daemon=True).start()
            return
        interval = float(self.cfg.data.get("interval", 60))
        for name in self.SENDERS:
            if not self.cfg.channel(name).get("enabled"):
                continue
            with self._lock:
                now = self.clock()
                if now - self.last_sent.get(name, -1e18) < interval:
                    self.pending.setdefault(name, []).append(text)
                    continue
                msgs = self.pending.pop(name, []) + [text]
                self.last_sent[name] = now
            self.send_channel(name, "\n".join(msgs) if len(msgs) > 1 else msgs[0])

    def flush(self):
        """到期后把暂存的消息合并发出（由定时器调用）。"""
        for name in list(self.pending):
            if not self.cfg.channel(name).get("enabled"):
                self.pending.pop(name, None)
                continue
            with self._lock:
                if self.clock() - self.last_sent.get(name, -1e18) < float(self.cfg.data.get("interval", 60)):
                    continue
                msgs = self.pending.pop(name, [])
                self.last_sent[name] = self.clock()
            if msgs:
                self.send_channel(name, tr('（合并 {v0} 条）\n', v0=len(msgs)) + "\n".join(msgs))

    # ---- 微信扫码绑定 ----
    def wechat_get_qrcode(self):
        r = self.http("GET", ILINK + "/ilink/bot/get_bot_qrcode?bot_type=3")
        return r.get("qrcode", ""), r.get("qrcode_img_content", "")

    def wechat_bind(self, on_qr=None, max_refresh: int = 3, poll_s: float = 2.0, max_polls: int = 120, sleep=time.sleep) -> bool:
        """轮询 wait→scaned→confirmed；expired 自动刷新二维码最多 max_refresh 次。"""
        refreshes = 0
        qr, img = self.wechat_get_qrcode()
        if on_qr:
            on_qr(img or qr)
        for _ in range(max_polls):
            r = self.http("GET", ILINK + "/ilink/bot/get_qrcode_status?qrcode=" + urllib.parse.quote(qr))
            st = r.get("status", "wait")
            if st == "confirmed":
                self.cfg.set_channel("wechat", enabled=True, bot_token=r.get("bot_token", ""),
                                     ilink_bot_id=r.get("ilink_bot_id", ""), ilink_user_id=r.get("ilink_user_id", ""),
                                     baseurl=r.get("baseurl") or ILINK, context_token="")
                self.wechat_expired = False
                return True
            if st == "expired":
                if refreshes >= max_refresh:
                    return False
                refreshes += 1
                qr, img = self.wechat_get_qrcode()
                if on_qr:
                    on_qr(img or qr)
            sleep(poll_s)
        return False

    def wechat_unbind(self):
        self.cfg.data["wechat"] = {"enabled": False}
        self.cfg.save()
        self.wechat_expired = False


_center: NotifyCenter | None = None


def get_center() -> NotifyCenter:
    global _center
    if _center is None:
        _center = NotifyCenter()
    return _center


def send_notification(title, content, level="info", event=None):
    get_center().send_notification(title, content, level, event, async_=True)
