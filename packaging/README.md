# Windows 本地打包

> 公开版源码不含内置策略，打出来的始终是精简版；建议加 `-NoBuiltinStrategies` 让 zip 名带 `-lite`，与 Releases 一致。

## 准备
- Windows 10/11 x64，**64 位 Python 3.11 或 3.12**（python.org 安装版，勾选 py launcher）。
- Nuitka 额外需要 C 编译器：推荐装 Visual Studio 2022 生成工具，勾选“使用 C++ 的桌面开发”。没装时 Nuitka 会自动下载 MinGW64（仅 Python ≤ 3.12，首次需联网）。
- 磁盘留 3 GB 以上；Nuitka 首次编译约 10–30 分钟。

## 一键打包（推荐）
在仓库根目录：

```bat
packaging\build_windows.bat                 :: Nuitka 打包
packaging\build_windows.bat nuitka -Console :: Nuitka 调试版，带控制台看报错
packaging\build_windows.bat nuitka -NoBuiltinStrategies :: 精简版：不含内置策略
```

或 PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Tool nuitka -Python "py -3.11"
```

脚本会：建 `.venv-build` 虚拟环境 → 安装 requirements.txt 与 packaging/requirements-build.txt → 打包 → 用临时数据目录跑 `--smoke 20` 冒烟测试（检查退出码和 crash.log）→ 压缩到 `dist-release/`，最后打印结果表。

| 参数 | 说明 |
|---|---|
| `-Python "py -3.12"` | 建虚拟环境用的 Python，也可写完整路径 |
| `-Console` | 带控制台窗口的调试版 |
| `-NewVenv` | 默认若已激活虚拟环境（如 .venv）就直接用它；加此参数强制新建 .venv-build |
| `-NoBuiltinStrategies` | 不打包 40 个内置策略（精简版）：策略页隐藏「内置策略」，看盘页隐藏「策略信号」，已有内置策略机器人启动时自动暂停；zip 名带 `-lite` |
| `-SkipInstall` | 依赖已装好时跳过 pip |
| `-SkipSmoke` / `-NoZip` | 跳过冒烟 / 不压缩 |

## 产物
- Nuitka：`dist-nuitka\CryptoTrading\CryptoTrading.exe`
- 压缩包：`dist-release\CryptoTrading-v<版本>-win64-nuitka.zip`（精简版为 `…-lite-nuitka.zip`）
- 单独调用打包脚本时用 `--no-builtin-strategies` 打精简版；源码运行可用环境变量 `CT_BUILTIN_STRATEGIES=0` 预览精简版效果

## 单独运行
```bat
.venv-build\Scripts\python packaging\build_nuitka.py [--console] [--jobs 8] [--no-clean]
```

## 排错
- 双击没反应或闪退：看 exe 同级 `data\logs\crash.log`、`fault.log`；再用 `-Console` 打调试版，从命令行运行看输出。
- 杀毒软件误报：可把程序目录加入白名单。
- 数据保存在 exe 同级 `data\`（便携模式）；冒烟测试用的是临时目录，不会写进产物。
