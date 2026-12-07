# X Articles & Posts — Browser DevTools Snippets

All snippets below run inside `chrome-devtools-plugin_chrome-devtools` `evaluate_script` against the user's logged-in Chrome tab (`https://x.com/compose/articles/edit/...`).

---

## 1. Cover Upload Paste Interceptor (`input[data-testid="fileInput"]`)

1. Copy `cover_5x2.png` onto the Windows clipboard first via `scripts/set_clipboard_image.ps1`.
2. Run this `evaluate_script` (`waitForStableDom: false`) on the X Article tab:

```javascript
() => {
  window.__xCoverUpload = 'waiting';
  const titleEl = document.querySelector('textarea[placeholder="添加标题"], textarea[placeholder="Add a title"]');
  if (titleEl) titleEl.focus();
  window.addEventListener('paste', (e) => {
    e.preventDefault();
    e.stopPropagation();
    const files = e.clipboardData ? Array.from(e.clipboardData.files) : [];
    if (files.length > 0) {
      const dt = new DataTransfer();
      dt.items.add(files[0]);
      const input = document.querySelector('input[data-testid="fileInput"]');
      if (input) {
        input.files = dt.files;
        input.dispatchEvent(new Event('change', { bubbles: true }));
        window.__xCoverUpload = 'uploaded:' + files[0].size;
      } else {
        window.__xCoverUpload = 'no-input';
      }
    } else {
      window.__xCoverUpload = 'no-files';
    }
  }, { capture: true, once: true });
  return { ready: true };
}
```

3. Call `press_key` with `key: "Control+V"`.
4. Call `take_snapshot`, locate the `"编辑媒体"` / `"Edit media"` dialog's `"应用"` / `"Apply"` button `uid`, and `click` it.

---

## 2. One-Shot Rich HTML + `[[X_IMG_k]]` Marker Paste

**Prerequisite**: You MUST first call CDP `click` on the DraftJS body textbox `uid` (`[data-testid="composer"].public-DraftEditor-content`) so DraftJS sets internal `hasFocus = true`. Without a real CDP `click`, DraftJS ignores synthetic `paste` events or queues them unexpectedly.

Then pass the `blocks` array from `blocks.json` (`[["h2", "..."], ["p", "..."], ["p", "[[X_IMG_1]]"], ...]`) into `evaluate_script`:

```javascript
async () => {
  const blocks = /* PASTE blocks.json ARRAY HERE */;
  const editor = document.querySelector('[data-testid="composer"].public-DraftEditor-content');
  if (!editor) return { ok: false, err: 'composer not found' };

  const existing = Array.from(editor.querySelectorAll('[data-block="true"]'));
  if (existing.length > 1 || (existing[0] && existing[0].innerText.trim() !== '')) {
    return { ok: false, err: 'composer not empty — clear with Ctrl+A + Backspace before pasting' };
  }

  editor.focus();
  const html = blocks.map(([tag, content]) => `<${tag}>${content}</${tag}>`).join('');
  const plain = blocks.map(([, content]) => content.replace(/<[^>]+>/g, '')).join('\n\n');

  const dt = new DataTransfer();
  dt.setData('text/html', html);
  dt.setData('text/plain', plain);
  editor.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: dt }));

  await new Promise(r => setTimeout(r, 600));

  // Verify via DraftJS ContentState (non-virtualized!)
  const fiberKey = Object.keys(editor).find(k => k.startsWith('__reactFiber$'));
  let f = editor[fiberKey];
  while (f && !(f.memoizedProps?.editorState && f.memoizedProps?.onChange)) f = f.return;
  const raw = f ? f.memoizedProps.editorState.getCurrentContent().getBlocksAsArray() : [];
  return {
    ok: raw.length === blocks.length,
    expectedBlocks: blocks.length,
    actualBlocks: raw.length,
    h2Count: raw.filter(b => b.getType() === 'header-two').length,
    markerCount: raw.filter(b => /^\[\[X_IMG_\d+\]\]$/.test(b.getText().trim())).length
  };
}
```

---

## 3. Two-Phase Inline Video & Image Upload + Deterministic `OrderedMap` Placement

