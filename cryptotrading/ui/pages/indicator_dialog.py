# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17p/F17q 指标参数设置 UI：设置对话框（MessageBoxBase，随深浅主题）、色块按钮、顶栏指标面板、图例标签。"""
from __future__ import annotations
from ...i18n import tr

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, FluentIcon, MessageBoxBase, PushButton, RadioButton,
                            StrongBodyLabel, SubtitleLabel, SwitchButton, TransparentToolButton, isDarkTheme)

from ...core import indicator_settings as isx
from .num_edit import NumEdit


# ---------------- 色块按钮 ----------------
class ColorSwatch(QPushButton):
    colorChanged = Signal(str)

    def __init__(self, color: str, parent=None):
        super().__init__(parent)
        self.setFixedSize(36, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr("点击选择颜色"))
        self._color = color
        self.setColor(color)
        self.clicked.connect(self.pick)

    def color(self) -> str:
        return self._color

    def setColor(self, c: str):
        self._color = QColor(c).name()
        border = "#5c5f66" if isDarkTheme() else "#c8c8c8"
        self.setStyleSheet(f"QPushButton{{background:{self._color};border:1px solid {border};border-radius:4px;}}"
                           f"QPushButton:hover{{border:1px solid #888;}}")
        self.colorChanged.emit(self._color)

    def pick(self):
        dlg = QColorDialog(QColor(self._color), self.window())
        dlg.setWindowTitle(tr("选择颜色"))
        if isDarkTheme():   # 非原生对话框按主题配色，避免深色下白底
            dlg.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
            dlg.setStyleSheet("QWidget{background:#2b2b2b;color:#e6e8eb;}"
                              "QLineEdit,QSpinBox{background:#1f1f1f;border:1px solid #444;}"
                              "QPushButton{background:#3a3a3a;border:1px solid #555;padding:4px 12px;}")
        if dlg.exec():
            self.setColor(dlg.selectedColor().name())


def _int_edit(parent, v, lo=1, hi=500, width=80):
    e = NumEdit(parent, decimals=0)
    e.setRange(lo, hi)
    e.setValue(v)
    e.setFixedWidth(width)
    return e


def _float_edit(parent, v, lo, hi, dec=2, width=80):
    e = NumEdit(parent, decimals=dec)
    e.setRange(lo, hi)
    e.setValue(v)
    e.setFixedWidth(width)
    return e


