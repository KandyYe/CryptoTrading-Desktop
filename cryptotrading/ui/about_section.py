# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""关于/捐赠区（F26g）：第三方许可、反馈、捐赠地址卡片（本地二维码 + 复制）。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, CardWidget, FluentIcon as FIF, InfoBar,
                            InfoBarPosition, PushButton, PushSettingCard, SettingCard)

from .. import donate, edition
from ..i18n import tr


def qr_pixmap(text: str, size: int = 132) -> QPixmap:
    m = donate.qr_matrix(text)
    n = len(m)
    img = QImage(n + 2, n + 2, QImage.Format.Format_RGB32)
    img.fill(QColor("white"))
    for y, row in enumerate(m):
        for x, v in enumerate(row):
            if v:
                img.setPixelColor(x + 1, y + 1, QColor("black"))
    return QPixmap.fromImage(img).scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.FastTransformation)


class DonateCard(CardWidget):
    def __init__(self, coin, net, addr, parent=None):
        super().__init__(parent)
        self.address = addr
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(16)
        self.qr = QLabel(self)
        self.qr.setPixmap(qr_pixmap(addr))
        self.qr.setFixedSize(132, 132)
        lay.addWidget(self.qr)
        col = QVBoxLayout()
        col.setSpacing(6)
        self.title = BodyLabel(f"{coin} · {net}", self)
        self.addrLabel = CaptionLabel(addr, self)
        self.addrLabel.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.addrLabel.setWordWrap(True)
        self.copyBtn = PushButton(tr("复制地址"), self, FIF.COPY)
        self.copyBtn.clicked.connect(self.copy)
        col.addWidget(self.title)
        col.addWidget(self.addrLabel)
        col.addWidget(self.copyBtn, 0, Qt.AlignmentFlag.AlignLeft)
        col.addStretch(1)
        lay.addLayout(col, 1)

    def copy(self):
        QGuiApplication.clipboard().setText(self.address)
        InfoBar.success(tr("已复制"), self.address, duration=1800, position=InfoBarPosition.TOP, parent=self.window())


class DonateSection(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.cards = []
        items = donate.active_addresses()
        if not items:
            self.emptyLabel = BodyLabel(tr("暂未开放"), self)
            lay.addWidget(self.emptyLabel)
            return
        self.warnLabel = BodyLabel(tr("请确认网络一致，转错链无法找回"), self)
        self.warnLabel.setStyleSheet("color:#F5922F;font-weight:600;")
        lay.addWidget(self.warnLabel)
        for c, n, a in items:
            card = DonateCard(c, n, a, self)
            self.cards.append(card)
            lay.addWidget(card)


def add_about_cards(group, parent):
    """向「关于」分组追加：源码、反馈、第三方组件。返回创建的卡片列表。"""
    url = f"https://github.com/{edition.RELEASE_REPO}"
    ed = tr("精简版") if not edition.builtin_strategies_enabled() else tr("完整版")
    out = []
    from .. import COPYRIGHT
    cpr = SettingCard(FIF.CERTIFICATE, tr("版权"), COPYRIGHT, parent)
    edc = SettingCard(FIF.TAG, tr("版本类型"), ed, parent)
    src = PushSettingCard(tr("打开"), FIF.GITHUB, tr("源码与许可"),
                          tr("GPLv3 开源，源码地址：") + url, parent)
    src.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
    fb = PushSettingCard(tr("反馈"), FIF.FEEDBACK, tr("问题反馈"), tr("在 GitHub Issues 提交问题或建议"), parent)
    fb.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url + "/issues")))
    items = [f"{n} ({l})" for n, l in donate.THIRD_PARTY]
    half = (len(items) + 1) // 2
    tp = SettingCard(FIF.DOCUMENT, tr("第三方组件"),
                     " · ".join(items[:half]) + "\n" + " · ".join(items[half:]), parent)
    tp.contentLabel.setWordWrap(False)
    tp.setFixedHeight(88)
    for c in (cpr, edc, src, fb, tp):
        group.addSettingCard(c)
        out.append(c)
    return out
