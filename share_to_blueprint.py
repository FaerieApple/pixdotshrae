#!/usr/bin/env python3
"""拼个豆豆：输入分享口令 → 自动生成图纸 PNG。

用法：
    python share_to_blueprint.py "HTAPP#3-P-xxxx-xxxx-xxxx"
    python share_to_blueprint.py "HTAPP#..." --out 输出父目录

原理：
    1. POST https://manage.heaton.com.cn/api/appssharepic/imagev3  (表单 token=口令)
       返回 images[{name, download_url}]，每张是一个 1像素=1格 的纯色 PNG
    2. 下载 PNG，按 palette.json（拼个豆豆 306 色，色号→RGB）把每个像素还原成色号
    3. 用统一的排版渲染成可打印蓝图：格线 / 四边标尺 / 格内色号 / 用量图例 / 自动裁边

输出目录：<父目录>/<导出时间>_<张数>张   （例如 20261229_191600_40张）
"""
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import export_72  # 复用排版渲染


def _resource_dir():
    """打包成 exe 后资源在临时解压目录里。"""
    return getattr(sys, "_MEIPASS", HERE)


def _default_base():
    """默认输出到用户文档目录（普通权限就能写），不依赖 exe 所在位置。

    用 exe 所在目录时，如果 exe 被放在 Program Files / 沙箱受限目录等位置，
    普通权限就写不进去，看起来像「必须要管理员权限」。
    """
    home = os.path.expanduser("~")
    docs = os.path.join(home, "Documents")
    base = os.path.join(docs if os.path.isdir(docs) else home, "拼豆图纸")
    try:
        os.makedirs(base, exist_ok=True)
        probe = os.path.join(base, ".write_test")
        with open(probe, "w") as fh:
            fh.write("1")
        os.remove(probe)
        return base
    except Exception:
        import tempfile
        fallback = os.path.join(tempfile.gettempdir(), "拼豆图纸")
        os.makedirs(fallback, exist_ok=True)
        return fallback


PALETTE = json.load(open(os.path.join(_resource_dir(), "palette.json"), encoding="utf-8"))
REV = {int(v): k for k, v in PALETTE.items()}
API_BASE = "https://manage.heaton.com.cn/api/appssharepic/"


def parse_token(token, log=print):
    """POST 口令 → 返回 (images 列表, 口令类型)。

    支持两种口令：
      HTAPP#1-...  单张图 → /api/appssharepic/image      （返回 name + download_url）
      HTAPP#3-...  批量   → /api/appssharepic/imagev3    （返回 images[]）
    也可以直接粘贴整段分享文案（会从里面提取 HTAPP#...）。
    """
    m = re.search(r"HTAPP#[A-Za-z0-9#_\-]+", token)
    if m:
        token = m.group(0)
    token = token.strip()
    if not token:
        raise RuntimeError("没有找到口令（需要 HTAPP# 开头）")
    log("口令: " + token)

    body = urllib.parse.urlencode({"token": token}).encode()
    headers = {"Content-Type": "application/x-www-form-urlencoded",
               "User-Agent": "okhttp/4.12.0"}

    def post(path):
        req = urllib.request.Request(API_BASE + path, data=body, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))

    data = post("imagev3")
    if data.get("code") == 0:
        d = data.get("data") or {}
        images = d.get("images") or []
        log("口令有效（批量）：共 %d 张" % d.get("image_count", len(images)))
        return images, "v3"

    data = post("image")
    if data.get("code") == 0:
        d = data.get("data") or {}
        img = {"name": d.get("name") or "图纸", "download_url": d.get("download_url")}
        log("口令有效（单张）：%s" % img["name"])
        return [img], "v1"

    msg = data.get("msg") or "未知错误"
    if "expired" in msg.lower():
        msg += "（口令已过期，请在拼个豆豆里重新分享一次）"
    raise RuntimeError("接口返回: %s" % msg)


