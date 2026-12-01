# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""看盘页右侧下单面板（限价/市价、杠杆、百分比滑块、开多/开空）+ 下单账户勾选列表。"""
from __future__ import annotations
from cryptotrading.i18n import tr

import asyncio

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, InfoBar, LineEdit,
                            MessageBox, PushButton, Slider, SegmentedWidget, qconfig)

from ...config import cfg
from ...core.accounts import Account, AccountStore, shared_store
from ...core.multi_order import place_group, summarize_results
from ...core.orders import OrderRequest, summarize, validate
from ...exchanges.private import PrivateClient
from .num_edit import NumEdit
from ..theme.tokens import contrast_ratio, palette, updown_colors

GREEN, RED = "#16a34a", "#dc2626"


def _mix(c: str, target: int, t: float) -> str:
    """把 #rrggbb 向 target(0 黑/255 白) 靠近 t。"""
    h = c.lstrip("#")
    v = [round(int(h[i:i + 2], 16) * (1 - t) + target * t) for i in (0, 2, 4)]
    return "#%02x%02x%02x" % tuple(v)


def solid_fill(color: str, min_contrast: float = 4.5) -> str:
    """涨跌色实心填充：逐步加深直到白字对比度 ≥ min_contrast。"""
    c = color
    for _ in range(40):
        if contrast_ratio("#ffffff", c) >= min_contrast:
            break
        c = _mix(c, 0, 0.06)
    return c


def side_button_qss(color: str, disabled_bg: str, disabled_fg: str) -> str:
    base = solid_fill(color)
    hover, press = _mix(base, 0, 0.12), _mix(base, 0, 0.24)
    return (f"PushButton{{background:{base};color:#ffffff;border:none;border-radius:6px;"
            f"padding:7px 4px;font-weight:600;}}"
            f"PushButton:hover{{background:{hover};}}PushButton:pressed{{background:{press};}}"
            f"PushButton:disabled{{background:{disabled_bg};color:{disabled_fg};}}")


def link_button_qss() -> str:
    """小号文字链接样式按钮（透明底、强调色字、12px）。"""
    c = palette().accent
    return (f"PushButton{{background:transparent;border:none;color:{c};font-size:12px;padding:0 6px;}}"
            f"PushButton:hover{{background:transparent;text-decoration:underline;}}")


def native_symbol(exchange: str, symbol: str, testnet: bool = True) -> str:
    """BTC/USDT -> OKX: BTC-USDT-SWAP；其它所: BTCUSDT。"""
    base, _, quote = symbol.partition("/")
    quote = quote or "USDT"
    if exchange == "bitget" and testnet:  # 模拟盘币对带 S 前缀：SBTCSUSDT
        return f"S{base}S{quote}"
    return f"{base}-{quote}-SWAP" if exchange == "okx" else f"{base}{quote}"


def calc_qty(available: float, price: float, leverage: int, pct: float) -> float:
    """按可用资金 × 杠杆 × 百分比 折算可开数量。"""
    if price <= 0 or available <= 0:
        return 0.0
    return round(available * leverage * pct / 100 / price, 6)


def results_html(results) -> str:
    """逐账户结果：首行汇总，其后每个账户一行（✓ 绿 / ✗ 红）。"""
    ok = sum(r.ok for r in results)
    lines = [tr("成功 {ok} / 失败 {bad}", ok=ok, bad=len(results) - ok)]
    for r in results:
        c, mark = (GREEN, "✓") if r.ok else (RED, "✗")
        d = r.detail[:60].replace("<", "&lt;")
        lines.append(f'<span style="color:{c}">{mark} {r.account}</span>：{d}')
    return "<br>".join(lines)


