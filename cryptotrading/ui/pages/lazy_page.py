# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""懒加载页面容器：导航里先放一个空壳，第一次打开（或首次被代码访问）时才创建真正的页面。

启动时只创建看盘等必需页面，其余页面按需创建，显著缩短启动时间。
- 打开未创建的页面：先显示“正在加载…”，下一帧再创建，切换动画不卡顿。
- 访问容器上不存在的属性（如 page.apply_theme、page.symbolActivated）会自动创建并转发到真实页面。
- when_built(cb)：页面创建后执行信号连接等初始化（已创建则立即执行）。
"""
from __future__ import annotations
from cryptotrading.i18n import tr

from typing import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QVBoxLayout, QWidget


class LazyPage(QWidget):
    def __init__(self, name: str, factory: Callable[[QWidget], QWidget], parent=None):
        self._page = None
        self._factory = factory
        self._callbacks: list[Callable] = []
        self._pending = False
        self._loading = None
        super().__init__(parent)
        self.setObjectName(name)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

    # ---- 状态 ----
    def is_built(self) -> bool:
        return self._page is not None

    def peek(self):
        """已创建则返回真实页面，否则 None（不会触发创建）。"""
        return self._page

    def page(self):
        """返回真实页面，未创建则立即创建。"""
        if self._page is None:
            page = self._factory(self)
            self._page = page
            if self._loading is not None:
                self._loading.hide()
                self._loading.deleteLater()
                self._loading = None
            self.layout().addWidget(page)
            cbs, self._callbacks = self._callbacks, []
            for cb in cbs:
                cb(page)
        return self._page

    def when_built(self, cb: Callable) -> None:
        if self._page is not None:
            cb(self._page)
        else:
            self._callbacks.append(cb)

    # ---- 首次显示：先画“正在加载”，下一帧再创建 ----
    def showEvent(self, e):
        super().showEvent(e)
        if self._page is None and not self._pending:
            self._pending = True
            self._show_loading()
            QTimer.singleShot(30, self._build_deferred)

    def _build_deferred(self):
        self._pending = False
        if self._page is None:
            self.page()

    def _show_loading(self):
        from qfluentwidgets import BodyLabel, IndeterminateProgressRing
        box = QWidget(self)
        v = QVBoxLayout(box)
        v.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ring = IndeterminateProgressRing(box)
        ring.setFixedSize(36, 36)
        tip = BodyLabel(tr("正在加载…"), box)
        v.addWidget(ring, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addWidget(tip, 0, Qt.AlignmentFlag.AlignHCenter)
        self.layout().addWidget(box)
        self._loading = box

    # ---- 属性转发到真实页面 ----
    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self.page(), name)