# ---------------- 设置对话框 ----------------
class IndicatorSettingsDialog(MessageBoxBase):
    """单个指标的参数设置。确定时 validate() 读取输入框原文校验，通过后结果在 self.cfg。"""

    def __init__(self, key: str, parent=None, cfg: dict | None = None):
        super().__init__(parent)
        self.key = key
        self.cfg: dict | None = None
        self.setObjectName("indicatorSettingsDialog")
        self.titleLabel = SubtitleLabel(tr("{n} 参数设置", n=isx.TITLES[key]), self)
        self.viewLayout.addWidget(self.titleLabel)
        self.body = QWidget(self)
        self.bodyLayout = QVBoxLayout(self.body)
        self.bodyLayout.setContentsMargins(0, 0, 0, 0)
        self.bodyLayout.setSpacing(8)
        self.viewLayout.addWidget(self.body)
        self.errLabel = CaptionLabel("", self)
        self.errLabel.setTextColor(QColor("#d13438"), QColor("#ff99a4"))
        self.errLabel.hide()
        self.viewLayout.addWidget(self.errLabel)
        self.yesButton.setText(tr("确定"))
        self.cancelButton.setText(tr("取消"))
        self.resetBtn = PushButton(tr("恢复默认"), self.buttonGroup)
        self.resetBtn.clicked.connect(lambda: self._build(isx.defaults(key)))
        self.buttonLayout.insertWidget(0, self.resetBtn, 1, Qt.AlignmentFlag.AlignVCenter)
        self.widget.setMinimumWidth(460)
        self._build(cfg if cfg is not None else isx.settings().get(key))

    # 构建 / 重建表单
    def _clear(self):
        while self.bodyLayout.count():
            it = self.bodyLayout.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
            elif it.layout() is not None:
                _drop_layout(it.layout())

    def _build(self, cfg: dict):
        self._clear()
        self.errLabel.hide()
        self.paramEdits: dict[str, object] = {}
        self.lineRows: list[dict] = []
        self.listMode = self.key in isx.LIST_KEYS
        if not self.listMode:
            g = QGridLayout()
            g.setHorizontalSpacing(12)
            g.setVerticalSpacing(8)
            for r, (pk, label, kind, lo, hi) in enumerate(isx.PARAM_SPECS[self.key]):
                g.addWidget(BodyLabel(label, self.body), r, 0)
                v = cfg["params"][pk]
                if kind is bool:
                    w = SwitchButton(self.body)
                    w.setOnText(tr("开"))
                    w.setOffText(tr("关"))
                    w.setChecked(bool(v))
                elif kind is int:
                    w = _int_edit(self.body, v, lo, hi)
                else:
                    w = _float_edit(self.body, v, lo, hi, 2)
                w.setObjectName(f"param_{pk}")
                self.paramEdits[pk] = w
                g.addWidget(w, r, 1, Qt.AlignmentFlag.AlignLeft)
            self.bodyLayout.addLayout(g)
        self.bodyLayout.addWidget(StrongBodyLabel(tr("线条") if not self.listMode else tr("周期 / 颜色 / 显示"), self.body))
        self.linesBox = QVBoxLayout()
        self.linesBox.setSpacing(6)
        self.bodyLayout.addLayout(self.linesBox)
        for ln in cfg["lines"]:
            self._add_line_row(ln)
        if self.listMode:
            self.addBtn = PushButton(FluentIcon.ADD, tr("添加周期"), self.body)
            self.addBtn.clicked.connect(self._add_new_line)
            self.bodyLayout.addWidget(self.addBtn, 0, Qt.AlignmentFlag.AlignLeft)
        row = QHBoxLayout()
        row.addWidget(BodyLabel(tr("线宽"), self.body))
        self.widthEdit = _float_edit(self.body, cfg["width"], *isx.WIDTH_RANGE, 1)
        row.addWidget(self.widthEdit)
        row.addStretch(1)
        self.bodyLayout.addLayout(row)
        self._sync_add_btn()

    def _add_new_line(self):
        used = {int(r["period"].value()) for r in self.lineRows}
        nxt = next((p for p in (5, 10, 20, 30, 60, 120, 144, 250, 7, 14, 50) if p not in used), 1)
        self._add_line_row({"period": nxt, "color": isx.PALETTE[len(self.lineRows) % len(isx.PALETTE)],
                            "visible": True})

    def _add_line_row(self, ln: dict):
        roww = QWidget(self.body)
        h = QHBoxLayout(roww)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        r = {"widget": roww}
        if self.listMode:
            h.addWidget(BodyLabel(tr("周期"), roww))
            r["period"] = _int_edit(roww, ln["period"], *isx.PERIOD_RANGE)
            h.addWidget(r["period"])
        else:
            r["key"] = ln["key"]
            lab = BodyLabel(isx.LINE_NAMES.get(ln["key"], ln["key"]), roww)
            lab.setFixedWidth(90)
            h.addWidget(lab)
        r["color"] = ColorSwatch(ln["color"], roww)
        h.addWidget(r["color"])
        r["visible"] = CheckBox(tr("显示"), roww)
        r["visible"].setChecked(bool(ln.get("visible", True)))
        h.addWidget(r["visible"])
        if self.listMode:
            b = TransparentToolButton(FluentIcon.DELETE, roww)
            b.setToolTip(tr("删除该周期"))
            b.clicked.connect(lambda _=False, r=r: self._remove_row(r))
            r["del"] = b
            h.addWidget(b)
        h.addStretch(1)
        self.linesBox.addWidget(roww)
        self.lineRows.append(r)
        self._sync_add_btn()

    def _remove_row(self, r):
        if len(self.lineRows) <= 1:
            return
        self.lineRows.remove(r)
        self.linesBox.removeWidget(r["widget"])
        r["widget"].deleteLater()
        self._sync_add_btn()

    def _sync_add_btn(self):
        if getattr(self, "addBtn", None) is not None and self.listMode:
            try:
                self.addBtn.setEnabled(len(self.lineRows) < isx.MAX_LINES)
            except RuntimeError:
                pass
        for r in self.lineRows:
            if "del" in r:
                r["del"].setEnabled(len(self.lineRows) > 1)

    # 读取 + 校验
    def collect(self) -> dict:
        """读取输入框原文（不经 NumEdit 的回退值），供 indicator_settings.validate 校验。"""
        params = {}
        for pk, w in self.paramEdits.items():
            params[pk] = w.isChecked() if isinstance(w, SwitchButton) else w.text().strip()
        lines = []
        for r in self.lineRows:
            item = {"color": r["color"].color(), "visible": r["visible"].isChecked()}
            item.update({"period": r["period"].text().strip()} if self.listMode else {"key": r["key"]})
            lines.append(item)
        return {"params": params, "lines": lines, "width": self.widthEdit.text().strip()}

    def validate(self) -> bool:
        try:
            self.cfg = isx.validate(self.key, self.collect())
        except ValueError as e:
            self.cfg = None
            self.errLabel.setText(tr("输入有误：{e}", e=e))
            self.errLabel.show()
            return False
        self.errLabel.hide()
        return True


