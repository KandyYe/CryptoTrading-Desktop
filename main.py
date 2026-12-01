# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""CryptoTrading 启动入口：python main.py"""
import sys

from cryptotrading import startup_log  # 最先导入：记录启动耗时

from cryptotrading.ui.win_icon import set_app_user_model_id

set_app_user_model_id()  # 最早执行：任务栏图标分组

from cryptotrading.app import main  # noqa: E402

startup_log.mark("导入 app 模块")

if __name__ == "__main__":
    sys.exit(main())
