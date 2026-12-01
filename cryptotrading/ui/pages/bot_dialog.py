# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""内置策略“运行机器人”对话框（F25h）：账户（已验证账户 + OKX 模拟盘）、币种、周期、资金、杠杆、保证金模式、止损。"""
from __future__ import annotations
from cryptotrading.i18n import tr

from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QWidget
from qfluentwidgets import CheckBox, ComboBox, LineEdit, MessageBoxBase, CaptionLabel, SubtitleLabel

from ...core.accounts import Account, shared_store
from ...core.strategy_exec import ExecItem, check_item

DEMO_ID = "okx-demo"
PERIODS = ["15m", "1h", "4h", "1d"]
SWAP = {"okx": "{b}-{q}-SWAP", "binance": "{b}{q}", "bybit": "{b}{q}", "bitget": "{b}{q}"}


def native_symbol(exchange: str, sym: str) -> str:
    b, _, q = sym.replace("-SWAP", "").partition("-")
    return SWAP.get(exchange, "{b}{q}").format(b=b, q=q or "USDT")


def account_options() -> list[tuple[str, str]]:
    """(显示名, 账户id)；模拟盘默认排第一，只列已验证账户。"""
    out = [(tr("OKX 模拟盘"), DEMO_ID)]
    for a in shared_store().accounts:
        if a.status == "verified":
            out.append((f"{a.exchange.upper()} · {a.name}" + (tr("（测试网）") if a.testnet else tr("（实盘）")), a.id))
    return out


def build_item(account_id: str, strategy: str, symbol: str, period: str = "4h", capital: float = 100.0,
               leverage: int = 1, margin_mode: str = "isolated", stop_loss_pct: float = 0.0,
               risk_ack: bool = False) -> tuple[ExecItem | None, str | None]:
    """校验并构造 ExecItem；返回 (item, 错误)。"""
    if account_id == DEMO_ID:
        ex, testnet = "okx", True
    else:
        acc: Account | None = shared_store().get(account_id)
        if acc is None:
            return None, tr("找不到该账户，请先在账户页添加并验证")
        if acc.status != "verified":
            return None, tr("账户尚未通过验证")
        if "交易" not in acc.perms:  # i18n-ok 逻辑键/演示/日志
            return None, tr("该账户 API 没有交易权限")
        ex, testnet = acc.exchange, acc.testnet
    if not testnet and not risk_ack:
        return None, tr("实盘账户必须勾选风险确认")
    if stop_loss_pct < 0 or stop_loss_pct >= 100:
        return None, tr("止损百分比应在 0-100 之间")
    item = ExecItem(account_id=account_id, exchange=ex, symbol=native_symbol(ex, symbol), strategy=strategy,
                    period=period, capital=capital, leverage=leverage, margin_mode=margin_mode,
                    testnet=testnet, live_confirmed=(not testnet and risk_ack), stop_loss_pct=stop_loss_pct)
    err = check_item(item)
    return (None, err) if err else (item, None)


class BotDialog(MessageBoxBase):
    def __init__(self, strategy_name: str, symbols: list[str], symbol: str, period: str, capital: float, parent=None):
        super().__init__(parent)
        self.viewLayout.addWidget(SubtitleLabel(tr('运行机器人：{v0}', v0=strategy_name), self))
        box = QWidget(self); f = QFormLayout(box); f.setHorizontalSpacing(16); f.setVerticalSpacing(10)
        self.opts = account_options()
        self.accBox = ComboBox(self); [self.accBox.addItem(t) for t, _ in self.opts]; self.accBox.setCurrentIndex(0)
        self.symBox = ComboBox(self); self.symBox.addItems(symbols)
        if symbol in symbols:
            self.symBox.setCurrentText(symbol)
        self.perBox = ComboBox(self); self.perBox.addItems([p.upper() for p in PERIODS])
        self.perBox.setCurrentText(period.upper() if period.lower() in PERIODS else "4H")
        self.capEdit = LineEdit(self); self.capEdit.setText(f"{capital:g}")
        self.levEdit = LineEdit(self); self.levEdit.setText("1")
        self.marBox = ComboBox(self); self.marBox.addItems([tr("逐仓"), tr("全仓")])
        self.slEdit = LineEdit(self); self.slEdit.setPlaceholderText(tr("可选，如 5 表示 5%"))
        self.ack = CheckBox(tr("我已知晓：实盘将真实下单，可能亏损全部投入资金"), self)
        for lab, w in ((tr("账户"), self.accBox), (tr("币种"), self.symBox), (tr("周期"), self.perBox), (tr("投入资金(USDT)"), self.capEdit),
                       (tr("杠杆"), self.levEdit), (tr("保证金模式"), self.marBox), (tr("止损 %"), self.slEdit)):
            f.addRow(CaptionLabel(lab, self), w)
        f.addRow(self.ack)
        self.viewLayout.addWidget(box)
        self.err = CaptionLabel("", self); self.err.setStyleSheet("color:#F5655B;")
        self.viewLayout.addWidget(self.err)
        self.accBox.currentIndexChanged.connect(self._sync)
        self.yesButton.setText(tr("创建并运行")); self.cancelButton.setText(tr("取消"))
        self.widget.setMinimumWidth(440)
        self._sync()
        self.strategy = ""
        self.item: ExecItem | None = None

    def account_id(self) -> str:
        return self.opts[max(0, self.accBox.currentIndex())][1]

    def _sync(self):
        live = self.account_id() != DEMO_ID and not self._is_testnet()
        self.ack.setVisible(live)
        if not live:
            self.ack.setChecked(False)

    def _is_testnet(self) -> bool:
        a = shared_store().get(self.account_id())
        return a.testnet if a else True

    def make_item(self) -> tuple[ExecItem | None, str | None]:
        try:
            cap = float(self.capEdit.text()); lev = int(float(self.levEdit.text() or 1))
            sl = float(self.slEdit.text() or 0)
        except ValueError:
            return None, tr("资金、杠杆、止损请输入数字")
        return build_item(self.account_id(), self.strategy, self.symBox.currentText(), self.perBox.currentText().lower(),
                          cap, lev, "isolated" if self.marBox.currentIndex() == 0 else "cross", sl, self.ack.isChecked())

    def validate(self):
        item, err = self.make_item()
        self.err.setText(err or ""); self.item = item
        return item is not None