class TradePanel(QFrame):
    ordersPlaced = Signal(str)
    gotoAccounts = Signal()

    def __init__(self, parent=None, store: AccountStore | None = None, client_factory=None):
        super().__init__(parent)
        self.setObjectName("tradePanel")
        self.store = store or shared_store()
        self.client_factory = client_factory or (lambda a: PrivateClient(a, cfg.proxy_url()))
        self.confirm_enabled = True
        self.exchange, self.symbol = cfg.defaultExchange.value, cfg.defaultSymbol.value
        self.available = 0.0
        self.checks: list[tuple[CheckBox, Account]] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(6)
        self.typeBar = SegmentedWidget(self)
        self.typeBar.addItem("limit", tr("限价委托"), lambda _=False: self._on_type("limit"))
        self.typeBar.addItem("market", tr("市价成交"), lambda _=False: self._on_type("market"))
        self.typeBar.setCurrentItem("limit")
        self.orderType = "limit"
        lay.addWidget(self.typeBar)
        row = QHBoxLayout()
        self.marginBox = ComboBox(self)
        self.marginBox.addItems([tr("全仓"), tr("逐仓")])
        self.levSpin = NumEdit(self, 0, "x")
        self.levSpin.setValue(20)
        row.addWidget(self.marginBox)
        row.addWidget(self.levSpin)
        lay.addLayout(row)
        lay.addWidget(CaptionLabel(tr("价格(USDT)"), self))
        self.priceSpin = NumEdit(self, 2)
        self.priceSpin.setRange(0, 1e9)
        self.priceSpin.setDecimals(2)
        lay.addWidget(self.priceSpin)
        self.qtyCaption = CaptionLabel(tr("数量(BTC)"), self)
        lay.addWidget(self.qtyCaption)
        self.qtySpin = NumEdit(self, 4)
        self.qtySpin.setRange(0, 1e9)
        self.qtySpin.setDecimals(4)
        lay.addWidget(self.qtySpin)
        self.slider = Slider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(0, 100)
        self.slider.setSingleStep(25)
        self.pctLabel = CaptionLabel("0%", self)
        sr = QHBoxLayout()
        sr.addWidget(self.slider, 1)
        sr.addWidget(self.pctLabel)
        lay.addLayout(sr)
        self.availLabel = CaptionLabel("", self)
        self.maxLabel = CaptionLabel("", self)
        self.amountLabel = CaptionLabel("", self)
        for w in (self.availLabel, self.maxLabel, self.amountLabel):
            lay.addWidget(w)
        br = QHBoxLayout()
        self.longBtn = PushButton(tr("开多(做多)"), self)
        self.shortBtn = PushButton(tr("开空(做空)"), self)
        self.apply_side_colors()
        qconfig.themeChanged.connect(lambda *_: self._restyle_links())
        qconfig.themeChanged.connect(lambda *_: self.apply_side_colors())
        cfg.upColorGreen.valueChanged.connect(lambda *_: self.apply_side_colors())
        self.longBtn.clicked.connect(lambda: self.submit("buy"))
        self.shortBtn.clicked.connect(lambda: self.submit("sell"))
        br.addWidget(self.longBtn)
        br.addWidget(self.shortBtn)
        lay.addLayout(br)
        hd = QHBoxLayout()
        hd.addWidget(BodyLabel(tr("选择下单账户"), self))
        self.allBtn = PushButton(tr("全选"), self)     # 小号文字按钮：全选 / 取消
        self.allBtn.setFixedHeight(22)
        self.allBtn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.allBtn.setStyleSheet(link_button_qss())
        self.allBtn.clicked.connect(self._toggle_all)
        hd.addStretch(1)
        self.exBox = ComboBox(self)           # F22a：按交易所筛选下单账户
        self.exBox.currentIndexChanged.connect(self._on_exchange)
        hd.addWidget(self.exBox)
        hd.addWidget(self.allBtn)
        hd.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(hd)
        self.acctHost = QWidget(self)
        self.acctLay = QVBoxLayout(self.acctHost)
        self.acctLay.setContentsMargins(0, 0, 0, 0)
        self.acctLay.setSpacing(2)
        lay.addWidget(self.acctHost)
        self.resultLabel = CaptionLabel("", self)     # 逐账户结果（富文本，成功绿/失败红）
        self.resultLabel.setWordWrap(True)
        self.resultLabel.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.resultLabel)
        lay.addStretch(1)
        self.slider.valueChanged.connect(self._on_pct)
        self.priceSpin.valueChanged.connect(self._refresh_info)
        self.qtySpin.valueChanged.connect(self._refresh_info)
        self.levSpin.valueChanged.connect(self._on_pct)
        self.reload_accounts()
        self._refresh_info()

    def long_color(self) -> str:
        return solid_fill(updown_colors()[0])

    def short_color(self) -> str:
        return solid_fill(updown_colors()[1])

    def apply_side_colors(self):
        """开多=涨色实心、开空=跌色实心（跟随红涨绿跌设置与深浅主题）。"""
        p = palette()
        up, down = updown_colors()
        dis_bg, dis_fg = p.border, p.text_mute
        self.longBtn.setStyleSheet(side_button_qss(up, dis_bg, dis_fg))
        self.shortBtn.setStyleSheet(side_button_qss(down, dis_bg, dis_fg))

    def _restyle_links(self):
        self.allBtn.setStyleSheet(link_button_qss())
        for b in self.findChildren(PushButton):
            if b.text() == tr("去添加"):
                b.setStyleSheet(link_button_qss())

    def _toggle_all(self):
        on = not self.selected_accounts() or len(self.selected_accounts()) < len(self.checks)
        self.select_all(on)
        self._sync_all_btn()

    def _sync_all_btn(self):
        n = len(self.checks)
        self.allBtn.setText(tr("取消") if n and len(self.selected_accounts()) == n else tr("全选"))

    # ---- 状态 ----
    def _on_type(self, t: str):
        self.orderType = t
        self.priceSpin.setEnabled(t == "limit")

    def set_market(self, exchange: str, symbol: str, price: float | None = None):
        self.exchange, self.symbol = exchange, symbol
        self.qtyCaption.setText(tr("数量({s})", s=symbol.split("/")[0]))
        if price:
            self.set_price(price)

    def set_price(self, price: float):
        if self.orderType == "limit" or self.priceSpin.value() == 0:
            self.priceSpin.setValue(price)
        self._last = price
        self._refresh_info()

    def set_available(self, v: float):
        self.available = v
        self._refresh_info()

    def _ref_price(self) -> float:
        return self.priceSpin.value() or getattr(self, "_last", 0.0)

    def _on_pct(self, *_):
        pct = self.slider.value()
        self.pctLabel.setText(f"{pct}%")
        self.qtySpin.setValue(calc_qty(self.available, self._ref_price(), int(self.levSpin.value()), pct))

    def _refresh_info(self, *_):
        p = self._ref_price()
        self.availLabel.setText(tr("可用资金：{v} USDT", v=f"{self.available:,.2f}"))
        self.maxLabel.setText(tr("最大可买：{v}", v=f"{calc_qty(self.available, p, int(self.levSpin.value()), 100):g}"))
        self.amountLabel.setText(tr("成交金额：{v} USDT", v=f"{self.qtySpin.value() * p:,.2f}"))

    # ---- 账户 ----
    def reload_accounts(self):
        self.store.load()
        while self.acctLay.count():
            it = self.acctLay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.checks = []
        self.noAcctHolder = None
        for a in self.store.accounts:
            cb = CheckBox(f"{a.exchange}·{a.name}·{tr('测试网') if a.testnet else tr('实盘')}", self.acctHost)
            cb.stateChanged.connect(lambda *_: self._sync_all_btn())
            self.acctLay.addWidget(cb)
            self.checks.append((cb, a))
        if not self.checks:
            row = QHBoxLayout()
            row.addWidget(CaptionLabel(tr("暂无账户"), self.acctHost))
            go = PushButton(tr("去添加"), self.acctHost)
            go.setFixedHeight(22)
            go.setCursor(Qt.CursorShape.PointingHandCursor)
            go.setStyleSheet(link_button_qss())
            go.clicked.connect(self.gotoAccounts.emit)
            row.addWidget(go)
            row.addStretch(1)
            holder = QWidget(self.acctHost)
            holder.setLayout(row)
            self.acctLay.addWidget(holder)
            self.noAcctHolder = holder
        self.allBtn.setVisible(bool(self.checks))
        self._sync_all_btn()
        self.exBox.blockSignals(True)
        self.exBox.clear()
        self.exBox.addItems([tr("全部交易所")] + sorted({a.exchange for a in self.store.accounts}))
        self.exBox.blockSignals(False)

    def _on_exchange(self, *_):
        """选择某交易所 = 只勾选该所账户；“全部交易所”= 全选。"""
        self.select_exchange(self.exBox.currentText())

    def select_exchange(self, exchange: str):
        for cb, a in self.checks:
            cb.setChecked(exchange in (tr("全部交易所"), tr("全部交易所")) or a.exchange == exchange)

    def select_all(self, checked: bool = True):
        for cb, _ in self.checks:
            cb.setChecked(checked)

    def selected_accounts(self) -> list[Account]:
        return [a for cb, a in self.checks if cb.isChecked()]

    # ---- 下单 ----
    def build_request(self, side: str) -> OrderRequest:
        return OrderRequest(
            symbol=native_symbol(self.exchange, self.symbol), side=side, type=self.orderType,
            qty=self.qtySpin.value(), price=self.priceSpin.value() if self.orderType == "limit" else 0.0,
            leverage=max(1, int(self.levSpin.value())),
            margin_mode="cross" if self.marginBox.currentIndex() == 0 else "isolated")

    def submit(self, side: str):
        accs = self.selected_accounts()
        if not accs:
            InfoBar.warning("未选择账户", "请在「选择下单账户」中勾选至少一个账户", parent=self.window())
            return
        req = self.build_request(side)
        err = validate(req)
        if err:
            InfoBar.warning("参数有误", err, parent=self.window())
            return
        if self.confirm_enabled:
            tag = tr("开多") if side == "buy" else tr("开空")
            body = tr("{tag}，共 {n} 个账户，每个账户数量相同：", tag=tag, n=len(accs)) + "\n" + "\n".join(
                summarize(a.exchange, a.name, a.testnet, req) for a in accs)
            if any(not a.testnet for a in accs):
                body += tr("\n\n⚠ 含实盘账户！")
            if not MessageBox(tr("确认一键下单"), body, self.window()).exec():
                return
        asyncio.ensure_future(self._send(accs, req))

    async def _send(self, accs, req):
        res = await place_group(accs, req, [req.qty] * len(accs), self.client_factory)
        text = summarize_results(res)
        self.resultLabel.setText(results_html(res))
        self.ordersPlaced.emit(text)
