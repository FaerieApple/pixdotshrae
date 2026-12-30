#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拼个豆豆 图纸导出 · 粉色少女风图形界面。

把分享口令（整段分享文案也行）粘贴进来 → 生成带格线/色号/图例的可打印蓝图。
每个口令输出到 "<导出时间>_<张数>张" 文件夹。
"""
import json
import math
import os
import sys
import threading
import traceback
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from tkinter import ttk, filedialog, messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import share_to_blueprint as core

# ---------- 粉色少女风配色 ----------
BG = "#FBF5F8"        # 窗口底色（浅粉）
CARD = "#FFFFFF"
DEEP = "#D6457C"      # 深玫红（标题/重点字）
ACCENT = "#FF7FAD"    # 主按钮粉
ACCENT_DARK = "#F25F95"
SOFT = "#F5CDDC"      # 浅粉按钮
SOFT2 = "#F8E8EF"     # 更浅的粉
TEXT = "#6B4553"      # 正文（玫瑰棕）
MUTED = "#B58A9C"
FONT = "Microsoft YaHei UI"


# ---------- 记住上次保存位置 ----------
def _config_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PindouExport", "config.json")


def load_config():
    try:
        with open(_config_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(cfg):
    try:
        p = _config_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass


# ---------- 小图案（矢量绘制，不依赖图片） ----------
def _rrect(cv, x1, y1, x2, y2, r, **kw):
    r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1, x1 + r, y1]
    return cv.create_polygon(pts, smooth=True, splinesteps=24, **kw)


def draw_heart(cv, x, y, s, fill):
    cv.create_oval(x - s, y - s * 0.9, x + s * 0.1, y + s * 0.2, fill=fill, outline=fill)
    cv.create_oval(x - s * 0.1, y - s * 0.9, x + s, y + s * 0.2, fill=fill, outline=fill)
    cv.create_polygon(x - s * 0.95, y - s * 0.05, x + s * 0.95, y - s * 0.05, x, y + s * 1.05,
                      fill=fill, outline=fill, smooth=False)


def draw_star(cv, x, y, r, fill):
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pts += [x + rr * math.cos(ang), y + rr * math.sin(ang)]
    cv.create_polygon(pts, fill=fill, outline=fill)


def draw_sparkle(cv, x, y, s, fill):
    pts = [x, y - s, x + s * 0.25, y - s * 0.25, x + s, y, x + s * 0.25, y + s * 0.25,
           x, y + s, x - s * 0.25, y + s * 0.25, x - s, y, x - s * 0.25, y - s * 0.25]
    cv.create_polygon(pts, fill=fill, outline=fill)


def draw_bow(cv, x, y, s, fill, knot="#FFF4F8"):
    """蝴蝶结：左右两个环 + 两条飘带 + 中心结。"""
    cv.create_polygon(x, y, x - s * 1.05, y - s * 0.62, x - s * 1.1, y + s * 0.42, x - s * 0.05, y + s * 0.2,
                      smooth=True, fill=fill, outline=fill)
    cv.create_polygon(x, y, x + s * 1.05, y - s * 0.62, x + s * 1.1, y + s * 0.42, x + s * 0.05, y + s * 0.2,
                      smooth=True, fill=fill, outline=fill)
    cv.create_polygon(x - s * 0.18, y + s * 0.22, x - s * 0.72, y + s * 1.0, x - s * 0.22, y + s * 0.86,
                      smooth=True, fill=fill, outline=fill)
    cv.create_polygon(x + s * 0.18, y + s * 0.22, x + s * 0.72, y + s * 1.0, x + s * 0.22, y + s * 0.86,
                      smooth=True, fill=fill, outline=fill)
    cv.create_oval(x - s * 0.26, y - s * 0.26, x + s * 0.26, y + s * 0.26, fill=knot, outline=fill)


def draw_flower(cv, x, y, s, petal="#FFE1EC", center="#FFB0CC"):
    for i in range(5):
        ang = -math.pi / 2 + i * 2 * math.pi / 5
        px = x + s * 0.62 * math.cos(ang)
        py = y + s * 0.62 * math.sin(ang)
        cv.create_oval(px - s * 0.42, py - s * 0.42, px + s * 0.42, py + s * 0.42, fill=petal, outline=petal)
    cv.create_oval(x - s * 0.32, y - s * 0.32, x + s * 0.32, y + s * 0.32, fill=center, outline=center)


# ---------- 圆角粉色按钮 ----------
class RoundButton(tk.Canvas):
    def __init__(self, master, text, command=None, fill=ACCENT, hover=ACCENT_DARK, fg="#ffffff",
                 bg=BG, font=(FONT, 10, "bold"), padx=20, pady=9, radius=None):
        self._font = tkfont.Font(font=font)
        self._bw = int(self._font.measure(text)) + padx * 2
        self._bh = int(self._font.metrics("linespace")) + pady * 2
        super().__init__(master, width=self._bw, height=self._bh, bg=bg,
                         highlightthickness=0, cursor="hand2")
        self._cmd = command
        self._fill, self._hover, self._fg = fill, hover, fg
        self._enabled = True
        r = radius if radius is not None else self._bh / 2
        self._shape = _rrect(self, 1, 1, self._bw - 1, self._bh - 1, r, fill=fill)
        self._text = self.create_text(self._bw / 2, self._bh / 2, text=text, fill=fg, font=font)
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)

    def _click(self, _e):
        if self._enabled and self._cmd:
            self._cmd()

    def _enter(self, _e):
        if self._enabled:
            self.itemconfig(self._shape, fill=self._hover)

    def _leave(self, _e):
        if self._enabled:
            self.itemconfig(self._shape, fill=self._fill)

    def set_state(self, state):
        self._enabled = (state == "normal")
        self.configure(cursor="hand2" if self._enabled else "arrow")
        if self._enabled:
            self.itemconfig(self._shape, fill=self._fill)
            self.itemconfig(self._text, fill=self._fg)
        else:
            self.itemconfig(self._shape, fill=SOFT2)
            self.itemconfig(self._text, fill="#FFFFFF")


class App:
    def __init__(self, root):
        self.root = root
        self.last_dir = None
        root.title("拼个豆豆 · 分享口令转图纸")
        root.geometry("800x700")
        root.minsize(680, 600)
        root.configure(bg=BG)

        ico = os.path.join(core._resource_dir(), "icon.ico")
        try:
            if os.path.exists(ico):
                root.iconbitmap(ico)
        except Exception:
            pass

        # ---------- 顶部：渐变粉色横幅 + 蝴蝶结 + 标题 + 小装饰 ----------
        self.header = tk.Canvas(root, height=108, bg=BG, highlightthickness=0)
        self.header.pack(fill="x")
        self.header.bind("<Configure>", self._draw_header)

        body = tk.Frame(root, bg=BG, padx=18)
        body.pack(fill="both", expand=True)

        # ---------- 口令输入 ----------
        tk.Label(body, text="♡ 分享口令", bg=BG, fg=DEEP,
                 font=(FONT, 10, "bold")).pack(anchor="w", pady=(0, 3))
        self.txt = tk.Text(body, height=3, wrap="word", font=(FONT, 11), bg=CARD, fg=TEXT,
                           relief="flat", highlightthickness=2, highlightbackground=SOFT,
                           highlightcolor=ACCENT, insertbackground=ACCENT, padx=10, pady=8)
        self.txt.pack(fill="x")

        # ---------- 按钮行 ----------
        btn_row = tk.Frame(body, bg=BG, pady=10)
        btn_row.pack(fill="x")
        RoundButton(btn_row, "♡ 粘贴", command=self.paste, fill=SOFT, hover=ACCENT,
                    fg=DEEP, bg=BG, font=(FONT, 10, "bold"), padx=16).pack(side="left")
        RoundButton(btn_row, "清空", command=self.clear, fill=SOFT2, hover=SOFT,
                    fg=DEEP, bg=BG, font=(FONT, 10, "bold"), padx=16).pack(side="left", padx=(8, 0))
        self.btn_go = RoundButton(btn_row, "✿ 生成图纸", command=self.start, fill=ACCENT,
                                  hover=ACCENT_DARK, fg="#FFFFFF", bg=BG,
                                  font=(FONT, 11, "bold"), padx=26)
        self.btn_go.pack(side="right")

        # ---------- 输出目录 ----------
        out_row = tk.Frame(body, bg=BG)
        out_row.pack(fill="x")
        tk.Label(out_row, text="保存到", bg=BG, fg=DEEP,
                 font=(FONT, 10, "bold")).pack(side="left")
        saved = load_config().get("last_dir")
        initial = saved if (saved and os.path.isdir(saved)) else core._default_base()
        self.var_out = tk.StringVar(value=initial)
        self.ent_out = tk.Entry(out_row, textvariable=self.var_out, bg=CARD, fg=TEXT, relief="flat",
                                highlightthickness=2, highlightbackground=SOFT, highlightcolor=ACCENT,
                                insertbackground=ACCENT, font=(FONT, 10))
        self.ent_out.pack(side="left", fill="x", expand=True, padx=8, ipady=4)
        RoundButton(out_row, "更改…", command=self.choose_dir, fill=SOFT, hover=ACCENT, fg=DEEP,
                    bg=BG, font=(FONT, 9, "bold"), padx=12, pady=6).pack(side="left")
        RoundButton(out_row, "打开", command=self.open_dir, fill=SOFT2, hover=SOFT, fg=DEEP,
                    bg=BG, font=(FONT, 9, "bold"), padx=12, pady=6).pack(side="left", padx=(6, 0))

        # ---------- 进度 ----------
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Pink.Horizontal.TProgressbar", troughcolor=SOFT2, background=ACCENT,
                        bordercolor=SOFT, lightcolor=ACCENT, darkcolor=ACCENT)
        prog = tk.Frame(body, bg=BG, pady=8)
        prog.pack(fill="x")
        self.bar = ttk.Progressbar(prog, style="Pink.Horizontal.TProgressbar",
                                   mode="determinate", maximum=100)
        self.bar.pack(fill="x")
        self.status = tk.Label(prog, text="✿ 等待口令…", anchor="w", bg=BG, fg=TEXT,
                               font=(FONT, 9))
        self.status.pack(fill="x", pady=(4, 0))

        # ---------- 日志 ----------
        logf = tk.Frame(body, bg=BG)
        logf.pack(fill="both", expand=True)
        tk.Label(logf, text="✿ 日志", bg=BG, fg=DEEP,
                 font=(FONT, 10, "bold")).pack(anchor="w")
        wrap = tk.Frame(logf, bg=SOFT, padx=2, pady=2)
        wrap.pack(fill="both", expand=True, pady=(4, 0))
        self.log = tk.Text(wrap, height=9, state="disabled", wrap="word", font=("Consolas", 9),
                           bg="#FFFBFE", fg=TEXT, relief="flat", padx=8, pady=6,
                           insertbackground=ACCENT)
        self.log.pack(side="left", fill="both", expand=True)
        sb = tk.Scrollbar(wrap, command=self.log.yview, bg=SOFT2, troughcolor=SOFT2,
                          relief="flat", width=10)
        sb.pack(side="right", fill="y")
        self.log.config(yscrollcommand=sb.set)

        # ---------- 开源声明 ----------
        notice = tk.Frame(body, bg=BG)
        notice.pack(fill="x", pady=(8, 2))
        l1 = tk.Frame(notice, bg=BG)
        l1.pack()
        tk.Label(l1, text="本软件免费开源，仓库地址：", bg=BG, fg=MUTED,
                 font=(FONT, 8)).pack(side="left")
        self.link = tk.Label(l1, text="https://github.com/FaerieApple/pixdotshrae", bg=BG,
                             fg="#E0568C", font=(FONT, 8, "underline"), cursor="hand2")
        self.link.pack(side="left")
        self.link.bind("<Button-1>",
                       lambda _e: webbrowser.open("https://github.com/FaerieApple/pixdotshrae"))
        tk.Label(notice, text="若你通过付费渠道获得了本软件，请立即向平台举报并申请退款。",
                 bg=BG, fg=MUTED, font=(FONT, 8)).pack()
        tk.Label(notice, text="图纸版权归原作者所有，请勿传播未经授权的图片资源。",
                 bg=BG, fg=MUTED, font=(FONT, 8)).pack()

        # ---------- 底部装饰 ----------
        self.foot = tk.Canvas(root, height=44, bg=BG, highlightthickness=0)
        self.foot.pack(fill="x")
        self.foot.bind("<Configure>", self._draw_footer)

    # ---------- 绘制装饰 ----------
    def _draw_header(self, _e=None):
        cv = self.header
        cv.delete("all")
        w = max(cv.winfo_width(), 10)
        h = 108
        c1 = (0xFA, 0xE8, 0xF0)
        c2 = (0xFB, 0xF7, 0xFA)
        for y in range(h):
            t = y / max(1, h - 1)
            col = "#%02X%02X%02X" % tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3))
            cv.create_line(0, y, w, y, fill=col)

        draw_bow(cv, 46, 44, 22, "#FF9EBF", "#FFF4F8")
        cv.create_text(82, 34, text="拼个豆豆 · 分享口令转图纸", anchor="w",
                       fill=DEEP, font=(FONT, 17, "bold"))
        cv.create_text(84, 64, text="♡ 粘贴口令，一键生成可爱的拼豆图纸 ♡", anchor="w",
                       fill="#A76F84", font=(FONT, 10))

        draw_heart(cv, w - 56, 30, 10, "#FFB6D2")
        draw_heart(cv, w - 86, 52, 6, "#FFC9DD")
        draw_sparkle(cv, w - 112, 30, 7, "#FF8FB6")
        draw_star(cv, w - 140, 50, 8, "#FFD98A")
        draw_flower(cv, w - 168, 28, 6, "#FFF0B3", "#FFD36E")
        draw_heart(cv, w - 200, 46, 5, "#FFCFE2")

    def _draw_footer(self, _e=None):
        cv = self.foot
        cv.delete("all")
        w = max(cv.winfo_width(), 10)
        cx, cy = w / 2, 22
        draw_heart(cv, cx - 175, cy, 6, "#FFB0CC")
        draw_star(cv, cx - 145, cy, 7, "#FFD98A")
        draw_sparkle(cv, cx - 118, cy, 6, "#FFC3D9")
        draw_bow(cv, cx - 82, cy, 9, "#FF9EBF", "#FFF4F8")
        draw_flower(cv, cx - 44, cy, 6, "#FFE1EC", "#FFB0CC")
        draw_sparkle(cv, cx, cy, 7, "#FF8FB6")
        draw_flower(cv, cx + 44, cy, 6, "#FFE1EC", "#FFB0CC")
        draw_bow(cv, cx + 82, cy, 9, "#FF9EBF", "#FFF4F8")
        draw_sparkle(cv, cx + 118, cy, 6, "#FFC3D9")
        draw_star(cv, cx + 145, cy, 7, "#FFD98A")
        draw_heart(cv, cx + 175, cy, 6, "#FFB0CC")

    # ---------- 基础操作 ----------
    def append_log(self, msg):
        self.log.config(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def paste(self):
        try:
            self.txt.delete("1.0", "end")
            self.txt.insert("1.0", self.root.clipboard_get())
        except Exception as e:
            messagebox.showwarning("粘贴失败", str(e))

    def clear(self):
        self.txt.delete("1.0", "end")

    def choose_dir(self):
        d = filedialog.askdirectory(initialdir=self.var_out.get() or core._default_base())
        if d:
            self.var_out.set(d)
            save_config({"last_dir": d})

    def open_dir(self):
        d = self.last_dir or self.var_out.get()
        if d and os.path.isdir(d):
            os.startfile(d)
        else:
            messagebox.showinfo("提示", "还没有生成图纸")

    # ---------- 生成 ----------
    def start(self):
        token = self.txt.get("1.0", "end").strip()
        if not token:
            messagebox.showwarning("提示", "请先粘贴分享口令")
            return
        if "HTAPP#" not in token:
            messagebox.showwarning("提示", "口令格式不对（需要包含 HTAPP#...）")
            return
        base = self.var_out.get().strip() or core._default_base()
        if not _writable(base):
            alt = core._default_base()
            if alt != base and messagebox.askyesno(
                    "输出目录不可写",
                    "这个目录当前权限写不进去：\n%s\n\n要改用默认目录吗？\n%s" % (base, alt)):
                base = alt
                self.var_out.set(base)
            else:
                messagebox.showerror(
                    "输出目录不可写",
                    "无法写入：\n%s\n\n请点「更改…」换一个目录（比如 桌面 或 文档\\拼豆图纸），"
                    "或者给这个文件夹授予当前用户的写权限。" % base)
                return

        self.btn_go.set_state("disabled")
        self.bar["value"] = 0
        self.status.config(text="♡ 正在解析口令…")
        self.last_dir = None
        save_config({"last_dir": base})
        self.append_log("♡ " + "=" * 50)

        threading.Thread(target=self.work, args=(token, base), daemon=True).start()

    def work(self, token, base):
        def log(msg):
            self.root.after(0, lambda m=msg: self.append_log(m))

        def progress(i, total):
            def upd():
                self.bar["value"] = 100 * i / max(1, total)
                self.status.config(text="✿ 正在生成 %d/%d …" % (i, total))
            self.root.after(0, upd)

        try:
            res = core.generate(token, base_dir=base, log=log, progress=progress)
            self.root.after(0, lambda: self.done(res))
        except Exception as e:
            err = str(e)
            tb = traceback.format_exc()
            self.root.after(0, lambda: self.failed(err, tb))

    def done(self, res):
        self.btn_go.set_state("normal")
        self.bar["value"] = 100
        self.status.config(text="✿ 完成：%d/%d 张 → %s" % (res["ok"], res["total"], res["dir"]))
        self.last_dir = res["dir"]
        self.append_log("→ " + res["dir"])
        if res["ok"] == res["total"]:
            messagebox.showinfo("完成", "已生成 %d 张图纸 ♡\n\n%s" % (res["ok"], res["dir"]))
        else:
            messagebox.showwarning("部分完成", "成功 %d / 共 %d 张\n\n%s" % (
                res["ok"], res["total"], res["dir"]))

    def failed(self, err, tb):
        self.btn_go.set_state("normal")
        self.status.config(text="失败：" + err)
        self.append_log("失败：" + err)
        self.append_log(tb)
        messagebox.showerror("失败", err)


def _writable(path):
    """目录能否真正写入（有些目录看着存在，但当前权限写不进去）。"""
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".write_test")
        with open(probe, "w") as fh:
            fh.write("1")
        os.remove(probe)
        return True
    except Exception:
        return False


def main():
    # 命令行模式（给测试/脚本用）：拼豆图纸导出.exe "HTAPP#..." [--out 父目录]
    if len(sys.argv) > 1:
        import json
        token = sys.argv[1]
        base = None
        if "--out" in sys.argv:
            base = sys.argv[sys.argv.index("--out") + 1]
        log_path = os.path.join(core._default_base(), "run_log.txt")

        def log(msg):
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(msg + "\n")

        try:
            res = core.generate(token, base_dir=base, log=log)
            log("RESULT " + json.dumps(res, ensure_ascii=False))
        except Exception as e:
            log("ERROR " + str(e))
        return

    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
