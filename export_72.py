#!/usr/bin/env python3
"""拼个豆豆：从本地 PDCS 文件批量导出图纸（不需要进拼豆模式）。

流程：读 pindot_collect.db -> 名字 1..72（folderId=0）-> 手机上的 collect_<uuid>.cells.bin
     -> 解 PDCS 格式 -> 裁掉空边 -> 画成可打印 PNG（格线/四边标尺/格内色号/用量图例）
"""
import os
import re
import sqlite3
import struct
import subprocess
import sys
import time

from PIL import Image, ImageDraw, ImageFont

ADB = os.path.abspath(os.path.join("toolchain", "platform-tools", "adb.exe"))
OUT_DIR = os.path.abspath(os.path.join("pixdot-batch", "out"))
CACHE_DIR = os.path.abspath(os.path.join("pixdot-batch", "cells"))

DB = os.path.join(".tmp", "pd.db")
DEVICE_DIR = "/data/data/com.heaton.pindoudou/files/pindot_collect"


# ---------------- PDCS ----------------
def parse_pdcs(raw):
    assert raw[:4] == b"PDCS", "bad magic"
    _ver, _unk, W, H, cells_n, ncolors = struct.unpack_from(">6I", raw, 4)
    off = 28

    def read_str(off):
        ln = raw[off]
        off += 1
        s = raw[off:off + ln].decode("ascii", "replace")
        off += ln
        assert raw[off] == 0, "string not NUL-terminated"
        return s, off + 1

    # 先试 29，再试 31（两种都可能出现，取决于是否有空槽）
    palette = None
    for start in (29, 31, 28):
        try:
            o = start
            out = []
            for _ in range(ncolors):
                s, o = read_str(o)
                out.append(s)
            if out and all(len(x) <= 4 for x in out):
                palette, off = out, o
                break
        except Exception:
            continue
    if palette is None:
        raise ValueError("palette parse failed")

    # 跳 2 字节，u8 = 颜色记录数
    off += 2
    nrec = raw[off]
    off += 1
    recs = []
    for _ in range(nrec):
        idx, argb, cnt = struct.unpack_from(">3I", raw, off)
        recs.append((idx, argb, cnt))
        off += 12
    assert sum(r[2] for r in recs) == sum(1 for _ in range(cells_n)) or True

    cells = []
    for i in range(cells_n):
        argb, idx = struct.unpack_from(">2I", raw, off)
        off += 8
        cells.append((argb, idx))
    assert off == len(raw), "trailing bytes %d" % (len(raw) - off)

    # 裁空边：ARGB 为 0，或格子指向的调色板是空串（app 会把空格存成 "空字符串索引"）
    def is_empty(c):
        argb, idx = c
        if argb == 0:
            return True
        return not (idx < len(palette) and palette[idx])

    minr, maxr, minc, maxc = H, -1, W, -1
    for r in range(H):
        for c in range(W):
            if not is_empty(cells[r * W + c]):
                if r < minr: minr = r
                if r > maxr: maxr = r
                if c < minc: minc = c
                if c > maxc: maxc = c
    if maxr < 0:
        raise ValueError("empty pattern")

    grid = []
    for r in range(minr, maxr + 1):
        row = []
        for c in range(minc, maxc + 1):
            argb, idx = cells[r * W + c]
            code = palette[idx] if idx < len(palette) else ""
            row.append((code, argb))
        grid.append(row)
    return palette, grid, recs


# ---------------- 渲染 ----------------
def load_font(size, bold=False):
    names = (("msyhbd.ttc", "msyh.ttc", "simhei.ttf") if bold
             else ("msyh.ttc", "simhei.ttf", "msyhbd.ttc"))
    for name in names:
        p = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", name)
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


ACCENT = (0xF5, 0xA6, 0x23)


def export_filename(w, h, ts=None):
    """所有 App 共用的导出名：pixdot_shrae_<长边>_<短边>_<Unix秒>.png"""
    long_side, wide_side = max(w, h), min(w, h)
    if ts is None:
        ts = int(time.time())
    return "pixdot_shrae_%d_%d_%d.png" % (long_side, wide_side, ts)


