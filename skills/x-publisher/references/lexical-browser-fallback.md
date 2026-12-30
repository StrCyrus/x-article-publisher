# X Articles Built-In Browser Fallback (Lexical Editor Runbook)

Use this runbook when Chrome DevTools MCP (`chrome-devtools-plugin_chrome-devtools`) is unavailable and you are staging an X Article draft via a Playwright-driven built-in browser subagent (`x.com/compose/articles/edit/<draftId>`).

---

## 1. Critical Anti-Hang Guardrail

- **NEVER call `page.locator('body').ariaSnapshot()`** on X Articles after clicking the `+` (`插入` / `Insert`) button or while any Lexical portal menu is open. Snapshotting the full `body` tree on X frequently hangs the browser renderer for 60s+ and locks the tab.
- Always query **lightweight scoped locators** inside `editor = page.getByRole('textbox', { name: '文章正文' })` (or `"Article body"` in English UI):
  - `editor.locator('h2').allInnerTexts()`
  - `editor.locator('blockquote').allInnerTexts()`
  - `editor.locator('a').all()`
  - `editor.locator('img').count()`
  - `(await editor.innerHTML()).slice(-800)`

---

## 2. Proven Lexical Keyboard & Markdown Insertion Pattern

X Articles' Lexical editor natively compiles Markdown triggers cleanly when driven via Playwright keyboard APIs (even when `page.evaluate` / synthetic clipboard `DataTransfer` paste is restricted by sandbox policy):

| Element | Trigger / Action | Notes |
| --- | --- | --- |
| **Heading `<h2>`** | `await page.keyboard.type('# ')` | Single `# ` produces `<h2>`. Do **not** type `## ` (produces `<h3>`). |
| **Blockquote `<blockquote>`** | `await page.keyboard.type('> ')` | After finishing the quote text, press `Enter` and verify the cursor exited `<blockquote>` (press `Enter` a second time if Lexical stayed inside the quote) so the following `<p>` is never swallowed. |
| **Inline Bold `<strong>`** | `Control+b` → `keyboard.insertText(text)` → `Control+b` | Works cleanly inside paragraphs without selecting text backwards. |
| **Clickable Link `<a href>`** | `await page.keyboard.insertText('[' + label + '](' + url); await page.keyboard.type(')');` | `insertText` avoids slow character typing and `@mention` popups; typing the closing `)` triggers native Lexical Markdown link compilation into a real `<a>` element. |
| **Paragraph Break** | `await page.keyboard.press('Enter')` | Keep one clean paragraph per block. |

### Reference Block/Run Parser (for Pre-Chunked HTML JSON)

```js
function decodeEntities(s) {
  return s.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"');
}
function parseBlocks(html) {
  const blocks = [];
  const blockRe = /<(p|h2|blockquote)>([\s\S]*?)<\/\1>/g;
  let m;
  while ((m = blockRe.exec(html)) !== null) {
    const tag = m[1], inner = m[2], runs = [];
    const tokenRe = /<strong>([\s\S]*?)<\/strong>|<a href="([^"]+)">([\s\S]*?)<\/a>|([^<]+)/g;
    let t;
    while ((t = tokenRe.exec(inner)) !== null) {
      if (t[1] !== undefined) runs.push({ type: 'bold', text: decodeEntities(t[1]) });
      else if (t[2] !== undefined) runs.push({ type: 'link', href: decodeEntities(t[2]), text: decodeEntities(t[3]) });
      else if (t[4] !== undefined) runs.push({ type: 'text', text: decodeEntities(t[4]) });
    }
    blocks.push({ tag, runs });
  }
  return blocks;
}
```

---

## 3. Inline Image Upload & Step Pacing

- **Pace 1 chunk + 1 inline image per browser script step** so each step finishes well within ~15s and never hits timeouts.
- Upload each staged bare image filename cleanly via the editor's Insert menu:

```js
const plusBtn = page.getByRole('button', { name: '插入' }).last();
await plusBtn.click({ force: true });
await page.waitForTimeout(400);
const fcPromise = page.waitForEvent('filechooser', { timeout: 6000 });
await page.getByRole('menuitem', { name: '媒体' }).click();
const fc = await fcPromise;
await fc.setFiles(uploadFilename);

await editor.locator('img').nth(slotIndex).waitFor({ state: 'visible', timeout: 25000 });
await page.waitForTimeout(2000);
```

- After each upload, check `(await editor.innerHTML()).slice(-800)` and ensure the cursor rests inside a fresh empty `<p>` **below** the newly inserted image figure (not inside an image caption/alt input) before inserting the next chunk.
- If a floating selection toolbar obstructs clicks, press `Escape` first.

---

## 4. Mandatory Draft Verification Checklist (Before Stopping)

1. Wait `3000ms` after the final chunk and confirm auto-save status shows `草稿 · 已保存` / `Saved`.
2. Verify programmatically:
   - Exact verbatim title & visible cover image (`img[alt="文章封面图片"]`)
   - Exact `h2` count, `blockquote` count (none swallowing following prose), and unique rendered inline `img` count (`complete && naturalWidth > 0`)
   - Exact clickable `<a>` count and `rawMdLinksCount === 0` (zero uncompiled `](https://` text)
   - Zero leftover `[[X_IMG_` markers and exact opening/closing lines
   - `发布` / `Publish` button **NOT clicked** (in default Draft Mode)
3. Scroll cleanly back to the top so Cover + Title + `已保存` + unclicked `发布` button appear in the final verification screenshot.
