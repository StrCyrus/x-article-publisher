# X Article Publisher (`x-article-publisher`)

**X Articles（推特 / X 长文）自动排版与发布工具** —— 支持 `.docx` Word 文档与 Markdown 解析、`5:2` 封面横幅智能防裁切适配、富文本排版（二级标题 `H2`、行内加粗、超链接）、多张内嵌插图与原生 `.mp4` 视频（`AmplifyVideo`）零错位上传、自动草稿保存核验，以及可选的一键正式发布。

本项目同时提供**两种使用形态**：
1. **独立 Python CLI（`x_article_publisher.py`）**：基于 Playwright + Chrome CDP，支持 Windows / macOS / Linux，直接复用本机已登录 X 的 Chrome 会话，无需 X API Key 或手动导出 Cookie。
2. **跨 Agent Skill（`skills/x-publisher/`）**：开箱即用，支持一键挂载到 **Antigravity**、**Codex**、**Claude Code** 及其他兼容 `~/.agents/skills/` 的 AI Agent。

> **English Summary**: Automated publishing & drafting toolkit for **X Articles** — supporting `.docx` & Markdown parsing, lossless `5:2` cover adaptation, rich HTML formatting (H2/bold/links), multi-image & native `.mp4` (`AmplifyVideo`) insertion, draft verification, and optional one-click live publishing via Chrome CDP (both standalone Python CLI and cross-agent Skill).

---

## 核心特性 / Features

- **多格式文档解析 (`.docx` & `.md` / `.txt`)**：自动提取文章标题、二级小标题（`H2`）、行内加粗（`<strong>`）、超链接（`<a href>`）以及文档内嵌的原始插图顺序。
- **主题驱动封面防撞风 SOP (`Topic-Driven Cover Diversity SOP`)**：
  - 在 `skills/x-publisher/SKILL.md` 内置强制封面视觉轮换规范：每次新写文章设计封面前先检查最近 2–3 篇封面，**禁止连续复用“深蓝底 + 白橙大字 + 圆角卡片”惯性模板**；
  - 按选题气质强制匹配不同视觉语言（苹果银白极简风 / 博物杂志印刷风 / 瑞士高对比海报风 / 杂志封面撞色风 / 工程蓝图线稿风 / 电影剧照全幅风），并做明暗双背景边界核验。
- **`5:2` 封面横幅智能防裁切 (`--cover-mode auto|extend|crop`)**：
  - 平面/信息图封面（边缘平滑）：自动提取背景色并做余弦羽化横向扩展至 `5:2`，避免顶部/底部文字与角标被 X 裁切；
  - 实景/摄影封面（高边缘纹理）：自动做偏下构图的无损 `5:2` 纵切，杜绝黑边或拼接痕迹。
- **两阶段零错位多图 & MP4 视频嵌入**：
  - 第一阶段：向 X Articles 的 DraftJS 编辑器一次性粘贴完整富文本 HTML 与 `[[X_MEDIA_k]]` 锚点；
  - 第二阶段：批量上传全部内嵌图片（`DraftTweetImage`）与本地 `.mp4` 成品视频（`AmplifyVideo`），通过 DraftJS `ContentState` 底层 `OrderedMap` 按 `localMediaId` 精确对位替换锚点，彻底规避长文虚拟滚动导致的图片错位、漏字或光标漂移。
- **默认草稿安全门控**：默认只排版并等待 `草稿 · 刚刚最后保存` 后停留在编辑页待人工审核；仅当显式传入 `--publish` 时才执行两步发布确认。

---

## 快速开始 / Quick Start

### 1. 安装依赖 / Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. 开启 Chrome 远程调试 / Enable Chrome Remote Debugging

确保你的 Google Chrome 已登录 `https://x.com`（需要拥有 X Articles 权限的账号），任选其一开启 CDP：

- **方式 A（Chrome 144+ 推荐）**：在 Chrome 地址栏打开 `chrome://inspect/#remote-debugging`，勾选 **Allow remote debugging for this browser instance**。
- **方式 B（通用启动参数）**：使用远程调试端口启动 Chrome：
  ```bash
  chrome --remote-debugging-port=9222
  ```

### 3. 运行自动上传脚本 / Run CLI

```bash
# 1) 仅在本地预处理检查（生成 5:2 封面与 blocks.json，不连接浏览器）
python x_article_publisher.py --input ./article.docx --dry-run

# 2) 自动上传封面、正文、全部文档插图到 X Articles 草稿（安全默认，不点击发布）
python x_article_publisher.py --input ./article.docx --cover ./cover.jpg

# 3) 额外在导语后嵌入一条本地 MP4 成品视频，并附带视频图注
python x_article_publisher.py \
  --input ./article.docx \
  --cover ./cover.jpg \
  --cover-mode auto \
  --video ./demo.mp4 \
  --video-caption "▲ 成品视频演示（24 fps · 23.7s）"

# 4) 全自动核验并直接发布上线（慎用，需明确需要立即发布）
python x_article_publisher.py --input ./article.docx --publish
```

### 常用参数 / CLI Options

| 参数 | 说明 |
| --- | --- |
| `--input` | 必填，文章源文件路径（`.docx` / `.md` / `.txt`） |
| `--title` | 可选，覆盖文档首行解析出的文章标题 |
| `--cover` | 可选，外部封面图路径（留空时自动提取 `.docx` 开头首图） |
| `--cover-mode` | `auto`（默认）/ `extend`（横向无损延展）/ `crop`（实景 `5:2` 裁切） |
| `--video` | 可选，插入文章正文的本地 `.mp4`/`.mov` 视频路径 |
| `--video-after` | 可选，指定视频插入在哪段文字之后（默认插在第一个 `H2` 小标题前） |
| `--video-caption` | 可选，紧随视频下方的说明文字 |
| `--cdp-url` | 可选，Chrome CDP 地址（默认自动读取 `DevToolsActivePort` 或 `http://127.0.0.1:9222`） |
| `--dry-run` | 仅在本地生成 `manifest.json`、`blocks.json` 与 `cover_5x2.png`，不操作浏览器 |
| `--publish` | 排版并核验完成后自动点击发布（默认仅保存为草稿） |

---

## 作为 AI Agent Skill 安装 / Install as an Agent Skill

如果你使用 **Antigravity / Codex / Claude Code**（配合 `chrome-devtools-mcp`），可直接一键挂载 `skills/x-publisher`：

**Windows (PowerShell):**
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

**macOS / Linux:**
```bash
bash ./install.sh
```

挂载后在对话中直接把 `.docx` / Markdown、封面图和 `.mp4` 视频丢给 Agent，说「帮我上传到 X 文章草稿」或「用 x-publisher 发布到 X」即可自动执行全流程。

---

## 仓库结构 / Repository Structure

```text
x-article-publisher/
├── x_article_publisher.py      # 独立可运行的 Python + Playwright CDP 自动发布脚本
├── prepare_x_article.py        # .docx / Markdown 解析 + 5:2 智能封面适配模块
├── requirements.txt            # Python 依赖
├── install.ps1 / install.sh    # 跨 Agent Skill 一键挂载脚本
├── skills/
│   └── x-publisher/
│       ├── SKILL.md            # Agent Skill 主规范文档
│       ├── scripts/            # 预处理与 Windows STA 剪贴板辅助脚本
│       └── references/         # X Articles DraftJS 浏览器注入模板
└── LICENSE                     # MIT License
```

---

## License

[MIT](./LICENSE)