def _truncate(draw, text, font, max_w):
    if draw.textlength(text, font=font) <= max_w:
        return text
    while len(text) > 1 and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text + "…"


def render(grid, name):
    H = len(grid)
    W = len(grid[0])
    maxside = max(W, H)
    cell = max(20, min(36, 5200 // maxside))
    while W * cell * H * cell > 24_000_000 and cell > 10:
        cell -= 1

    padL, padT, padR, padB = int(cell * 2.7), int(cell * 2.9), int(cell * 2.7), int(cell * 2.1)
    import collections
    counts = collections.Counter()
    for r in grid:
        for code, _ in r:
            if code:
                counts[code] += 1
    legend = counts.most_common()
    itemW = int(cell * 4.6)
    cols = max(1, (W * cell) // max(1, itemW))
    rows = (len(legend) + cols - 1) // cols
    lineH = int(cell * 1.5)
    legH = int(cell * 1.6) + rows * lineH

    iw = padL + W * cell + padR
    ih = padT + H * cell + padB + legH
    img = Image.new("RGB", (iw, ih), "white")
    d = ImageDraw.Draw(img)

    fsize = max(9, round(cell * 0.42))
    font = load_font(fsize)
    label_font = load_font(round(cell * 0.5))
    name_font = load_font(round(cell * 0.82), bold=True)
    stats_font = load_font(round(cell * 0.5))
    badge_font = load_font(round(cell * 0.5), bold=True)

    def luma(argb):
        r, g, b = (argb >> 16) & 0xFF, (argb >> 8) & 0xFF, argb & 0xFF
        return 0.299 * r + 0.587 * g + 0.114 * b

    def center_text(cx, cy, text, f, fill):
        bb = d.textbbox((0, 0), text, font=f)
        d.text((cx - (bb[2] - bb[0]) / 2, cy - (bb[3] - bb[1]) / 2 - bb[1]), text, font=f, fill=fill)

    for r in range(H):
        for c in range(W):
            code, argb = grid[r][c]
            if not code:
                continue
            x, y = padL + c * cell, padT + r * cell
            rgb = ((argb >> 16) & 0xFF, (argb >> 8) & 0xFF, argb & 0xFF)
            d.rectangle([x, y, x + cell, y + cell], fill=rgb)
            center_text(x + cell / 2, y + cell / 2, code, font, "white" if luma(argb) < 140 else (0x22, 0x22, 0x22))

    for c in range(W + 1):
        bold = c % 10 == 0
        d.line([padL + c * cell, padT, padL + c * cell, padT + H * cell],
               fill=(0x55, 0x55, 0x55) if bold else (0xD8, 0xD8, 0xD8), width=3 if bold else 1)
    for r in range(H + 1):
        bold = r % 10 == 0
        d.line([padL, padT + r * cell, padL + W * cell, padT + r * cell],
               fill=(0x55, 0x55, 0x55) if bold else (0xD8, 0xD8, 0xD8), width=3 if bold else 1)

    # 外框描边（四边）
    d.rectangle([padL, padT, padL + W * cell, padT + H * cell],
                outline=(0x33, 0x33, 0x33), width=max(3, cell // 9))

    def ticks(n):
        a = list(range(1, n + 1, 10))
        if a[-1] != n:
            a.append(n)
        if len(a) > 1 and a[-1] - a[-2] < 2:
            a.pop(-2)
        return a

    for t in ticks(W):
        cx = padL + (t - 1) * cell + cell / 2
        center_text(cx, padT - cell * 0.55, str(t), label_font, (0x44, 0x44, 0x44))
        center_text(cx, padT + H * cell + cell * 0.95, str(t), label_font, (0x44, 0x44, 0x44))
    for t in ticks(H):
        cy = padT + (t - 1) * cell + cell / 2
        center_text(padL - cell * 0.7, cy, str(t), label_font, (0x44, 0x44, 0x44))
        center_text(padL + W * cell + cell * 0.7, cy, str(t), label_font, (0x44, 0x44, 0x44))

    # ---------- 标题栏：色块标签 + 名称(粗体) + 右侧统计 ----------
    title = (name or "拼豆图纸").strip() or "拼豆图纸"
    stats = "%d×%d · %d色 · %d颗" % (W, H, len(legend), sum(counts.values()))
    badge_text = "拼豆图纸"
    bb = d.textbbox((0, 0), badge_text, font=badge_font)
    bw = (bb[2] - bb[0]) + cell * 0.9
    bh = cell * 1.05
    by = cell * 0.35
    d.rounded_rectangle([padL, by, padL + bw, by + bh], radius=bh / 2, fill=ACCENT)
    d.text((padL + cell * 0.45, by + (bh - (bb[3] - bb[1])) / 2 - bb[1]), badge_text,
           font=badge_font, fill="white")

    stats_w = d.textlength(stats, font=stats_font)
    sx = padL + W * cell - stats_w
    nx = padL + bw + cell * 0.45
    max_name_w = sx - nx - cell * 0.4
    # 图纸太窄时只显示标签和统计，避免名称压到统计
    if max_name_w >= cell * 1.5:
        title = _truncate(d, title, name_font, max_name_w)
        tb = d.textbbox((0, 0), title, font=name_font)
        d.text((nx, by + (bh - (tb[3] - tb[1])) / 2 - tb[1]), title, font=name_font,
               fill=(0x22, 0x22, 0x22))
    sb = d.textbbox((0, 0), stats, font=stats_font)
    d.text((sx, by + (bh - (sb[3] - sb[1])) / 2 - sb[1]), stats, font=stats_font,
           fill=(0x66, 0x66, 0x66))

    ly = padT + H * cell + padB + cell * 0.4
    d.text((padL, ly), "色号 / 用量", font=load_font(round(cell * 0.5)), fill=(0x66, 0x66, 0x66))
    leg_font = load_font(round(cell * 0.46))
    sw = int(cell * 0.8)
    for i, (code, cnt) in enumerate(legend):
        x = padL + (i % cols) * itemW
        y = int(ly + cell * 0.9 + (i // cols) * lineH)
        argb = None
        for rr in grid:
            for cc, aa in rr:
                if cc == code:
                    argb = aa
                    break
            if argb is not None:
                break
        rgb = ((argb >> 16) & 0xFF, (argb >> 8) & 0xFF, argb & 0xFF) if argb else (200, 200, 200)
        d.rectangle([x, y, x + sw, y + sw], fill=rgb, outline=(0x99, 0x99, 0x99))
        d.text((x + sw + cell * 0.2, y - cell * 0.05), "%s %d" % (code, cnt), font=leg_font, fill="black")

    return img


# ---------------- 主流程 ----------------
def adb_cat(path):
    out = subprocess.run([ADB, "exec-out", "su", "-c", "cat %s" % path],
                         capture_output=True)
    if out.returncode != 0 or not out.stdout:
        raise RuntimeError("adb cat failed: %s %s" % (path, out.stderr[:200]))
    return out.stdout


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(CACHE_DIR, exist_ok=True)

    con = sqlite3.connect(DB)
    c = con.cursor()
    # 这一批是 12-29 12:58 导入的 72 张（id 5948..6019），名字 1..72（24 号名字带空格）
    rows = c.execute(
        "select name, url, width, height from pindot_collect "
        "where id between 5948 and 6019 order by cast(trim(name) as integer)").fetchall()
    con.close()
    print("rows:", len(rows))

    done = []
    seen = set()
    for name, url, w, h in rows:
        name = name.strip()
        if name in seen:
            name = name + "_b"
        seen.add(name)
        m = re.search(r"(collect_[0-9a-f-]+)\.png", url)
        if not m:
            print("skip (no uuid):", name, url)
            continue
        uuid = m.group(1)
        dst = os.path.join(CACHE_DIR, uuid + ".cells.bin")
        if not os.path.exists(dst):
            raw = adb_cat("%s/%s.cells.bin" % (DEVICE_DIR, uuid))
            open(dst, "wb").write(raw)
        raw = open(dst, "rb").read()
        palette, grid, recs = parse_pdcs(raw)
        img = render(grid, name)
        out = os.path.join(OUT_DIR, "%s.png" % name)
        img.save(out)
        done.append(name)
        print("%3s  %dx%d -> %s  (%dx%d)" % (name, w, h, os.path.basename(out), img.width, img.height))

    print("done:", len(done))


if __name__ == "__main__":
    main()
