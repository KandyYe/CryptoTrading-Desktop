# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from qfluentwidgets import qconfig

from cryptotrading.config import cfg
from cryptotrading.core import disclaimer as d
from cryptotrading.ui import disclaimer_dialog as dd


def _reset():
    cfg.set(cfg.disclaimerAccepted, 0)
    cfg.set(cfg.liveRiskAck, False)


def test_first_run_shows_then_not(qapp, monkeypatch):
    _reset()
    calls = []
    monkeypatch.setattr(dd, "show_disclaimer", lambda p=None, r=True: calls.append(1) or True)
    assert dd.ensure_disclaimer() is True
    assert len(calls) == 1 and not d.needs_disclaimer(cfg)
    assert dd.ensure_disclaimer() is True
    assert len(calls) == 1


def test_version_bump_reshows(qapp, monkeypatch):
    _reset()
    d.accept_disclaimer(cfg)
    monkeypatch.setattr(d, "DISCLAIMER_VERSION", d.DISCLAIMER_VERSION + 1)
    assert d.needs_disclaimer(cfg)


def test_reject_exits(qapp, monkeypatch):
    _reset()
    monkeypatch.setattr(dd, "show_disclaimer", lambda p=None, r=True: False)
    assert dd.ensure_disclaimer() is False
    assert d.needs_disclaimer(cfg)


def test_dialog_requires_checkbox(qapp):
    dlg = dd.DisclaimerDialog(None, True)
    assert not dlg.okBtn.isEnabled()
    dlg.agreeBox.setChecked(True)
    assert dlg.okBtn.isEnabled()
    view = dd.DisclaimerDialog(None, False)
    assert view.agreeBox.isHidden()


def test_live_ack(qapp, monkeypatch):
    _reset()
    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    monkeypatch.delenv("CRYPTOTRADING_DEMO", raising=False)

    class Fake:
        DialogCode = dd.LiveRiskDialog.DialogCode
        def __init__(self, p=None): pass
        def exec(self): return self.DialogCode.Accepted
    monkeypatch.setattr(dd, "LiveRiskDialog", Fake)
    assert dd.confirm_live_risk() is True
    assert not d.needs_live_ack(cfg)