def _drop_layout(lay):
    while lay.count():
        it = lay.takeAt(0)
        if it.widget() is not None:
            it.widget().deleteLater()
        elif it.layout() is not None:
            _drop_layout(it.layout())


# ---------------- 顶栏“指标”面板 ----------------
class IndicatorMenu(QFrame):
    """弹出面板：主图指标可多选（复选框），副图单选；每项右侧齿轮打开参数设置；底部“全部恢复默认”。"""

    def __init__(self, owner):
        super().__init__(owner, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.owner = owner
        self.setObjectName("indicatorMenu")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(4)
        self.checks: dict[str, CheckBox] = {}
        self.radios: dict[str, RadioButton] = {}
        self.gears: dict[str, TransparentToolButton] = {}
        lay.addWidget(StrongBodyLabel(tr("主图指标（可多选）"), self))
        for k in isx.MAIN_KEYS:
            cb = CheckBox(isx.TITLES[k], self)
            cb.clicked.connect(lambda on, k=k: owner.set_main_enabled(k, on))
            self.checks[k] = cb
            lay.addLayout(self._row(k, cb))
        lay.addSpacing(6)
        lay.addWidget(StrongBodyLabel(tr("副图指标"), self))
        for k in isx.SUB_KEYS:
            rb = RadioButton(isx.TITLES[k], self)
            rb.clicked.connect(lambda _=False, k=k: owner.set_sub_indicator(k))
            self.radios[k] = rb
            lay.addLayout(self._row(k, rb))
        lay.addSpacing(6)
        self.resetAllBtn = PushButton(tr("全部恢复默认"), self)
        self.resetAllBtn.setToolTip(tr("所有指标参数恢复默认（所有图表同步）"))
        self.resetAllBtn.clicked.connect(lambda: isx.settings().reset())
        lay.addWidget(self.resetAllBtn)
        self.sync()

    def _row(self, k, w):
        h = QHBoxLayout()
        h.setSpacing(8)
        h.addWidget(w, 1)
        g = TransparentToolButton(FluentIcon.SETTING, self)
        g.setFixedSize(28, 28)
        g.setToolTip(tr("{n} 参数设置", n=isx.display_name(k)))
        g.clicked.connect(lambda _=False, k=k: self._open(k))
        self.gears[k] = g
        h.addWidget(g)
        return h

    def _open(self, k):
        self.hide()
        QTimer.singleShot(0, lambda: self.owner.open_indicator_settings(k))

    def sync(self):
        for k, cb in self.checks.items():
            cb.setChecked(k in self.owner.mainEnabled)
        for k, rb in self.radios.items():
            rb.setChecked(k == self.owner.subIndicator)
        dark = isDarkTheme()
        bg, bd = ("#2b2d31", "#3a3d44") if dark else ("#fbfbfb", "#dcdcdc")
        self.setStyleSheet(f"#indicatorMenu{{background:{bg};border:1px solid {bd};border-radius:8px;}}")

    def popup_at(self, pos: QPoint):
        self.sync()
        self.adjustSize()
        self.move(pos)
        self.show()


# ---------------- 图例 ----------------
class LegendLabel(QLabel):
    """主图/副图左上角的指标图例（富文本，带参数和当前值）。单击或双击打开该指标设置。"""
    clicked = Signal(str)

    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        self.key = key
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr("单击设置 {n} 参数", n=isx.display_name(key)))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("background:transparent;font-size:12px;")

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.key)
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        # 双击的第一下已触发单击打开（对话框模态），这里只在没有对话框时补开
        e.accept()
