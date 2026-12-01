# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""首次启动免责声明与实盘风险确认（F26e）。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget
from qfluentwidgets import PrimaryPushButton, PushButton, isDarkTheme

from ..core.disclaimer import accept_disclaimer, ack_live, needs_disclaimer, needs_live_ack
from ..i18n import tr
from .themed_dialog import ThemedDialog

def points() -> list[str]:
    return [
        tr("本软件免费开源（GPLv3），仅供学习与辅助看盘，不构成任何投资建议。"),
        tr("加密货币交易风险极高：实盘下单、机器人、跟单可能造成全部本金损失，责任由用户自负，建议先使用模拟盘。"),
        tr("API Key 只在本机加密保存，不上传任何服务器，软件不收集任何数据；建议只开交易权限、不开提现权限，并绑定 IP。"),
        tr("请遵守所在地法律法规：部分国家和地区禁止或限制加密货币交易，请自行确认合规。"),
        tr("作者不对软件缺陷或使用本软件造成的任何损失负责。"),
    ]


def _fg() -> str:
    return "#e8eaed" if isDarkTheme() else "#202124"


class DisclaimerDialog(ThemedDialog):
    def __init__(self, parent=None, require_accept: bool = True):
        super().__init__(tr("免责声明与风险提示"), parent, "disclaimerDialog")
        self.require_accept = require_accept
        self.resize(560, 460)
        fg = _fg()
        title = QLabel(tr("使用前请仔细阅读"))
        title.setStyleSheet(f"font-size:18px;font-weight:600;color:{fg};")
        self.bodyLayout.addWidget(title)
        self.bodyLayout.addSpacing(6)
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(10)
        for i, t in enumerate(points(), 1):
            lb = QLabel(f"{i}. {t}")
            lb.setWordWrap(True)
            lb.setStyleSheet(f"font-size:14px;color:{fg};")
            lay.addWidget(lb)
        lay.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.Shape.NoFrame)
        sc.setWidget(box)
        sc.setStyleSheet("QScrollArea{background:transparent;}QScrollArea>QWidget>QWidget{background:transparent;}")
        self.bodyLayout.addWidget(sc, 1)
        row = QHBoxLayout()
        self.agreeBox = QCheckBox(tr("我已阅读并同意"))
        self.agreeBox.setStyleSheet(f"color:{fg};font-size:14px;")
        row.addWidget(self.agreeBox)
        row.addStretch(1)
        if require_accept:
            self.rejectBtn = PushButton(tr("拒绝并退出"))
            self.rejectBtn.clicked.connect(self.reject)
            self.okBtn = PrimaryPushButton(tr("同意并继续"))
            self.okBtn.setEnabled(False)
            self.agreeBox.toggled.connect(self.okBtn.setEnabled)
            self.okBtn.clicked.connect(self.accept)
            row.addWidget(self.rejectBtn)
            row.addWidget(self.okBtn)
        else:
            self.agreeBox.hide()
            self.okBtn = PrimaryPushButton(tr("关闭"))
            self.okBtn.clicked.connect(self.accept)
            row.addWidget(self.okBtn)
        self.bodyLayout.addLayout(row)
        self.apply_dialog_theme()


class LiveRiskDialog(ThemedDialog):
    def __init__(self, parent=None):
        super().__init__(tr("实盘风险确认"), parent, "liveRiskDialog")
        self.resize(460, 240)
        fg = _fg()
        msg = QLabel(tr("你正在添加实盘（非模拟盘）API Key。实盘下单、机器人与跟单可能造成全部本金损失，"
                        "请只开交易权限、关闭提现权限并绑定 IP；建议先用模拟盘测试。"))
        msg.setWordWrap(True)
        msg.setStyleSheet(f"font-size:14px;color:{fg};")
        self.bodyLayout.addWidget(msg, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        c = PushButton(tr("取消"))
        c.clicked.connect(self.reject)
        self.okBtn = PrimaryPushButton(tr("我已了解，继续"))
        self.okBtn.clicked.connect(self.accept)
        row.addWidget(c)
        row.addWidget(self.okBtn)
        self.bodyLayout.addLayout(row)
        self.apply_dialog_theme()


def show_disclaimer(parent=None, require_accept: bool = True) -> bool:
    dlg = DisclaimerDialog(parent, require_accept)
    return dlg.exec() == dlg.DialogCode.Accepted


def ensure_disclaimer(parent=None) -> bool:
    """未同意（或版本升级）则弹出；同意返回 True 并保存，拒绝返回 False。"""
    from ..config import cfg
    if not needs_disclaimer(cfg):
        return True
    if show_disclaimer(parent, True):
        accept_disclaimer(cfg)
        return True
    return False


def confirm_live_risk(parent=None) -> bool:
    """首次添加实盘 Key 时确认一次；演示/离屏环境直接通过。"""
    from ..config import cfg
    if not needs_live_ack(cfg):
        return True
    if os.environ.get("CRYPTOTRADING_DEMO") or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return True
    dlg = LiveRiskDialog(parent)
    if dlg.exec() == dlg.DialogCode.Accepted:
        ack_live(cfg)
        return True
    return False
