# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import json

from qfluentwidgets import Theme, qconfig


def test_config_defaults_and_proxy(qapp, cv_home):
    from cryptotrading.config import cfg, config_path, load_config

    load_config()
    assert config_path().parent == cv_home
    assert cfg.get(cfg.defaultExchange) == "okx"
    assert cfg.get(cfg.useTestnet) is True
    assert cfg.proxy_url() is None

    qconfig.set(cfg.proxyEnabled, True)
    qconfig.set(cfg.proxyType, "socks5")
    qconfig.set(cfg.proxyHost, " socks5://10.0.0.2/ ")
    qconfig.set(cfg.proxyPort, 1080)
    assert cfg.proxy_url() == "socks5://10.0.0.2:1080"

    data = json.loads(config_path().read_text(encoding="utf-8"))
    assert data["Network"]["ProxyEnabled"] is True
    assert data["Network"]["ProxyPort"] == 1080
    qconfig.set(cfg.proxyEnabled, False)


def test_invalid_values_corrected(qapp):
    from cryptotrading.config import cfg

    qconfig.set(cfg.proxyPort, 99999)
    assert cfg.get(cfg.proxyPort) == 65535
    qconfig.set(cfg.defaultExchange, "ftx")
    assert cfg.get(cfg.defaultExchange) in ("binance", "okx", "bybit")
    qconfig.set(cfg.defaultExchange, "binance")


def test_no_secrets_in_config(qapp):
    from cryptotrading.config import cfg

    keys = json.dumps(cfg.toDict()).lower()
    for word in ("apikey", "secret", "passphrase"):
        assert word not in keys
