# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.ui.widgets.pnl_calendar import PnlCalendar
from cryptotrading.ui.pages.assets_tabs import CalendarTab
from cryptotrading.ui.pages import review_page


def test_shared_calendar(qapp):
    assert review_page.PnlCalendar is PnlCalendar
    t = CalendarTab()
    assert isinstance(t.calendar, PnlCalendar)
    t.calendar.set_data({"2026-11-03": 12.0, "2026-11-04": -5.0})
    t.calendar.year, t.calendar.month = 2026, 11
    t.pnl = {"2026-11-03": 12.0, "2026-11-04": -5.0}
    t.render_month()
    assert "7.00" in t.total.text()
    t.shift(1)
    assert t.month == 12
