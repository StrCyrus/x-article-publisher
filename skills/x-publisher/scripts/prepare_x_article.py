#!/usr/bin/env python3
"""
Preprocess an article (.docx or .md/.txt) and optional cover image for X Articles.

Features:
1. Parses .docx (OpenXML) or Markdown (.md/.txt) into:
   - title (str)
   - blocks: list of [tag, html_content] where tag is 'h2' or 'p', preserving
     inline <strong> bold runs, <a href="..."> hyperlinks, and [[X_IMG_k]] markers
   - inline_images: ordered list of absolute paths to extracted/resolved inline images
2. Adapts any cover image to X Articles' 5:2 (2.5:1) header ratio without cropping
   vertical content when the source is narrower than 5:2 (e.g. 16:9 banners with
   top/bottom text badges), using smooth edge background extension + cosine feathering.
3. Writes manifest.json and blocks.json to --out-dir.
"""

import argparse
import html
import json
import os
import re
import shutil
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image


URL_RE = re.compile(r'(https?://[^\s<>"\'），。；）】]+)')


def linkify_escaped(escaped_text: str) -> str:
    return URL_RE.sub(r'<a href="\1">\1</a>', escaped_text)


def fit_cover_5x2(src_path: str, dst_path: str, mode: str = "auto", seed: int = 12) -> dict:
    im = Image.open(src_path).convert("RGB")
    arr = np.array(im).astype(np.float32)
    h, w, _ = arr.shape
    ratio = w / float(h)
    target_ratio = 2.5

    if abs(ratio - target_ratio) <= 0.04:
        im.save(dst_path, "PNG")
        return {"src_size": [w, h], "out_size": [w, h], "mode": "passthrough"}

    if ratio > target_ratio:
        target_w = int(round(h * target_ratio))
        x0 = (w - target_w) // 2
        cropped = np.clip(arr[:, x0 : x0 + target_w, :], 0, 255).astype(np.uint8)
        Image.fromarray(cropped).save(dst_path, "PNG")
        return {"src_size": [w, h], "out_size": [target_w, h], "mode": "crop_width"}

    # Decide between clean photographic vertical crop vs. horizontal background extension:
    # Graphic/UI covers have smooth, low-variance left/right margins; full-bleed photos have high edge variance.
    chosen = mode
    if chosen == "auto":
        edge_std = float(
            np.mean([
                arr[:, : max(8, w // 32), :].std(axis=0).mean(),
                arr[:, -max(8, w // 32) :, :].std(axis=0).mean(),
            ])
        )
        chosen = "crop" if edge_std > 24.0 else "extend"

    if chosen == "crop":
        target_h = int(round(w / target_ratio))
        # Slight downward bias (55%) preserves lower-third hero subjects & titles in 16:9 photos
        y0 = max(0, min(h - target_h, int(round((h - target_h) * 0.55))))
        cropped = np.clip(arr[y0 : y0 + target_h, :, :], 0, 255).astype(np.uint8)
        Image.fromarray(cropped).save(dst_path, "PNG")
        return {"src_size": [w, h], "out_size": [w, target_h], "mode": "crop_vertical_5x2", "y0": y0}

    # Horizontal background extension (preserves 100% vertical height for graphic covers with top/bottom badges)
    target_w = int(round(h * target_ratio))
    if target_w % 2 == 1:
        target_w += 1
    left_pad = (target_w - w) // 2
    right_pad = target_w - w - left_pad

    corners = np.concatenate(
        [
            arr[: max(16, h // 8), : max(16, w // 12), :].reshape(-1, 3),
            arr[-max(16, h // 8) :, : max(16, w // 12), :].reshape(-1, 3),
            arr[: max(16, h // 8), -max(16, w // 12) :, :].reshape(-1, 3),
            arr[-max(16, h // 8) :, -max(16, w // 12) :, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_color = np.median(corners, axis=0)
    is_dark = float(bg_color.mean()) < 60.0

    left_edge = arr[:, :6, :].mean(axis=1, keepdims=True)
    right_edge = arr[:, -6:, :].mean(axis=1, keepdims=True)
    if is_dark:
        left_edge = np.minimum(left_edge, bg_color + 18.0)
        right_edge = np.minimum(right_edge, bg_color + 18.0)

    rng = np.random.default_rng(seed)
    canvas = np.zeros((h, target_w, 3), dtype=np.float32)

    xl = np.linspace(0.0, 1.0, left_pad, dtype=np.float32)[None, :, None]
    xr = np.linspace(1.0, 0.0, right_pad, dtype=np.float32)[None, :, None]
    canvas[:, :left_pad, :] = (
        (1.0 - xl**1.6) * bg_color[None, None, :]
        + (xl**1.6) * left_edge
        + rng.normal(0, 0.7, (h, left_pad, 3))
    )
    canvas[:, left_pad : left_pad + w, :] = arr
    canvas[:, left_pad + w :, :] = (
        (1.0 - xr**1.6) * bg_color[None, None, :]
        + (xr**1.6) * right_edge
        + rng.normal(0, 0.7, (h, right_pad, 3))
    )

    blend_w = min(20, w // 10)
    for k in range(blend_w):
        t = 0.5 - 0.5 * np.cos(np.pi * (k + 0.5) / blend_w)
        canvas[:, left_pad + k, :] = (1.0 - t) * left_edge[:, 0, :] + t * arr[:, k, :]
        orig_r = arr[:, w - 1 - k, :]
        ext_r = right_edge[:, 0, :]
        if is_dark:
            lum = orig_r.max(axis=1, keepdims=True)
            wb = np.clip((lum - float(bg_color.max()) - 20.0) / 30.0, 0.0, 1.0)
            blended = (1.0 - t) * ext_r + t * orig_r
            canvas[:, left_pad + w - 1 - k, :] = wb * orig_r + (1.0 - wb) * blended
        else:
            canvas[:, left_pad + w - 1 - k, :] = (1.0 - t) * ext_r + t * orig_r

    out_im = Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8))
    out_im.save(dst_path, "PNG")
    return {"src_size": [w, h], "out_size": [target_w, h], "mode": "extend_horizontal_5x2"}


def parse_docx(docx_path: str, out_dir: str, first_image_is_cover: bool = False) -> dict:
    ext_dir = os.path.join(out_dir, "docx_unpacked")
    if os.path.exists(ext_dir):
        shutil.rmtree(ext_dir)
    os.makedirs(ext_dir, exist_ok=True)

    with zipfile.ZipFile(docx_path, "r") as zf:
        zf.extractall(ext_dir)

    rels_path = os.path.join(ext_dir, "word", "_rels", "document.xml.rels")
    rels = {}
    if os.path.exists(rels_path):
        for rel in ET.parse(rels_path).getroot():
            rels[rel.attrib["Id"]] = rel.attrib["Target"]

    ns = {
        "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
        "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
        "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    }
    body = ET.parse(os.path.join(ext_dir, "word", "document.xml")).getroot().find("w:body", ns)

    def render_runs(parent, is_heading: bool = False) -> str:
        parts = []
        for child in parent:
            tag = child.tag.split("}")[-1]
            if tag == "r":
                txt = "".join(t.text for t in child.findall(".//w:t", ns) if t.text)
                if not txt:
                    continue
                rPr = child.find("w:rPr", ns)
                is_b = False
                if rPr is not None:
                    b_el = rPr.find("w:b", ns)
                    if b_el is not None and b_el.attrib.get(f"{{{ns['w']}}}val", "true") not in ("0", "false"):
                        is_b = True
                esc = linkify_escaped(html.escape(txt))
                parts.append(f"<strong>{esc}</strong>" if (is_b and not is_heading) else esc)
            elif tag == "hyperlink":
                rid = child.attrib.get(f"{{{ns['r']}}}id", "")
                href = rels.get(rid, "")
                txt = html.escape("".join(t.text for t in child.findall(".//w:t", ns) if t.text))
                parts.append(f'<a href="{html.escape(href)}">{txt}</a>' if href else txt)
        return "".join(parts)

    sec_re = re.compile(r"^([一二三四五六七八九十]+、|第[一二三四五六七八九十0-9]+[章节部分])")
    title = ""
    extracted_cover = None
    inline_images = []
    blocks = []

    for p in body.findall("w:p", ns):
        blips = [b.attrib.get(f"{{{ns['r']}}}embed", "") for b in p.findall(".//a:blip", ns)]
        imgs = [rels.get(rid, rid) for rid in blips if rid]
        raw_txt = "".join(t.text for t in p.findall(".//w:t", ns) if t.text).strip()
        pStyle_el = p.find("w:pPr/w:pStyle", ns)
        pStyle = pStyle_el.attrib.get(f"{{{ns['w']}}}val", "") if pStyle_el is not None else ""
        szs = sorted(set(el.attrib.get(f"{{{ns['w']}}}val", "") for el in p.findall(".//w:sz", ns)))
        has_true_bold = any(
            el.attrib.get(f"{{{ns['w']}}}val", "true") not in ("0", "false")
            for el in p.findall(".//w:r/w:rPr/w:b", ns)
        )

        if not imgs and not raw_txt:
            continue

        # Leading image before or immediately after the title in .docx is often the cover banner
        if imgs and len(blocks) == 0 and first_image_is_cover and extracted_cover is None:
            extracted_cover = os.path.normpath(os.path.join(ext_dir, "word", imgs[0]))
            imgs = imgs[1:]
            if not imgs and not raw_txt:
                continue

        if not title and not imgs and not blocks:
            title = raw_txt
            continue

        if imgs:
            for im_rel in imgs:
                full_im = os.path.normpath(os.path.join(ext_dir, "word", im_rel))
                inline_images.append(full_im)
                blocks.append(["p", f"[[X_IMG_{len(inline_images)}]]"])
            if raw_txt:
                blocks.append(["p", render_runs(p)])
            continue

        is_h2 = (
            pStyle.lower().startswith("heading")
            or ("32" in szs)
            or ("36" in szs)
            or raw_txt in ("摘要", "导语", "结语", "总结")
            or (sec_re.match(raw_txt) is not None and len(raw_txt) <= 36 and has_true_bold)
        )
        tag = "h2" if is_h2 else "p"
        rendered = render_runs(p, is_heading=is_h2)
        if "22" in szs and not is_h2:
            rendered = linkify_escaped(html.escape(raw_txt))
        blocks.append([tag, rendered])

    return {
        "title": title,
        "extracted_cover": extracted_cover,
        "inline_images": inline_images,
        "blocks": blocks,
    }


MD_IMG_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$")
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")
MD_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")


def format_md_inline(line: str) -> str:
    # Protect markdown links first
    placeholders = {}

    def sub_link(m):
        key = f"__MDLINK_{len(placeholders)}__"
        label = html.escape(m.group(1))
        url = html.escape(m.group(2))
        placeholders[key] = f'<a href="{url}">{label}</a>'
        return key

    tmp = MD_LINK_RE.sub(sub_link, line)
    esc = html.escape(tmp)
    esc = MD_BOLD_RE.sub(r"<strong>\1</strong>", esc)
    esc = linkify_escaped(esc)
    for k, v in placeholders.items():
        esc = esc.replace(k, v)
    return esc


def parse_markdown(md_path: str) -> dict:
    base_dir = os.path.dirname(os.path.abspath(md_path))
    lines = Path(md_path).read_text(encoding="utf-8").splitlines()

    title = ""
    inline_images = []
    blocks = []

    for raw_line in lines:
        s = raw_line.strip()
        if not s:
            continue

        img_m = MD_IMG_RE.match(s)
        if img_m:
            alt_txt, raw_p = img_m.group(1).strip(), img_m.group(2).strip()
            resolved = raw_p if os.path.isabs(raw_p) else os.path.normpath(os.path.join(base_dir, raw_p))
            inline_images.append(resolved)
            blocks.append(["p", f"[[X_IMG_{len(inline_images)}]]"])
            if alt_txt and alt_txt.startswith("▲"):
                blocks.append(["p", format_md_inline(alt_txt)])
            continue

        if s.startswith("# ") and not title and not blocks:
            title = s[2:].strip()
            continue

        if not title and not blocks and not s.startswith("#"):
            title = s
            continue

        if s.startswith("## ") or s.startswith("### "):
            h_txt = re.sub(r"^#{2,3}\s+", "", s).strip()
            blocks.append(["h2", html.escape(h_txt)])
        else:
            blocks.append(["p", format_md_inline(s)])

    return {
        "title": title,
        "extracted_cover": None,
        "inline_images": inline_images,
        "blocks": blocks,
    }


def main():
    ap = argparse.ArgumentParser(description="Prepare X Article cover + structured HTML blocks.")
    ap.add_argument("--input", required=True, help="Path to .docx, .md, or .txt article file")
    ap.add_argument("--cover", default="", help="Optional path to cover image")
    ap.add_argument(
        "--first-docx-image-is-cover",
        action="store_true",
        help="Treat a leading image before the title in .docx as the cover image (used when --cover is omitted)",
    )
    ap.add_argument(
        "--cover-mode",
        choices=["auto", "extend", "crop"],
        default="auto",
        help="How to adapt non-5:2 covers: auto (extend graphic/UI covers, crop full-bleed photos), extend, or crop",
    )
    ap.add_argument("--out-dir", required=True, help="Output scratch directory for prepared assets & JSON")
    ap.add_argument("--save-cover-to", default="", help="Optional path in workspace to archive the 5:2 cover PNG")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    ext = os.path.splitext(args.input)[1].lower()

    use_first_as_cover = args.first_docx_image_is_cover or (not args.cover)
    if ext == ".docx":
        parsed = parse_docx(args.input, args.out_dir, first_image_is_cover=use_first_as_cover)
    else:
        parsed = parse_markdown(args.input)

    cover_src = args.cover or parsed["extracted_cover"]
    cover_5x2_path = ""
    cover_info = None
    if cover_src and os.path.exists(cover_src):
        cover_5x2_path = os.path.join(args.out_dir, "cover_5x2.png")
        cover_info = fit_cover_5x2(cover_src, cover_5x2_path, mode=args.cover_mode)
        if args.save_cover_to:
            os.makedirs(os.path.dirname(os.path.abspath(args.save_cover_to)), exist_ok=True)
            shutil.copy2(cover_5x2_path, args.save_cover_to)

    blocks_path = os.path.join(args.out_dir, "blocks.json")
    with open(blocks_path, "w", encoding="utf-8") as f:
        json.dump(parsed["blocks"], f, ensure_ascii=False, indent=2)

    manifest = {
        "title": parsed["title"],
        "cover_src": cover_src,
        "cover_5x2": cover_5x2_path,
        "cover_info": cover_info,
        "inline_images": parsed["inline_images"],
        "inline_image_count": len(parsed["inline_images"]),
        "total_blocks": len(parsed["blocks"]),
        "h2_count": sum(1 for tag, _ in parsed["blocks"] if tag == "h2"),
        "blocks_json": blocks_path,
    }
    manifest_path = os.path.join(args.out_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
