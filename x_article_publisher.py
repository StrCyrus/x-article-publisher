#!/usr/bin/env python3
"""
x_article_publisher.py — Standalone CLI to publish or stage rich X Articles
(5:2 cover banner, H2 headings, inline bold, hyperlinks, inline images, and MP4 videos)
into an already-logged-in Chrome browser over CDP (Chrome DevTools Protocol).

Usage:
  # 1. Start Chrome with remote debugging enabled (or enable chrome://inspect/#remote-debugging)
  # 2. Stage as draft (safe default — never clicks Publish):
  python x_article_publisher.py --input article.docx --cover cover.jpg --video demo.mp4

  # 3. Preprocess only without opening Chrome:
  python x_article_publisher.py --input article.md --dry-run

  # 4. Stage, verify, and publish live:
  python x_article_publisher.py --input article.docx --publish
"""

import argparse
import base64
import json
import mimetypes
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from prepare_x_article import fit_cover_5x2, parse_docx, parse_markdown


def discover_cdp_endpoint(explicit_url: str = "") -> str:
    """Resolve Chrome CDP endpoint from --cdp-url or Chrome's DevToolsActivePort."""
    if explicit_url:
        return explicit_url.rstrip("/")

    candidates = []
    sys_name = platform.system()
    if sys_name == "Windows":
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            candidates.append(Path(local_app) / "Google" / "Chrome" / "User Data" / "DevToolsActivePort")
    elif sys_name == "Darwin":
        candidates.append(Path.home() / "Library/Application Support/Google/Chrome/DevToolsActivePort")
    else:
        candidates.append(Path.home() / ".config/google-chrome/DevToolsActivePort")
        candidates.append(Path.home() / ".config/chromium/DevToolsActivePort")

    for port_file in candidates:
        if port_file.exists():
            lines = [ln.strip() for ln in port_file.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
            if len(lines) >= 2:
                return f"ws://127.0.0.1:{lines[0]}{lines[1]}"
            if len(lines) == 1:
                return f"http://127.0.0.1:{lines[0]}"

    return "http://127.0.0.1:9222"


def insert_video_marker(blocks: list, media_files: list, video_path: str, after_text: str, caption: str) -> tuple:
    """Insert a video marker + optional caption into blocks and align media_files order."""
    video_abs = os.path.abspath(video_path)
    # Find insertion index in blocks
    insert_at = None
    if after_text:
        for i, (_, content) in enumerate(blocks):
            plain = content.replace("<strong>", "").replace("</strong>", "")
            if after_text in plain:
                insert_at = i + 1
                break
    if insert_at is None:
        # Default: right before the first H2 heading (after opening hook)
        for i, (tag, _) in enumerate(blocks):
            if tag == "h2":
                insert_at = i
                break
    if insert_at is None:
        insert_at = len(blocks)

    # Insert temporary marker and then renumber all [[X_MEDIA_1..N]] cleanly in reading order
    new_blocks = list(blocks)
    insert_items = [["p", f"[[__VIDEO__:{video_abs}]]"]]
    if caption:
        insert_items.append(["p", caption])
    new_blocks[insert_at:insert_at] = insert_items

    # Rebuild unified media list and [[X_MEDIA_k]] markers in strict document order
    ordered_media = []
    final_blocks = []
    img_idx = 0
    for tag, content in new_blocks:
        if content.startswith("[[__VIDEO__:"):
            vpath = content[len("[[__VIDEO__:") : -2]
            ordered_media.append(vpath)
            final_blocks.append(["p", f"[[X_MEDIA_{len(ordered_media)}]]"])
        elif content.startswith("[[X_IMG_") and content.endswith("]]"):
            ordered_media.append(media_files[img_idx])
            img_idx += 1
            final_blocks.append(["p", f"[[X_MEDIA_{len(ordered_media)}]]"])
        else:
            final_blocks.append([tag, content])

    return final_blocks, ordered_media


def paste_media_file_to_composer(page, file_path: str, is_windows_clipboard_fallback: bool = True) -> dict:
    """Paste a local image or MP4 video file into X Articles' focused DraftJS composer."""
    fpath = Path(file_path)
    mime, _ = mimetypes.guess_type(str(fpath))
    if not mime:
        ext = fpath.suffix.lower()
        mime = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(ext, "application/octet-stream")

    before_cnt = page.evaluate(
        """() => {
            const ed = document.querySelector('[data-testid="composer"].public-DraftEditor-content');
            const fk = Object.keys(ed).find(k => k.startsWith('__reactFiber$'));
            let f = ed[fk];
            while (f && !(f.memoizedProps?.editorState && f.memoizedProps?.onChange)) f = f.return;
            return f ? f.memoizedProps.editorState.getCurrentContent().getBlocksAsArray().filter(b => b.getType() === 'atomic').length : 0;
        }"""
    )

    # Method 1 (Cross-platform): Synthetic ClipboardEvent('paste') with File bytes via DataTransfer
    b64 = base64.b64encode(fpath.read_bytes()).decode("ascii")
    page.evaluate(
        """({ b64, name, mime }) => {
            const ed = document.querySelector('[data-testid="composer"].public-DraftEditor-content');
            if (!ed) throw new Error('Composer not found');
            ed.focus();
            const bin = atob(b64);
            const bytes = new Uint8Array(bin.length);
            for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
            const file = new File([bytes], name, { type: mime });
            const dt = new DataTransfer();
            dt.items.add(file);
            ed.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: dt }));
        }""",
        {"b64": b64, "name": fpath.name, "mime": mime},
    )

    # Wait up to 4s to see if DraftJS accepted the synthetic file paste
    for _ in range(16):
        time.sleep(0.25)
        after_cnt = page.evaluate(
            """() => {
                const ed = document.querySelector('[data-testid="composer"].public-DraftEditor-content');
                const fk = Object.keys(ed).find(k => k.startsWith('__reactFiber$'));
                let f = ed[fk];
                while (f && !(f.memoizedProps?.editorState && f.memoizedProps?.onChange)) f = f.return;
                return f ? f.memoizedProps.editorState.getCurrentContent().getBlocksAsArray().filter(b => b.getType() === 'atomic').length : 0;
            }"""
        )
        if after_cnt > before_cnt:
            return {"ok": True, "method": "synthetic_paste", "atomic_count": after_cnt}

    # Method 2 (Windows fallback): SetFileDropList + real Ctrl+V
    if is_windows_clipboard_fallback and platform.system() == "Windows":
        ps_script = Path(__file__).parent / "skills" / "x-publisher" / "scripts" / "set_clipboard_media.ps1"
        if ps_script.exists():
            subprocess.run(
                ["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(ps_script), "-FilePath", str(fpath)],
                check=True,
                capture_output=True,
                text=True,
            )
            page.bring_to_front()
            page.keyboard.press("Control+V")
            for _ in range(24):
                time.sleep(0.3)
                after_cnt = page.evaluate(
                    """() => {
                        const ed = document.querySelector('[data-testid="composer"].public-DraftEditor-content');
                        const fk = Object.keys(ed).find(k => k.startsWith('__reactFiber$'));
                        let f = ed[fk];
                        while (f && !(f.memoizedProps?.editorState && f.memoizedProps?.onChange)) f = f.return;
                        return f ? f.memoizedProps.editorState.getCurrentContent().getBlocksAsArray().filter(b => b.getType() === 'atomic').length : 0;
                    }"""
                )
                if after_cnt > before_cnt:
                    return {"ok": True, "method": "win_clipboard_ctrl_v", "atomic_count": after_cnt}

    raise RuntimeError(f"Failed to paste media file into X Article composer: {fpath}")


def publish_to_x(args) -> dict:
    work_dir = Path(args.out_dir) if args.out_dir else Path(tempfile.mkdtemp(prefix="x_article_"))
    work_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(args.input).suffix.lower()
    use_first_as_cover = args.first_docx_image_is_cover or (not args.cover)
    if ext == ".docx":
        parsed = parse_docx(args.input, str(work_dir), first_image_is_cover=use_first_as_cover)
    else:
        parsed = parse_markdown(args.input)

    title = args.title or parsed["title"]
    if not title:
        raise ValueError("Article title is empty. Pass --title or ensure the input document starts with a title.")

    cover_src = args.cover or parsed["extracted_cover"]
    cover_5x2 = None
    cover_info = None
    if cover_src:
        if not os.path.exists(cover_src):
            raise FileNotFoundError(f"Cover image not found: {cover_src}")
        cover_5x2 = str(work_dir / "cover_5x2.png")
        cover_info = fit_cover_5x2(cover_src, cover_5x2, mode=args.cover_mode)
        if args.save_cover_to:
            Path(args.save_cover_to).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cover_5x2, args.save_cover_to)

    blocks = parsed["blocks"]
    media_files = parsed["inline_images"]

    if args.video:
        if not os.path.exists(args.video):
            raise FileNotFoundError(f"Video file not found: {args.video}")
        blocks, media_files = insert_video_marker(blocks, media_files, args.video, args.video_after, args.video_caption)
    else:
        # Normalize [[X_IMG_k]] -> [[X_MEDIA_k]]
        blocks = [
            [tag, content.replace("[[X_IMG_", "[[X_MEDIA_") if content.startswith("[[X_IMG_") else content]
            for tag, content in blocks
        ]

    manifest = {
        "title": title,
        "cover_5x2": cover_5x2,
        "cover_info": cover_info,
        "media_files": media_files,
        "total_blocks": len(blocks),
        "h2_count": sum(1 for t, _ in blocks if t == "h2"),
        "media_count": len(media_files),
    }
    (work_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (work_dir / "blocks.json").write_text(json.dumps(blocks, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.dry_run:
        print(json.dumps({"dry_run": True, "work_dir": str(work_dir), "manifest": manifest}, ensure_ascii=False, indent=2))
        return manifest

    from playwright.sync_api import sync_playwright

    cdp_endpoint = discover_cdp_endpoint(args.cdp_url)
    print(f"[INFO] Connecting to Chrome over CDP: {cdp_endpoint}")

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_endpoint)
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.new_page()
        page.set_default_timeout(30000)

        print("[INFO] Opening https://x.com/compose/articles ...")
        try:
            page.goto("https://x.com/compose/articles", wait_until="domcontentloaded", timeout=30000)
        except Exception:
            pass

        if "login" in page.url or "onboarding" in page.url:
            raise RuntimeError("X account is not logged in inside this Chrome profile. Please sign in to x.com first.")

        # Click "Write" / "撰写" / "create" button to create a new article draft
        page.wait_for_selector('a[href="/compose/articles"], button[aria-label="create"]', timeout=20000)
        create_btn = page.locator('button[aria-label="create"]').first
        if create_btn.count() > 0:
            create_btn.click()
        else:
            page.locator('a[href="/compose/articles"]').last.click()

        page.wait_for_url("**/compose/articles/edit/**", timeout=20000)
        page.wait_for_selector('textarea[placeholder="添加标题"], textarea[placeholder="Add a title"]', timeout=20000)
        draft_url = page.url
        print(f"[INFO] Draft created: {draft_url}")

        # 1. Fill Title
        title_box = page.locator('textarea[placeholder="添加标题"], textarea[placeholder="Add a title"]').first
        title_box.fill(title)

        # 2. Upload 5:2 Cover Banner
        if cover_5x2:
            print(f"[INFO] Uploading 5:2 cover banner: {cover_5x2}")
            file_input = page.locator('input[data-testid="fileInput"]').first
            file_input.set_input_files(cover_5x2)
            apply_btn = page.locator('[role="dialog"] button:has-text("应用"), [role="dialog"] button:has-text("Apply")').first
            apply_btn.wait_for(state="visible", timeout=15000)
            apply_btn.click()
            apply_btn.wait_for(state="hidden", timeout=15000)

        # 3. Focus DraftJS composer with a real click & paste rich HTML + [[X_MEDIA_k]] markers in one shot
        composer = page.locator('[data-testid="composer"].public-DraftEditor-content').first
        composer.click()
        time.sleep(0.3)

        paste_res = page.evaluate(
            """async (blocks) => {
                const editor = document.querySelector('[data-testid="composer"].public-DraftEditor-content');
                editor.focus();
                const html = blocks.map(([tag, content]) => `<${tag}>${content}</${tag}>`).join('');
                const plain = blocks.map(([, content]) => content.replace(/<[^>]+>/g, '')).join('\\n\\n');
                const dt = new DataTransfer();
                dt.setData('text/html', html);
                dt.setData('text/plain', plain);
                editor.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: dt }));
                await new Promise(r => setTimeout(r, 600));
                const fk = Object.keys(editor).find(k => k.startsWith('__reactFiber$'));
                let f = editor[fk];
                while (f && !(f.memoizedProps?.editorState && f.memoizedProps?.onChange)) f = f.return;
                const raw = f ? f.memoizedProps.editorState.getCurrentContent().getBlocksAsArray() : [];
                return { expected: blocks.length, actual: raw.length };
            }""",
            blocks,
        )
        print(f"[INFO] Pasted text blocks: {paste_res}")

        # 4. Batch-upload all inline images & MP4 videos, then swap into exact [[X_MEDIA_k]] markers via OrderedMap
        if media_files:
            for idx, mfile in enumerate(media_files, start=1):
                print(f"[INFO] Uploading media {idx}/{len(media_files)}: {Path(mfile).name}")
                res = paste_media_file_to_composer(page, mfile)
                print(f"       -> {res}")
                # Extra settle time for MP4 videos
                if Path(mfile).suffix.lower() in (".mp4", ".mov"):
                    time.sleep(2.0)
                else:
                    time.sleep(0.8)

            swap_res = page.evaluate(
                """async () => {
                    await new Promise(r => setTimeout(r, 1200));
                    const editor = document.querySelector('[data-testid="composer"].public-DraftEditor-content');
                    const getDraft = () => {
                        const fk = Object.keys(editor).find(k => k.startsWith('__reactFiber$'));
                        let f = editor[fk];
                        while (f) {
                            if (f.memoizedProps?.editorState && f.memoizedProps?.onChange) return f.memoizedProps;
                            if (f.stateNode?.props?.editorState && f.stateNode?.props?.onChange) return f.stateNode.props;
                            f = f.return;
                        }
                        return null;
                    };
                    let d = getDraft();
                    const EditorState = d.editorState.constructor;
                    const content = d.editorState.getCurrentContent();
                    const raw = content.getBlocksAsArray();

                    const atomicInfos = raw.filter(b => b.getType() === 'atomic').map((b, idx) => {
                        const ek = b.getEntityAt(0);
                        const ent = ek ? content.getEntity(ek) : null;
                        const item = ent?.getData()?.mediaItems?.[0];
                        return { block: b, localId: item?.localMediaId ?? idx, category: item?.mediaCategory, mediaId: item?.mediaId };
                    }).sort((a, b) => a.localId - b.localId);

                    const markerRe = /^\\[\\[X_MEDIA_(\\d+)\\]\\]$/;
                    const markerCount = raw.filter(b => markerRe.test(b.getText().trim())).length;
                    if (atomicInfos.length !== markerCount) {
                        return { ok: false, err: `atomic (${atomicInfos.length}) != markers (${markerCount})` };
                    }

                    const rebuilt = [];
                    for (const b of raw) {
                        if (b.getType() === 'atomic') continue;
                        const txt = b.getText().trim();
                        if (!txt) continue;
                        const m = txt.match(markerRe);
                        if (m) {
                            rebuilt.push(atomicInfos[parseInt(m[1], 10) - 1].block);
                            continue;
                        }
                        rebuilt.push(b);
                    }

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
                    const newContent = content.merge({
                        blockMap: OrderedMap(rebuilt.map(b => [b.getKey(), b])),
                        selectionBefore: safeSel,
                        selectionAfter: safeSel
                    });
                    let nextState = EditorState.push(d.editorState, newContent, 'insert-fragment');
                    nextState = EditorState.acceptSelection(nextState, safeSel);
                    d.onChange(nextState);
                    return { ok: true, swapped: atomicInfos.length };
                }"""
            )
            if not swap_res.get("ok"):
                raise RuntimeError(f"OrderedMap media placement failed: {swap_res}")
            print(f"[INFO] Media blocks placed cleanly: {swap_res}")

        # 5. Wait for X auto-save & scroll back to top
        for _ in range(24):
            time.sleep(0.5)
            saved = page.evaluate(
                """() => {
                    const h = Array.from(document.querySelectorAll('h2')).find(el => el.innerText.includes('草稿') || el.innerText.includes('Draft'))?.innerText || '';
                    return h.includes('刚刚最后保存') || h.includes('Last saved just now');
                }"""
            )
            if saved:
                break

        page.evaluate("() => { window.scrollTo(0, 0); document.querySelectorAll('*').forEach(e => { if (e.scrollTop > 0) e.scrollTop = 0; }); }")

        result = {
            "status": "draft_saved",
            "draft_url": page.url,
            "title": title,
            "blocks": len(blocks),
            "media_count": len(media_files),
        }

        # 6. Optional Live Publish (only with --publish)
        if args.publish:
            print("[INFO] --publish specified: opening Publish dialog...")
            pub_btn = page.locator('button:has-text("发布"), button:has-text("Publish")').first
            pub_btn.click()
            confirm_btn = page.locator('[role="dialog"] button:has-text("发布"), [role="dialog"] button:has-text("Publish")').first
            confirm_btn.wait_for(state="visible", timeout=15000)
            confirm_btn.click()
            page.wait_for_url("**/status/**", timeout=30000)
            result["status"] = "published"
            result["published_url"] = page.url
            print(f"[SUCCESS] Published live: {page.url}")
        else:
            print(f"[SUCCESS] Draft saved and ready for review: {page.url}")

        print(json.dumps(result, ensure_ascii=False, indent=2))
        return result


def main():
    ap = argparse.ArgumentParser(description="Automated X Articles publisher (cover, rich text, inline images & MP4 video).")
    ap.add_argument("--input", required=True, help="Path to .docx, .md, or .txt article file")
    ap.add_argument("--title", default="", help="Override article title")
    ap.add_argument("--cover", default="", help="Path to cover banner image (optional if .docx has a leading cover image)")
    ap.add_argument("--cover-mode", choices=["auto", "extend", "crop"], default="auto", help="5:2 cover adaptation mode")
    ap.add_argument("--first-docx-image-is-cover", action="store_true", help="Treat leading image in .docx as cover")
    ap.add_argument("--video", default="", help="Optional local .mp4/.mov video to embed in the article")
    ap.add_argument("--video-after", default="", help="Substring of the paragraph after which to insert --video (defaults to before first H2)")
    ap.add_argument("--video-caption", default="", help="Optional caption line placed immediately below the embedded video")
    ap.add_argument("--cdp-url", default="", help="Chrome CDP endpoint (e.g. http://127.0.0.1:9222); auto-discovers DevToolsActivePort if omitted")
    ap.add_argument("--out-dir", default="", help="Optional directory to store prepared manifest, blocks.json, and cover_5x2.png")
    ap.add_argument("--save-cover-to", default="", help="Optional path to save a copy of the 5:2 cover PNG")
    ap.add_argument("--dry-run", action="store_true", help="Only parse and prepare assets locally without connecting to Chrome")
    ap.add_argument("--publish", action="store_true", help="Click Publish automatically after verification (default: save draft only)")
    args = ap.parse_args()
    publish_to_x(args)


if __name__ == "__main__":
    main()
