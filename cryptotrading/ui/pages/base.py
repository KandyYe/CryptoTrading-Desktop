# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QVBoxLayout
from qfluentwidgets import BodyLabel
from ..theme import PAGE_MARGINS, page_title


class PlaceholderPage(QFrame):
    """功能尚未实现的页面占位，后续功能逐步替换。"""

    def __init__(self, object_name: str, title: str, desc: str, parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*PAGE_MARGINS)
        lay.setSpacing(8)
        self.titleLabel = page_title(title, self)
        self.descLabel = BodyLabel(desc, self)
        self.descLabel.setWordWrap(True)
        lay.addWidget(self.titleLabel)
        lay.addWidget(self.descLabel)
        lay.addStretch(1)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)