Why this architecture is 100% immune to viewport virtualization and cursor drift:
- DraftJS virtualizes offscreen blocks when an article is long, so DOM `Range` selection on offscreen `[[X_IMG_k]]` / `[[X_MEDIA_k]]` nodes silently fails.
- Using `scripts/set_clipboard_media.ps1` (`SetFileDropList` / `CF_HDROP`) works identically for **`.mp4`/`.mov` videos** (`mediaCategory: "AmplifyVideo"`) and **`.png`/`.jpg`/`.webp` images** (`mediaCategory: "DraftTweetImage"`).
- **Critical**: Always call `select_page(pageId, bringToFront: true)` once before pasting media files so Chrome owns foreground OS clipboard focus.
- Upload all `N` media files sequentially while focused in `[data-testid="composer"]`:
  - Turn `2k-1`: Run `scripts/set_clipboard_media.ps1 -FilePath "<media_k>"` (**never** run in parallel with `Control+V`).
  - Turn `2k`: Call `press_key` with `key: "Control+V"` (for MP4 videos, allow ~2s for X to create the `AmplifyVideo` entity and finish chunked upload).
- Each `Control+V` creates a genuine X `atomic` `ContentBlock` (`entityType: "MEDIA"`) with a strictly increasing `localMediaId`!
- Once all `N` media items have been pasted (`atomicCount === N`), run this **single deterministic `OrderedMap` swap** script to move every `atomic` block `0..N-1` onto its exact `[[X_IMG_k]]` / `[[X_MEDIA_k]]` marker, strip empty `unstyled` lines, safely anchor `SelectionState`, wait for `刚刚最后保存`, and verify the entire article:

> **Dedup tip**: If `atomicCount > markerCount` (e.g., an accidental duplicate paste), inspect each atomic block's `localMediaId`, `mediaCategory` (`AmplifyVideo` vs `DraftTweetImage`), and rendered `img.naturalWidth x img.naturalHeight` via `[data-offset-key^="${b.getKey()}-"] img`, then map the exact `N` unique `localMediaId`s into `slotMap` and drop the duplicate!

```javascript
async () => {
  await new Promise(r => setTimeout(r, 1500));
  const editor = document.querySelector('[data-testid="composer"].public-DraftEditor-content');
  const getDraft = () => {
    const fiberKey = Object.keys(editor).find(k => k.startsWith('__reactFiber$'));
    let f = editor[fiberKey];
    while (f) {
      if (f.memoizedProps?.editorState && f.memoizedProps?.onChange) return f.memoizedProps;
      if (f.stateNode?.props?.editorState && f.stateNode?.props?.onChange) return f.stateNode.props;
      f = f.return;
    }
    return null;
  };

  let d = getDraft();
  if (!d) return { ok: false, err: 'DraftJS props not found' };
  const EditorState = d.editorState.constructor;
  const content = d.editorState.getCurrentContent();
  const raw = content.getBlocksAsArray();

  // Sort all uploaded atomic image blocks by ascending localMediaId (paste order 1..N)
  const atomicInfos = raw.filter(b => b.getType() === 'atomic').map((b, idx) => {
    const ek = b.getEntityAt(0);
    const ent = ek ? content.getEntity(ek) : null;
    const localId = ent?.getData()?.mediaItems?.[0]?.localMediaId ?? idx;
    return { block: b, localId };
  }).sort((a, b) => a.localId - b.localId);

  const markerRe = /^\[\[X_(?:IMG|MEDIA)_(\d+)\]\]$/;
  const markerCount = raw.filter(b => markerRe.test(b.getText().trim())).length;
  if (atomicInfos.length !== markerCount) {
    return {
      ok: false,
      err: `Atomic count (${atomicInfos.length}) != marker count (${markerCount})`,
      localIds: atomicInfos.map(x => x.localId)
    };
  }

  // Replace [[X_IMG_k]] / [[X_MEDIA_k]] with atomicInfos[k - 1] and drop empty unstyled blocks
  const rebuilt = [];
  for (const b of raw) {
    if (b.getType() === 'atomic') continue;
    const txt = b.getText().trim();
    if (!txt) continue;
    const m = txt.match(markerRe);
    if (m) {
      const k = parseInt(m[1], 10);
      rebuilt.push(atomicInfos[k - 1].block);
      continue;
    }
    rebuilt.push(b);
  }

  // IMPORTANT: Always update SelectionState to a surviving non-atomic block key
  // BEFORE pushing blockMap changes, otherwise X's _getPlaintextFromCurrentBlock throws!
  const firstValid = rebuilt.find(b => b.getType() !== 'atomic') || rebuilt[0];
  const safeSel = d.editorState.getSelection().merge({
    anchorKey: firstValid.getKey(),
    anchorOffset: 0,
    focusKey: firstValid.getKey(),
    focusOffset: 0,
    isBackward: false,
    hasFocus: false
  });

  const OrderedMap = content.getBlockMap().constructor;
  const newBlockMap = OrderedMap(rebuilt.map(b => [b.getKey(), b]));
  const newContent = content.merge({
    blockMap: newBlockMap,
    selectionBefore: safeSel,
    selectionAfter: safeSel
  });

  let nextState = EditorState.push(d.editorState, newContent, 'insert-fragment');
  nextState = EditorState.acceptSelection(nextState, safeSel);
  d.onChange(nextState);

  // Wait for X media upload completion (no blob: URLs) and draft auto-save
  for (let i = 0; i < 24; i++) {
    await new Promise(r => setTimeout(r, 500));
    const blobs = Array.from(document.querySelectorAll('img')).filter(img => img.src.startsWith('blob:')).length;
    const saveText = Array.from(document.querySelectorAll('h2')).find(h => h.innerText.includes('草稿') || h.innerText.includes('Draft'))?.innerText || '';
    if (blobs === 0 && (saveText.includes('刚刚最后保存') || saveText.includes('Last saved just now'))) break;
  }

  // Scroll all containers back to the top
  window.scrollTo(0, 0);
  document.querySelectorAll('*').forEach(el => { if (el.scrollTop > 0) el.scrollTop = 0; });

  d = getDraft();
  const finalBlocks = d.editorState.getCurrentContent().getBlocksAsArray();
  const saveHeading = Array.from(document.querySelectorAll('h2')).find(h => h.innerText.includes('草稿') || h.innerText.includes('Draft'))?.innerText;
  const titleVal = document.querySelector('textarea[placeholder="添加标题"], textarea[placeholder="Add a title"]')?.value;
  const coverImg = Array.from(document.querySelectorAll('img')).find(el => el.src.includes('pbs.twimg.com/media/'));
  const pendingBlobs = Array.from(document.querySelectorAll('img')).filter(img => img.src.startsWith('blob:')).length;

  return {
    ok: true,
    url: location.href,
    titleVal,
    hasCoverImg: !!coverImg,
    pendingBlobs,
    saveHeading,
    totalBlocks: finalBlocks.length,
    atomicCount: finalBlocks.filter(b => b.getType() === 'atomic').length,
    h2Count: finalBlocks.filter(b => b.getType() === 'header-two').length,
    emptyCount: finalBlocks.filter(b => b.getType() !== 'atomic' && b.getText().trim() === '').length,
    remainingMarkers: finalBlocks.filter(b => b.getText().includes('X_IMG_')).length,
    imagePositions: finalBlocks.map((b, i) => b.getType() === 'atomic' ? {
      idx: i,
      before: finalBlocks[i - 1]?.getText().slice(0, 28),
      after: finalBlocks[i + 1]?.getText().slice(0, 32)
    } : null).filter(Boolean)
  };
}
```

