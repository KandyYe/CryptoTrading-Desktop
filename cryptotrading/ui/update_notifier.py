# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""检查更新的界面部分（F26f）：后台线程请求，有新版本时右下角 InfoBar。"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Qt
from PySide6.QtGui import QDesktopServices
from qfluentwidgets import InfoBar, InfoBarPosition, PushButton

from ..config import cfg
from ..core import update_check
from ..i18n import tr


class _Bridge(QObject):
    done = Signal(object, bool)


def show_update(parent, info: dict):
    bar = InfoBar.info(tr("发现新版本 v{v}").format(v=info["version"]), info["notes"] or "", duration=-1,
                       position=InfoBarPosition.BOTTOM_RIGHT, parent=parent, orient=Qt.Orientation.Vertical)
    for text, fn in ((tr("下载"), lambda: (QDesktopServices.openUrl(QUrl(info["url"])), bar.close())),
                     (tr("忽略此版本"), lambda: (cfg.set(cfg.updateIgnored, info["version"]), bar.close())),
                     (tr("稍后"), bar.close)):
        b = PushButton(text)
        b.clicked.connect(fn)
        bar.addWidget(b)
    return bar


def run_check(parent, force: bool = False, fetcher=None):
    """后台检查；force=True 时无视开关/频率并在无新版时提示。"""
    br = _Bridge(parent)
    kw = {"fetcher": fetcher} if fetcher else {}

    def work():
        try:
            r = update_check.check(cfg, force=force, **kw)
        except Exception:  # noqa: BLE001
            r = None
        br.done.emit(r, force)

    def on_done(info, f):
        if info:
            show_update(parent, info)
        elif f:
            InfoBar.success(tr("已是最新版本"), "", duration=3000, position=InfoBarPosition.BOTTOM_RIGHT, parent=parent)

    br.done.connect(on_done)
    threading.Thread(target=work, daemon=True).start()
    return br


def schedule_startup_check(window, delay_ms: int = 10000):
    QTimer.singleShot(delay_ms, lambda: setattr(window, "_update_bridge", run_check(window)))
