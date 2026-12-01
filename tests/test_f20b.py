# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core.notify_center import NotifyCenter, NotifyConfig, dingtalk_sign_url


def mk(tmp_path, http, clock=None):
    cfg = NotifyConfig(tmp_path / "n.enc.json", tmp_path / "k.key")
    return NotifyCenter(cfg, http, clock or (lambda: 1000.0)), cfg


def test_encrypted_and_telegram_dingtalk(tmp_path):
    calls = []
    def http(m, u, b=None, h=None):
        calls.append((u, b)); return {"ok": True, "errcode": 0}
    c, cfg = mk(tmp_path, http)
    cfg.set_channel("telegram", enabled=True, bot_token="SECRET123", chat_id="1")
    cfg.set_channel("dingtalk", enabled=True, webhook="https://x/robot?access_token=a", secret="s")
    assert b"SECRET123" not in cfg.path.read_bytes()
    c.send_notification("t", "hi", "warning")
    assert len(calls) == 2 and "sign=" in calls[1][0] and "SECRET123" in calls[0][0]


def test_merge_interval(tmp_path):
    sent = []; now = [1000.0]
    c, cfg = mk(tmp_path, lambda m, u, b=None, h=None: sent.append(b) or {"ok": True}, lambda: now[0])
    cfg.set_channel("telegram", enabled=True, bot_token="x", chat_id="1")
    c.send_notification("a", "1"); c.send_notification("b", "2"); c.send_notification("c", "3")
    assert len(sent) == 1 and len(c.pending["telegram"]) == 2
    now[0] += 61; c.flush()
    assert len(sent) == 2 and "合并 2 条" in sent[1]["text"]


def test_retry_and_event_filter(tmp_path):
    n = [0]
    def http(m, u, b=None, h=None):
        n[0] += 1
        if n[0] < 3: raise OSError("x")
        return {"ok": True}
    c, cfg = mk(tmp_path, http)
    cfg.set_channel("telegram", enabled=True, bot_token="x", chat_id="1")
    cfg.data["events"] = ["trade"]
    c.send_notification("a", "b", event="risk"); assert n[0] == 0
    c.send_notification("a", "b", event="trade"); assert n[0] == 3


def test_wechat_bind_and_expire(tmp_path):
    seq = iter([{"status": "wait"}, {"status": "scaned"}, {"status": "expired"},
                {"status": "confirmed", "bot_token": "T", "ilink_bot_id": "b", "ilink_user_id": "u", "baseurl": "https://new"}])
    qrs = []
    def http(m, u, b=None, h=None):
        if "get_bot_qrcode" in u: return {"qrcode": "Q", "qrcode_img_content": "img"}
        if "get_qrcode_status" in u: return next(seq)
        return {"ret": -14}
    c, cfg = mk(tmp_path, http)
    assert c.wechat_bind(on_qr=qrs.append, sleep=lambda s: None)
    assert len(qrs) == 2 and cfg.channel("wechat")["baseurl"] == "https://new"
    got = []; c.on_wechat_expired = got.append
    assert not c.send_channel("wechat", "x")
    assert c.wechat_expired and got and not cfg.channel("wechat")["enabled"]


def test_sign():
    assert "timestamp=1&sign=" in dingtalk_sign_url("https://a?b=1", "s", 1)
    assert dingtalk_sign_url("https://a", "") == "https://a"
