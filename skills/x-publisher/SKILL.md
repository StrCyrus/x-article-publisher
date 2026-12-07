---
name: x-publisher
description: >-
  Automates authoring, formatting, cover-banner adaptation (5:2), inline MP4 video & multi-image
  layout, draft saving, and publishing for X Articles (推特/X长文) and X Posts/Threads (X推文/串推)
  via Chrome DevTools MCP in the user's logged-in Chrome browser. MUST USE whenever the user
  asks to upload, edit, format, stage as draft, or publish an article, Word (.docx), Markdown,
  chat-pasted draft, cover image, inline illustrations, local MP4 video, or WeChat Official Account
  (公众号) article to X / Twitter (e.g., "上传到X文章", "发到我的X账号", "编辑X推文/长文",
  "把视频插入X文章", "等我发布", "自动发布到X").
---

# X Publisher — Automated X Articles & Posts Workflow

End-to-end runbook for editing and publishing **X Articles (`https://x.com/compose/articles`)** and **X Posts / Threads (`https://x.com/compose/post`)** inside the user's logged-in Google Chrome via `chrome-devtools-plugin_chrome-devtools` MCP.

---

## 1. Safety & Mode Gate (Read First)

1. **Use Chrome DevTools MCP, NOT the unauthenticated built-in webview**:
   - Always connect via `chrome-devtools-plugin_chrome-devtools` (`list_pages` -> `new_page`), which uses the user's already-authenticated Chrome session.
   - Never navigate or close the user's existing working tabs; always open a fresh tab with `new_page`.
2. **Verbatim Text Fidelity**:
   - Never rewrite, summarize, or alter the user's article text, punctuation, quotes, or URLs unless explicitly asked to edit/polish the copy.
3. **Draft-Only vs. Auto-Publish Gate**:
   - **Draft Mode (DEFAULT — when user says "等我发布 / 先编辑好 / 存草稿" or does not explicitly request live publishing)**: Complete 100% of formatting, image uploads, and structural verification, confirm `草稿 · 刚刚最后保存`, scroll to the top, and **DO NOT click `发布` / `Publish`**.
   - **Auto-Publish Mode (ONLY when user explicitly says "直接帮我发布 / 自动发布出去")**: Run the full verification checklist first (`pendingBlobs === 0`, exact block count, cover applied). Only after passing every check, click `发布` (`Publish`), confirm any confirmation dialog, and report the live URL.

---

## 2. Supported Input Sources

Identify where the article text, cover banner, and inline figures come from before touching the browser:

- **Uploaded files in `<Artifact Directory Path>/.user_uploaded/`**:
  Always inspect `.user_uploaded/` first! Even when chat displays inline text/images, the user may have attached a `.docx` + separate cover `.jpg/.png` in `.user_uploaded/` containing rich inline bold runs (`<w:b>`), hyperlinks, and original `word/media/*` PNGs.
- **Workspace / Local `.docx` or `.md` files**:
  Pass directly to `[prepare_x_article.py](./scripts/prepare_x_article.py)`. Check the user's Desktop or workspace directories if local files are referenced.
- **Chat-only text + loose images**:
  Save chat text as UTF-8 `.md` (marking section titles with `## ` and image positions with `![](path)`) in `<Artifact Directory Path>/scratch/`, then run `[prepare_x_article.py](./scripts/prepare_x_article.py)`.
- **Local MP4 / MOV Videos**:
  Any local finished video (e.g., `./demo.mp4`) can be natively embedded inside an X Article as an X `AmplifyVideo` block using `[set_clipboard_media.ps1](./scripts/set_clipboard_media.ps1)` (`SetFileDropList`) + `Control+V`. For "how I made this video" breakdown articles, the highest-retention placement is right after the opening hook (before Section `01`) with a concise caption line beneath it, unless the user specifies another section.
- **No cover provided + user requests cover design**:
  Invoke the `image-generator` subagent (16:9 wide framing with all titles/focal elements kept inside the central `5:2` horizontal band), then run `prepare_x_article.py` to seamlessly extend it to exact `5:2` (`2.5:1`).
- **Missing inline figures from a published WeChat Official Account (`公众号`) article**:
  If `mp.weixin.qq.com` is open in Chrome, extract uncompressed `/0?wx_fmt=png` originals and paragraph positions read-only using Snippet 4 in `[browser-snippets.md](./references/browser-snippets.md)`. If the WeChat version has extra paragraphs compared to the `.docx`, confirm with the user before adding text.

---

## 3. Step-by-Step X Article (`长文`) Procedure

> For short X Posts (`<=280` / Premium text) or multi-post Threads (`串推`), jump to Section 5 of `[browser-snippets.md](./references/browser-snippets.md)`.

### Step 1: Preprocess Article & `5:2` Cover Banner

Run `[prepare_x_article.py](./scripts/prepare_x_article.py)` to unpack `.docx`/`.md`, preserve `<h2>` headings + `<strong>` inline bold + `<a href>` links, insert `[[X_IMG_1]]..[[X_IMG_N]]` markers, and adapt the cover image to X Articles' `5:2` (`2.5:1`) header ratio (`--cover-mode auto` automatically extends flat/graphic UI covers horizontally to avoid badge cropping, and cleanly crops full-bleed photographic covers vertically without side-edge seams):

```powershell
python "$HOME\.agents\skills\x-publisher\scripts\prepare_x_article.py" `
  --input "<path-to-article.docx-or-md>" `
  --cover "<optional-cover-image-path>" `
  --cover-mode auto `
  --out-dir "<artifact-scratch-dir>\x_pkg" `
  --save-cover-to "<workspace>\X文章封面_<slug>.png"
