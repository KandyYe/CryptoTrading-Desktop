# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""可键入的数值输入框：LineEdit + 数字校验器，兼容 SpinBox 常用接口（value/setValue/valueChanged）。"""
from __future__ import annotations

from PySide6.QtCore import QLocale, Qt, Signal
from PySide6.QtGui import QDoubleValidator, QIntValidator
from qfluentwidgets import LineEdit


class NumEdit(LineEdit):
    valueChanged = Signal(float)

    def __init__(self, parent=None, decimals=2, suffix=""):
        super().__init__(parent)
        self._dec, self._suffix, self._v = decimals, suffix, 0.0
        self._lo, self._hi = 0.0, 1e12
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._apply_validator()
        self.textEdited.connect(self._on_edited)
        self.editingFinished.connect(self._commit)
        self.setValue(0)

    def _apply_validator(self):
        if self._dec <= 0:
            v = QIntValidator(int(self._lo), int(min(self._hi, 2**31 - 1)), self)
        else:
            v = QDoubleValidator(self._lo, self._hi, self._dec, self)
            v.setNotation(QDoubleValidator.StandardNotation)
            v.setLocale(QLocale(QLocale.C))
        self.setValidator(v)

    def setRange(self, lo, hi):
        self._lo, self._hi = float(lo), float(hi)
        self._apply_validator()

    def setDecimals(self, n):
        self._dec = n
        self._apply_validator()

    def setSuffix(self, s):
        self._suffix = s
        self.setValue(self._v)

    def setSymbolVisible(self, *_):
        pass

    def _parse(self, txt: str):
        t = txt.replace(self._suffix, "").replace(",", "").strip() if self._suffix else txt.replace(",", "").strip()
        try:
            return float(t) if t else 0.0
        except ValueError:
            return None

    def _on_edited(self, txt):
        v = self._parse(txt)
        if v is not None:
            self._v = v
            self.valueChanged.emit(v)

    def value(self) -> float:
        v = self._parse(self.text())
        return self._v if v is None else v

    def setValue(self, v):
        self._v = float(v)
        self.setText(f"{self._v:.{self._dec}f}{self._suffix}")
        self.valueChanged.emit(self._v)

    def _commit(self):
        v = self._parse(self.text())
        if v is not None:
            self._v = v
        self.setText(f"{self._v:.{self._dec}f}{self._suffix}")
        self.valueChanged.emit(self._v)