---

## 4. Extracting Original PNGs from an Open WeChat Official Account (`mp.weixin.qq.com`) Tab

When the user says inline screenshots were pasted into a WeChat Official Account article (stored as `粘贴图片_*.png` without standalone local files) and `mp.weixin.qq.com` is open in Chrome:

1. Read recent published articles via same-origin `fetch` inside the `mp.weixin.qq.com` tab (read-only; never navigate the user's WeChat tab):
   `/cgi-bin/appmsgpublish?sub=list&begin=0&count=5&token=${token}&lang=zh_CN&f=json&ajax=1`
2. Fetch the article's `content_url` (`https://mp.weixin.qq.com/s/...`), walk `#js_content` in document order to map every `<img>` (`data-src`) to its surrounding paragraphs/captions, and replace `/640?wx_fmt=png` with `/0?wx_fmt=png` to download the **full uncompressed original PNGs**.

---

## 5. Standard Short X Post / Multi-Post Thread (`https://x.com/compose/post`)

When the user wants a regular **X Post or Thread (普通推文 / 串推)** instead of a longform X Article:
1. Open `https://x.com/compose/post` via `new_page`.
2. `take_snapshot` -> click the post composer textbox (`[data-testid="tweetTextarea_0"]`).
3. Paste text via synthetic `ClipboardEvent('paste')` (`text/plain`), checking X's character counter (`[data-testid="tweetTextInput_0_label"]` or progress indicator).
4. For up to 4 images per post: run `scripts/set_clipboard_image.ps1` -> `press_key("Control+V")` while focused in `[data-testid="tweetTextarea_0"]`, waiting for `pbs.twimg.com` preview thumbnails.
5. For threads (串推): click `[data-testid="addButton"]` (`添加另一条帖子`) to add `[data-testid="tweetTextarea_1"]`, etc.
6. Respect the **Publish Mode Gate**:
   - **Draft mode (`等我发布`)**: Click the close/save-draft flow or leave open in `[data-testid="tweetTextarea_0"]` without clicking `[data-testid="tweetButton"]`.
   - **Auto-publish mode (`直接发布`)**: Click `[data-testid="tweetButton"]` only after verifying text & media thumbnails have finished uploading.