```

Visually inspect `cover_5x2.png` with `read_file` to verify zero seam artifacts and clean framing.

### Step 2: Connect Chrome & Create New X Article Draft

1. Call `list_pages` (`chrome-devtools-plugin_chrome-devtools`).
   - If `Could not find DevToolsActivePort`: ask the user to visit `chrome://inspect/#remote-debugging` in Chrome and check **"Allow remote debugging for this browser instance"**, then re-run `list_pages`.
2. Call `new_page` with `url: "https://x.com/compose/articles"` and `timeout: 30000`.
   - If navigation times out on a slow background tracker, run `list_pages`: if the `x.com/compose/articles` tab is already listed, call `select_page(pageId, bringToFront: true)` and proceed!
3. Call `take_snapshot` on the new `pageId`, then `click` the `"撰写"` / `"Write"` / `"create"` button and wait for `/articles/edit/<draftId>`.

### Step 3: Fill Title & Upload `5:2` Cover Image

> Why clipboard instead of MCP `upload_file`? `chrome-devtools-mcp`'s `upload_file` rejects Windows paths when workspace roots differ in drive-letter casing or lack MCP root registration. System clipboard + paste capture uploads lossless PNGs and MP4 videos reliably.

1. Run `[set_clipboard_media.ps1](./scripts/set_clipboard_media.ps1)` with `-AsBitmap` on `cover_5x2.png`:
   ```powershell
   powershell -NoProfile -STA -ExecutionPolicy Bypass -File "$HOME\.agents\skills\x-publisher\scripts\set_clipboard_media.ps1" -FilePath "<out-dir>\cover_5x2.png" -AsBitmap
   ```
   *(Never run clipboard scripts in parallel with `press_key("Control+V")`!)*
2. Call `select_page(pageId, bringToFront: true)` so the X tab owns foreground OS clipboard focus.
3. Call `fill` on the Title textbox (`placeholder="添加标题"`) with `manifest.title`.
4. Run **Snippet 1** from `[browser-snippets.md](./references/browser-snippets.md)` (`Cover Upload Paste Interceptor`), then call `press_key` (`key: "Control+V"`).
5. Call `take_snapshot`, find the `"编辑媒体"` / `"Edit media"` modal's `"应用"` / `"Apply"` button `uid`, and `click` it.

### Step 4: One-Shot Rich HTML Paste + Deterministic Multi-Media (Images & MP4 Video) Injection

Read `[browser-snippets.md](./references/browser-snippets.md)` Snippets 2 & 3 and follow this exact sequence:

1. **Focus Composer via Real CDP Click**:
   `take_snapshot` -> `click` the DraftJS body textbox (`[data-testid="composer"]`, description `"开始撰写"`).
2. **One-Shot Rich HTML + Marker Paste (Snippet 2)**:
   Pass the `blocks.json` array (with `[[X_IMG_k]]` / `[[X_MEDIA_k]]` markers for all inline images AND any embedded MP4 videos) into Snippet 2 via `evaluate_script`. Verify `ok === true`, `actualBlocks === expectedBlocks`, and `markerCount === total_media_count`.
   - If `total_media_count === 0`, skip Step 4.3 and proceed directly to verification!
3. **Batch Upload Videos & Images + `OrderedMap` Swap (Snippet 3)**:
   - Call `select_page(pageId, bringToFront: true)` before pasting media so Chrome delivers OS `CF_HDROP` clipboard files reliably!
   - Keep focus inside `[data-testid="composer"]` near the top (do **not** try to scroll to offscreen virtualized marker nodes).
   - For each media file `k = 1 .. N` (works identically for **`.mp4`/`.mov` videos** -> `AmplifyVideo` and **`.png`/`.jpg`/`.webp` images** -> `DraftTweetImage`!):
     - Turn A: Run `set_clipboard_media.ps1 -FilePath "<media_k>"` (`SetFileDropList`) and wait for `CLIPBOARD_FILE_READY`.
     - Turn B: Call `press_key` (`key: "Control+V"`), then wait ~1.5s–2.5s (videos take ~2s to register `AmplifyVideo` with a real `mediaId`).
   - After all `N` media items appear as `atomic` blocks, execute **Snippet 3** (`OrderedMap` swap by ascending `localMediaId` — or exact `localMediaId` / `naturalWidth x naturalHeight` dedup map if any duplicate paste occurred — + empty-line cleanup + safe `SelectionState` + auto-save wait + scroll to top).

### Step 5: Mandatory Final Verification & Publish Gate

Verify from Snippet 3's JSON output before concluding:
- `ok === true`
- `hasCoverImg === true` (and `pendingBlobs === 0` or every `atomic` entity has a real numeric `mediaId`)
- `atomicCount === total_media_count`, `h2Count === expected_h2_count`, `emptyCount === 0`, `remainingMarkers === 0`
- Every entry in `mediaPositions` (`category`, `mediaId`, `before` / `after` snippets) matches the intended video & figure placement
- `saveHeading` contains `刚刚最后保存` (or `Last saved just now`)

Finally:
- **Draft Mode**: Leave the browser at the top of `https://x.com/compose/articles/edit/<draftId>` and report the draft URL, verified block/media counts, and archived cover path.
- **Auto-Publish Mode (only when explicitly requested / authorized)**:
  1. `take_snapshot` -> verify `"发布"` (`Publish`) button is enabled and `click` it (`includeSnapshot: true`).
  2. In the `"发布文章"` confirmation modal (audience: `每个人`, reply: `每个人`), click the modal's `"发布"` (`Publish`) confirmation button.
  3. Wait for navigation to `https://x.com/<handle>/status/<id>` (and toast `"成功！你的文章已发布"`), then report both the live `/status/<id>` and `/article/<id>` URLs.