def download(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def image_to_grid(data):
    """PNG 的每个像素 → 色号（data 可以是 bytes 或路径）。透明像素当空。返回 (grid, 未匹配数)。"""
    src = io.BytesIO(data) if isinstance(data, (bytes, bytearray)) else data
    im = Image.open(src).convert("RGBA")
    W, H = im.size
    px = im.load()
    unknown = 0
    grid = []
    for y in range(H):
        row = []
        for x in range(W):
            r, g, b, a = px[x, y]
            if a < 128:
                row.append(("", 0))
                continue
            rgb = (r << 16) | (g << 8) | b
            code = REV.get(rgb)
            if code is None:
                unknown += 1
                best, bd = None, 1 << 60
                for v, c in REV.items():
                    dr = r - ((v >> 16) & 255)
                    dg = g - ((v >> 8) & 255)
                    db = b - (v & 255)
                    d = dr * dr + dg * dg + db * db
                    if d < bd:
                        bd, best = d, c
                code = best or "?"
            row.append((code, rgb))
        grid.append(row)
    rows = [i for i, row in enumerate(grid) if any(c for c, _ in row)]
    cols = [x for x in range(W) if any(grid[y][x][0] for y in range(H))]
    if not rows or not cols:
        raise RuntimeError("这张图是空的")
    grid = [[grid[y][x] for x in range(min(cols), max(cols) + 1)] for y in range(min(rows), max(rows) + 1)]
    return grid, unknown


def safe_name(name):
    return re.sub(r'[\\/:*?"<>|]', "_", name).strip() or "unnamed"


def generate(token, base_dir=None, log=print, progress=None):
    """解析口令并导出图纸。返回 {'dir': 输出目录, 'ok': 成功数, 'total': 总数}。"""
    images, version = parse_token(token, log=log)
    total = len(images)
    if total == 0:
        raise RuntimeError("口令里没有图纸")

    base = base_dir or _default_base()
    try:
        os.makedirs(base, exist_ok=True)
        folder = "%s_%d张" % (time.strftime("%Y%m%d_%H%M%S"), total)
        outdir = os.path.join(base, folder)
        os.makedirs(outdir, exist_ok=True)
    except PermissionError:
        raise RuntimeError(
            "输出目录不可写：%s\n请点「更改…」换一个目录（例如 桌面 或 文档\\拼豆图纸），"
            "或给这个文件夹授予当前用户写权限。" % base)
    log("输出目录: " + outdir)

    ok = 0
    used = set()
    for i, it in enumerate(images, 1):
        name = it.get("name") or "image%d" % i
        title = safe_name(name)
        if title in used:
            k = 2
            while "%s_%d" % (title, k) in used:
                k += 1
            title = "%s_%d" % (title, k)
        used.add(title)
        try:
            data = download(it.get("download_url"))
            grid, unknown = image_to_grid(data)
            h = len(grid)
            w = len(grid[0]) if h else 0
            img = export_72.render(grid, title)
            # 电脑版文件名：用图纸名称（和之前一致；重名自动 _2、_3）
            dest = os.path.join(outdir, title + ".png")
            img.save(dest)
            ok += 1
            log("[%d/%d] %s  ->  %s (%dx%d)%s" % (
                i, total, name, title + ".png", img.width, img.height,
                "" if unknown == 0 else "  未匹配像素=%d" % unknown))
        except Exception as e:
            log("[%d/%d] %s 失败: %s" % (i, total, name, e))
        if progress:
            progress(i, total)

    log("完成：%d/%d 张" % (ok, total))
    return {"dir": outdir, "ok": ok, "total": total}


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    token = sys.argv[1]
    base = None
    if "--out" in sys.argv:
        o = sys.argv[sys.argv.index("--out") + 1]
        base = o if os.path.isabs(o) else os.path.abspath(o)
    res = generate(token, base_dir=base)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
