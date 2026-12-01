# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""表格统一样式（F21b）：行高 32、斑马纹、无网格、数字列右对齐 + 等宽字体、表头同向对齐、涨跌着色。"""
from __future__ import annotations
from cryptotrading.i18n import tr

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from ...i18n import source_text
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

from . import tokens as T
from .components import mono_font

HEADER_QSS = ("QHeaderView::section{padding:0 19px;border:none;border-bottom:1px solid rgba(128,128,128,0.25);"
              "background:transparent;}QHeaderView::down-arrow,QHeaderView::up-arrow{image:none;width:0px;height:0px;}")
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
NUMERIC_HEADERS = {tr("最新价"), tr("24h涨跌"), tr("24h最高"), tr("24h最低"), tr("24h成交额"), tr("数量"), tr("开仓价"), tr("未实现盈亏"), tr("杠杆"),
                   tr("价格"), tr("已成交"), tr("标记价"), tr("收益率"), tr("保证金"), tr("强平价"), tr("折合USDT"), tr("可用"), tr("冻结"), tr("合计"), tr("盈亏"), tr("市值"), tr("成交额"), tr("涨跌幅")}


def apply_table_qss(table, radius: int | None = None) -> None:
    """把表头样式（及可选圆角）挂在表格自身的样式表上，而不是单独给 QHeaderView 设样式表。

    Windows 上子控件（表头）先有独立样式表、父表格之后再 setStyleSheet（qfluentwidgets 的
    setBorderRadius / 主题切换都会这样做）会在 QStyleSheetStyle 里访问冲突，导致启动即崩溃。"""
    qss = HEADER_QSS + (f"QTableView{{border-radius: {radius}px}}" if radius is not None else "")
    if hasattr(table, "setBorderRadius"):          # qfluentwidgets 表格：走其自定义样式表，随主题保留
        from qfluentwidgets import setCustomStyleSheet
        setCustomStyleSheet(table, qss, qss)
    else:
        table.setStyleSheet((table.styleSheet() or "") + "\n" + qss)


def style_table(table, stretch: bool = True, row_h: int = T.ROW_H, radius: int | None = None):
    """通用外观：行高 32、斑马纹、整行选中、不可编辑、无网格、表头不加粗边框。
    需要圆角时传 radius，不要之后再调用 setBorderRadius（会覆盖表头样式）。"""
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(row_h)
    table.setShowGrid(False)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    h = table.horizontalHeader()
    h.setFixedHeight(row_h)
    h.setHighlightSections(False)
    h.setDefaultAlignment(LEFT)
    apply_table_qss(table, radius)
    if stretch:
        h.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    return table


def signed_color(text: str) -> QColor | None:
    """按文本正负号取涨跌色（+ 涨 / - 跌 / 其他 None）。"""
    t = str(text).strip()
    up, down = T.updown_colors()
    if t.startswith("+") and any(ch.isdigit() and ch != "0" for ch in t):
        return QColor(up)
    if t.startswith("-") and any(ch.isdigit() and ch != "0" for ch in t):
        return QColor(down)
    return None


def fill_row(table: QTableWidget, row: int, values: list, headers: list[str], color_cols: tuple[str, ...] = (tr("未实现盈亏"), tr("收益率"), tr("盈亏"), tr("24h涨跌"))):
    """向 QTableWidget 一行填值：数字列右对齐 + 等宽字体，盈亏列着色。"""
    for c, v in enumerate(values):
        it = QTableWidgetItem(str(v))
        name = source_text(headers[c]) if c < len(headers) else ""
        if name in NUMERIC_HEADERS:
            it.setTextAlignment(RIGHT); it.setFont(mono_font(T.FS_BODY))
            if name in color_cols:
                col = signed_color(str(v))
                if col:
                    it.setForeground(QBrush(col))
        else:
            it.setTextAlignment(LEFT)
        table.setItem(row, c, it)


def align_headers(table: QTableWidget, headers: list[str]):
    """表头文字与列内容同向对齐（数字列右对齐）。"""
    for c, name in enumerate(map(source_text, headers)):
        it = table.horizontalHeaderItem(c)
        if it is not None:
            it.setTextAlignment(RIGHT if name in NUMERIC_HEADERS else LEFT)


from contextlib import contextmanager


@contextmanager
def bulk_update(table):
    """批量写表格：期间关掉“按内容调整列宽”、排序、重绘与信号，结束后统一恢复只算一次。

    QHeaderView 的 ResizeToContents 会在每次 setItem 时重新测量整列所有单元格（Fluent 委托的
    sizeHint 很慢），58 行×11 列就要 12 秒以上，主界面直接卡住。批量写时必须包在这里面。"""
    from PySide6.QtWidgets import QHeaderView
    hh, vh = table.horizontalHeader(), table.verticalHeader()
    modes = [(h, [h.sectionResizeMode(i) for i in range(h.count())]) for h in (hh, vh)]
    sorting = table.isSortingEnabled()
    table.setSortingEnabled(False)
    table.setUpdatesEnabled(False)
    blocked = table.blockSignals(True)
    for h, ms in modes:
        for i, m in enumerate(ms):
            if m == QHeaderView.ResizeMode.ResizeToContents:
                h.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
    try:
        yield table
    finally:
        for h, ms in modes:
            for i in range(min(len(ms), h.count())):
                if ms[i] != h.sectionResizeMode(i):
                    h.setSectionResizeMode(i, ms[i])
        table.blockSignals(blocked)
        table.setSortingEnabled(sorting)
        table.setUpdatesEnabled(True)


def bulk_fill(*attrs):
    """装饰器：方法执行期间对 self.<attr> 表格启用 bulk_update()（F25p2）。"""
    import functools

    def deco(fn):
        @functools.wraps(fn)
        def wrap(self, *a, **kw):
            from contextlib import ExitStack
            with ExitStack() as st:
                for n in attrs:
                    st.enter_context(bulk_update(getattr(self, n)))
                return fn(self, *a, **kw)
        return wrap
    return deco
