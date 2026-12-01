# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""免责声明（F26e）：版本号与同意状态。升级 DISCLAIMER_VERSION 会让所有用户重新确认。"""
from __future__ import annotations

DISCLAIMER_VERSION = 1


def needs_disclaimer(cfg) -> bool:
    try:
        return int(cfg.get(cfg.disclaimerAccepted)) < DISCLAIMER_VERSION
    except Exception:  # noqa: BLE001
        return True


def accept_disclaimer(cfg) -> None:
    cfg.set(cfg.disclaimerAccepted, DISCLAIMER_VERSION)


def needs_live_ack(cfg) -> bool:
    return not bool(cfg.get(cfg.liveRiskAck))


def ack_live(cfg) -> None:
    cfg.set(cfg.liveRiskAck, True)
