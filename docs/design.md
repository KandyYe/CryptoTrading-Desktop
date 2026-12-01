# CryptoTrading 设计规范（F21a）

代码位置：`cryptotrading/ui/theme/`（`tokens.py` 令牌、`qss.py` 样式生成、`components.py` 通用组件）。
新页面一律从令牌取值，不要在页面里手写色值/间距；M12 起逐页迁移旧页面。

## 1. 间距与布局
- 8px 栅格：`SP_XS=4`（仅紧凑内边距）、`SP_SM=8`、`SP_MD=16`、`SP_LG=24`、`SP_XL=32`。
- 页面外边距 24（`SP_LG`），卡片内边距 16，卡片之间 16，卡片内控件间距 8。
- 工具栏高 40，按钮/输入框高 32，表格行高 32。
- 窗口最小 1280×720 不得截断；长文本用省略号 + Tooltip。

## 2. 圆角与层次
- 圆角：小控件/徽标 4，输入框/按钮/分段控件 8，卡片/弹框 12。
- 卡片：1px 描边（`border`）+ 底部 1px 淡阴影；悬停可点卡片背景换 `card_hover`。
- 页面底色 `bg` < 卡片 `card`，深色靠明度分层，浅色靠描边与阴影分层。

## 3. 字号层级（px）
`12` 说明/表头 · `13` 正文/表格 · `14` 强调正文 · `16` 区块标题（半粗） · `20` 页面标题/指标数值 · `28` 大数字（资产总额）。
价格、数量、百分比、时间戳一律等宽字体（`mono_font()`：Consolas / SF Mono / Menlo / DejaVu Sans Mono），表格内数字右对齐。

## 4. 配色
| 角色 | 深色 | 浅色 |
|---|---|---|
| bg 页面 | #17181c | #f5f6f8 |
| card 卡片 | #1e1f24 | #ffffff |
| border 描边 | #2e3037 | #e3e6ec |
| text 主文字 | #e6e8ee | #1f2329 |
| text_sub 次文字 | #a4a9b5 | #4e5560 |
| text_mute 弱文字 | #7d828e | #6b7280 |
| accent 强调（金） | #f0b90b | #a06c00 |
| success / danger | #2ebd85 / #f6465d | #0a7f55 / #d92b45 |
| warning / info | #f0b90b / #5b8def | #946700 / #2f6bdc |
- 文字对比度 ≥ 4.5:1（主/次文字对 card 底均满足，`contrast_ratio` 有单测）；弱文字仅用于非关键信息。
- 涨跌色：默认绿涨红跌（#2ebd85 / #f6465d），随设置“绿涨红跌/红涨绿跌”切换，取 `updown_colors()`；不要仅靠颜色表达状态，需配 ▲▼ 或文字。
- 图表系列色统一 ECharts 默认色板（`tokens.ECHARTS_COLORS`：#5470c6 #91cc75 #fac858 #ee6666 #73c0de #3ba272 #fc8452 #9a60b4 #ea7ccc），图表底色/网格与卡片同色系。

## 5. 图标
线性图标，1.5px 笔画，16/20px 两档；随主题取 `text_sub`，选中取 `accent`；仅图标的按钮必须有 Tooltip（名称 + 快捷键）。

## 6. 状态
- 空状态：`EmptyState`（48px 占位圆 + 标题 + 一句说明 + 可选主操作按钮）。
- 错误态：`EmptyState(kind="error")` + “重试”按钮，文案写清原因（如“网络不可用，已显示缓存”）。
- 加载：`Skeleton` 骨架块（1.2s 扫光），不用转圈遮挡内容；已有缓存时先显示缓存。
- 徽标：`Badge(kind=success/warning/danger/info/accent/neutral)`，高 20。

## 7. 交互反馈与动效
- 悬停：背景叠加 6% 文字色；按下：叠加 10%；选中：强调色 18% 底 + 强调色文字。
- 过渡 150–200ms（`ANIM_FAST/ANIM_NORMAL`），缓动 InOutSine；禁止超过 300ms 的动画。
- 可点击元素指针为手型，禁用态 42% 透明度。

## 8. 通用组件速查
| 组件 | 用途 |
|---|---|
| `Card` | 卡片容器，`body` 为垂直布局；`hoverable=True` 可点击 |
| `StatTile` | 指标磁贴：标题 + 等宽大数值 + 涨跌/说明 |
| `SectionHeader` | 区块标题 + 说明 + 右侧操作区 |
| `EmptyState` | 空/错误态 |
| `Skeleton` | 加载骨架 |
| `Badge` | 状态徽标 |
| `PillTabs` | 胶囊分段标签 |
| `table_qss()` / `card_qss()` / `label_qss()` | 生成通用 QSS（表格斑马纹、卡片、文字角色） |

## 9. 检查清单（每页提交前）
1. 深浅主题各截一张，无方块字、无截断、无空白；2. 间距全为 8 的倍数；3. 数字等宽右对齐；4. 对比度 ≥ 4.5:1；
5. 空/加载/错误三态齐全；6. 1280×720 与 125%/150% 缩放不截断。

## 按钮体系（F25s）
统一由 `ui/theme/buttons.py` 提供，应用启动时 `install()` 安装事件过滤器，按钮首次显示自动套样式并随主题重套。类型通过动态属性 `btnKind` 指定：primary（品牌金实色，圆角 8，悬停提亮/按下微缩）、secondary（描边浅底，默认）、link（文字链接）、icon（32×32 方块，悬停底色，需 Tooltip）、small（表格行内，高 28）、danger（红色描边，悬停填充）、glass（渐变卡片上的半透明白底）。`btnSkip=True` 可豁免。禁止给 QHeaderView 单独 setStyleSheet。
