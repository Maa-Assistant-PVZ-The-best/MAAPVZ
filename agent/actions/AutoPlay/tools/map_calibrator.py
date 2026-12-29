# -*- coding: utf-8 -*-
"""AutoPlay 地图（棋盘）标定工具 —— 单文件 tkinter，无额外依赖（Pillow 已在 venv 里）。

用途
----
给 AutoPlay 的「棋盘文件」标格子：载入一张 1280x720 的游戏截图，在图上可视化
画出 5x9（或任意 rows x cols）格子，微调后导出成 AutoPlay 能读的 JSON：

    { "name": "default", "rows": 5, "cols": 9,
      "cells": [[x, y, w, h], ...] }          # 行优先，cell = [行, 列]，1 起

数据目录（agent/actions/AutoPlay/board/）：
  · default.json         —— 所有关卡的默认棋盘（默认 grid: w=75 h=90，x0=465 y0=150 dx=92 dy=110）
  · <世界>/<关卡>.json   —— 该关专用覆盖，如 神秘埃及/2.json
  AutoPlay 解析规则：存在 <世界>/<关卡>.json 就用它，否则回退 default.json。
  工具按钮：「保存 default」写 default.json；「保存世界/关卡」写 <世界>/<关卡>.json。

交互
----
  · 点格子 = 选中；在格内拖动 = 移动；拖选中格的边/角 = 缩放
  · 方向键 = 移动选中格 1px；Shift+方向键 = 10px
  · Ctrl+Z / Ctrl+Y = 撤销 / 重做；Ctrl+S = 存回当前文件（没有就存 default）
  · 「统一网格」：x0,y0 = 第 1 行第 1 列的中心；dx,dy = 相邻格中心的步长；
    w,h = 格子宽高。点「应用网格」一键生成全部格子，再逐格微调。
  · 「统一尺寸到全部」：把选中格的宽高套到所有格子（中心不动）

运行（用仓库的 venv 最省事）
----------------------------
    .\\.venv\\Scripts\\python.exe -X utf8 -m agent.actions.AutoPlay.tools.map_calibrator
    .\\.venv\\Scripts\\python.exe -X utf8 -m agent.actions.AutoPlay.tools.map_calibrator 截图.png [棋盘.json]

ADB 截屏：点「ADB 截屏」按钮，adb 默认预填 PATH 里找到的 adb（`shutil.which("adb")`），
也可以手改路径；设备默认取 `adb devices` 里第一个在线的设备。截到的图存到
debug/autoplay/（失败则存临时目录）。
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

# ---------------------------------------------------------------------------
# 默认值
# ---------------------------------------------------------------------------
DEFAULT_ROWS = 5
DEFAULT_COLS = 9
DEFAULT_GRID = {"x0": 465, "y0": 150, "dx": 92, "dy": 110, "w": 75, "h": 90}
DEFAULT_ADB = "adb"     # 走 PATH（需要别的位置就在界面里改）
HANDLE_NAMES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")
HANDLE_TOL = 8          # 屏幕像素：选中格手柄的命中容差
MIN_SIZE = 8            # 格子最小宽高（图像像素）

# 工具位于 agent/actions/AutoPlay/tools，棋盘目录仍相对仓库根。
ROOT = Path(__file__).resolve().parents[4]          # 仓库根
DEFAULT_BOARD_DIR = ROOT / "agent" / "actions" / "AutoPlay" / "board"


def first_adb_device(adb: str = DEFAULT_ADB) -> str:
    """取 adb devices 里第一个在线（state=device）的设备序列号；没有/失败返回 ""。"""
    try:
        p = subprocess.run([adb, "devices"], capture_output=True, text=True, timeout=10)
    except Exception:
        return ""
    for line in (p.stdout or "").splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices"):
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            return parts[0]
    return ""


def default_cells(rows: int = DEFAULT_ROWS, cols: int = DEFAULT_COLS,
                  grid: dict | None = None) -> list[list[int]]:
    """按 grid（格心网格）生成 cells。公式与 AutoPlay 的 _load_board_file /
    _default_cells 完全一致：x = x0 + dx*列 - w//2（整数除法，奇偶尺寸都不会差 1px）。"""
    g = dict(DEFAULT_GRID)
    g.update(grid or {})
    x0 = int(round(float(g["x0"])))
    y0 = int(round(float(g["y0"])))
    dx = int(round(float(g["dx"])))
    dy = int(round(float(g["dy"])))
    w = int(round(float(g["w"])))
    h = int(round(float(g["h"])))
    cells: list[list[int]] = []
    for r in range(rows):
        for c in range(cols):
            cells.append([x0 + dx * c - w // 2, y0 + dy * r - h // 2, w, h])
    return cells


def cells_to_grid(cells: list[list[int]], rows: int, cols: int) -> dict | None:
    """如果 cells 仍是统一网格，返回可还原它们的 grid 字典；否则返回 None。

    还原规则与 AutoPlay 一致（x = x0 + dx*列 - w//2），并要求**逐格完全相等**，
    避免「看起来均匀但差 1px」的 cells 被错误压成 grid。
    """
    if len(cells) != rows * cols or not cells:
        return None
    w0, h0 = int(cells[0][2]), int(cells[0][3])
    if w0 <= 0 or h0 <= 0:
        return None
    for rect in cells:
        if int(rect[2]) != w0 or int(rect[3]) != h0:
            return None
    x0 = int(cells[0][0]) + w0 // 2
    y0 = int(cells[0][1]) + h0 // 2
    dx = int(cells[1][0]) - int(cells[0][0]) if cols > 1 else 0
    dy = int(cells[cols][1]) - int(cells[0][1]) if rows > 1 else 0
    for r in range(rows):
        for c in range(cols):
            rx = x0 + dx * c - w0 // 2
            ry = y0 + dy * r - h0 // 2
            if [int(v) for v in cells[r * cols + c]] != [rx, ry, w0, h0]:
                return None
    return {"x0": x0, "y0": y0, "dx": dx, "dy": dy, "w": w0, "h": h0}


def cells_from_raw(raw: dict) -> tuple[int, int, list[list[int]]]:
    """解析棋盘 JSON（cells 列表 / cells 字典 / grid 紧凑写法）-> rows, cols, cells。"""
    if not isinstance(raw, dict):
        raise ValueError("JSON 顶层必须是对象")
    rows = int(raw.get("rows", DEFAULT_ROWS))
    cols = int(raw.get("cols", DEFAULT_COLS))
    if rows <= 0 or cols <= 0:
        raise ValueError("rows/cols 必须是正整数")

    cells_raw = raw.get("cells")
    if isinstance(cells_raw, list):
        if len(cells_raw) != rows * cols:
            raise ValueError(f"cells 数量应为 {rows * cols}，实际 {len(cells_raw)}")
        cells = [[int(v) for v in rect[:4]] for rect in cells_raw]
        for i, rect in enumerate(cells):
            if len(rect) != 4:
                raise ValueError(f"cells[{i}] 不是 [x,y,w,h]")
    elif isinstance(cells_raw, dict):
        cells = default_cells(rows, cols)
        for key, rect in cells_raw.items():
            try:
                r, c = [int(v) for v in str(key).replace("-", "_").split("_")]
            except Exception:
                raise ValueError(f"cells 的键 {key!r} 应形如 \"行_列\"")
            if not (1 <= r <= rows and 1 <= c <= cols):
                raise ValueError(f"cells 的键 {key!r} 越界")
            cells[(r - 1) * cols + (c - 1)] = [int(v) for v in rect[:4]]
    elif isinstance(raw.get("grid"), dict):
        cells = default_cells(rows, cols, raw["grid"])
    else:
        raise ValueError("缺少 cells 或 grid")
    return rows, cols, cells


class Calibrator(tk.Tk):
    def __init__(self, image_path: str | None = None, board_path: str | None = None):
        super().__init__()
        self.title("AutoPlay 地图标定工具")
        self.geometry("1320x900")
        self.minsize(960, 680)

        self.rows, self.cols = DEFAULT_ROWS, DEFAULT_COLS
        self.cells = default_cells()
        self.img: Image.Image | None = None
        self.img_path: str | None = None
        self.photo = None
        self.scale = 1.0
        self.ox = self.oy = 0.0
        self.board_path: Path | None = None

        self.sel: int | None = None
        self.mode: str | None = None            # None | "move" | "resize"
        self.drag_origin: tuple[int, int] | None = None
        self.drag_rect: list[int] | None = None
        self.drag_handle: str | None = None
        self.drag_snapshot: list[list[int]] | None = None
        self.undo_stack: list[list[list[int]]] = []
        self.redo_stack: list[list[list[int]]] = []

        self.world_var = tk.StringVar(value="神秘埃及")
        self.level_var = tk.StringVar(value="1")
        self.adb_var = tk.StringVar(value=shutil.which("adb") or "")
        self.addr_var = tk.StringVar(value=first_adb_device(DEFAULT_ADB))
        self.status_var = tk.StringVar(value="就绪：打开截图，或点「ADB 截屏」")
        self.show_labels = tk.BooleanVar(value=True)
        self.sel_info = tk.StringVar(value="（未选中）")

        self.grid_vars = {k: tk.StringVar(value=str(DEFAULT_GRID[k]))
                          for k in ("x0", "y0", "dx", "dy", "w", "h")}
        self.cell_vars = {k: tk.StringVar(value="") for k in ("x", "y", "w", "h")}

        self._build_ui()
        self._bind_keys()

        if board_path:
            self.open_board(board_path)
        if image_path:
            self.load_image(image_path)
        self.after(120, self._redraw)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=(8, 6))
        top.pack(side="top", fill="x")

        ttk.Button(top, text="打开图片", command=self.open_image).pack(side="left")
        ttk.Button(top, text="ADB 截屏", command=self.adb_capture).pack(side="left", padx=(4, 0))
        ttk.Label(top, text="adb").pack(side="left", padx=(10, 2))
        ttk.Entry(top, textvariable=self.adb_var, width=18).pack(side="left")
        ttk.Label(top, text="设备").pack(side="left", padx=(6, 2))
        ttk.Entry(top, textvariable=self.addr_var, width=14).pack(side="left")
        ttk.Separator(top, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(top, text="打开棋盘", command=self.open_board).pack(side="left")
        ttk.Button(top, text="保存 default", command=self.save_default).pack(side="left", padx=(4, 0))
        ttk.Button(top, text="保存世界/关卡", command=self.save_override).pack(side="left", padx=(4, 0))
        ttk.Button(top, text="另存为", command=self.save_as).pack(side="left", padx=(4, 0))
        ttk.Button(top, text="帮助", command=self.show_help).pack(side="right")

        bottom = ttk.Frame(self, padding=(8, 6))
        bottom.pack(side="bottom", fill="x")

        # ---- 第 1 行：世界/关卡 + 统一网格 ----
        row1 = ttk.Frame(bottom)
        row1.pack(side="top", fill="x")
        ttk.Label(row1, text="世界").pack(side="left")
        ttk.Entry(row1, textvariable=self.world_var, width=12).pack(side="left", padx=(2, 6))
        ttk.Label(row1, text="关卡").pack(side="left")
        ttk.Entry(row1, textvariable=self.level_var, width=5).pack(side="left", padx=(2, 10))
        ttk.Label(row1, text="统一网格").pack(side="left")
        for key, label in (("x0", "x0"), ("y0", "y0"), ("dx", "dx"),
                           ("dy", "dy"), ("w", "w"), ("h", "h")):
            ttk.Label(row1, text=label).pack(side="left", padx=(6, 1))
            ttk.Entry(row1, textvariable=self.grid_vars[key], width=5).pack(side="left")
        ttk.Button(row1, text="应用网格", command=self.apply_uniform_grid).pack(side="left", padx=(10, 0))
        ttk.Button(row1, text="重置默认", command=self.reset_default).pack(side="left", padx=(4, 0))

        # ---- 第 2 行：选中格 ----
        row2 = ttk.Frame(bottom)
        row2.pack(side="top", fill="x", pady=(6, 0))
        ttk.Label(row2, text="选中").pack(side="left")
        ttk.Label(row2, textvariable=self.sel_info, width=14).pack(side="left")
        for key in ("x", "y", "w", "h"):
            ttk.Label(row2, text=key).pack(side="left", padx=(6, 1))
            ttk.Entry(row2, textvariable=self.cell_vars[key], width=5).pack(side="left")
        ttk.Button(row2, text="应用", command=self.apply_selected).pack(side="left", padx=(10, 0))
        ttk.Button(row2, text="统一尺寸到全部", command=self.apply_size_to_all).pack(side="left", padx=(4, 0))
        ttk.Checkbutton(row2, text="显示行列编号", variable=self.show_labels,
                        command=self._draw_cells).pack(side="left", padx=(12, 0))
        ttk.Button(row2, text="撤销", command=self.undo).pack(side="left", padx=(12, 0))
        ttk.Button(row2, text="重做", command=self.redo).pack(side="left", padx=(4, 0))

        # ---- 第 3 行：状态 ----
        ttk.Label(bottom, textvariable=self.status_var, anchor="w").pack(side="top", fill="x", pady=(6, 0))

        canvas_frame = ttk.Frame(self)
        canvas_frame.pack(side="top", fill="both", expand=True)
        self.canvas = tk.Canvas(canvas_frame, bg="#1e1e1e", highlightthickness=0,
                                cursor="crosshair")
        self.canvas.pack(side="top", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self._redraw())
        self.canvas.bind("<Button-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Motion>", self._on_motion)

    def _bind_keys(self) -> None:
        self.bind_all("<Control-z>", lambda e: self.undo())
        self.bind_all("<Control-y>", lambda e: self.redo())
        self.bind_all("<Control-s>", lambda e: self.save_board())
        self.canvas.bind("<Left>", lambda e: self._nudge(-1, 0))
        self.canvas.bind("<Right>", lambda e: self._nudge(1, 0))
        self.canvas.bind("<Up>", lambda e: self._nudge(0, -1))
        self.canvas.bind("<Down>", lambda e: self._nudge(0, 1))
        self.canvas.bind("<Shift-Left>", lambda e: self._nudge(-1, 0, 10))
        self.canvas.bind("<Shift-Right>", lambda e: self._nudge(1, 0, 10))
        self.canvas.bind("<Shift-Up>", lambda e: self._nudge(0, -1, 10))
        self.canvas.bind("<Shift-Down>", lambda e: self._nudge(0, 1, 10))

    # ------------------------------------------------------------------
    # 状态/提示
    # ------------------------------------------------------------------
    def status(self, text: str) -> None:
        self.status_var.set(text)

    def show_help(self) -> None:
        messagebox.showinfo(
            "用法",
            "1) 打开图片 / ADB 截屏，载入 1280x720 的游戏截图。\n"
            "2) 「统一网格」：x0,y0 = 第 1 行第 1 列的中心；dx,dy = 相邻格中心的步长；\n"
            "   w,h = 格子宽高。点「应用网格」生成全部格子，再逐格微调。\n"
            "3) 点格子选中；格内拖动 = 移动；拖选中格的边或角 = 缩放。\n"
            "4) 方向键移动 1px，Shift+方向键 10px；Ctrl+Z / Ctrl+Y 撤销重做。\n"
            "5) 保存规则：\n"
            "   · 「保存 default」→ board/default.json（所有没单独覆盖的关卡共用）\n"
            "   · 「保存世界/关卡」→ board/<世界>/<关卡>.json（如 神秘埃及/2.json）\n"
            "   AutoPlay 运行时会先找 <世界>/<关卡>.json，没有就用 default.json。\n"
            "6) 选中格 + 世界/关卡 会随打开的文件自动回填。",
        )

    # ------------------------------------------------------------------
    # 图像
    # ------------------------------------------------------------------
    def open_image(self) -> None:
        path = filedialog.askopenfilename(
            title="选择游戏截图",
            filetypes=[("图片", "*.png *.jpg *.jpeg *.bmp"), ("所有文件", "*.*")])
        if path:
            self.load_image(path)

    def load_image(self, path: str) -> None:
        try:
            im = Image.open(path)
            im.load()
            self.img = im.convert("RGB")
        except Exception as e:
            messagebox.showerror("打开图片失败", f"{path}\n\n{e}")
            return
        self.img_path = str(path)
        self.status(f"图片：{path}（{self.img.width}x{self.img.height}）")
        self._redraw()

    def adb_capture(self) -> None:
        adb = self.adb_var.get().strip() or (shutil.which("adb") or "")
        if not adb:
            messagebox.showerror("没有 adb", "请填 adb.exe 路径，或把 adb 放进 PATH")
            return
        addr = self.addr_var.get().strip() or first_adb_device(adb)
        cmd = [adb] + (["-s", addr] if addr else []) + ["exec-out", "screencap", "-p"]
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=25)
        except Exception as e:
            messagebox.showerror("ADB 截屏失败", f"{' '.join(cmd)}\n\n{e}")
            return
        if p.returncode != 0 or not p.stdout:
            err = p.stderr.decode("utf-8", "replace")[-800:]
            messagebox.showerror("ADB 截屏失败", f"{' '.join(cmd)}\n\n{err}")
            return
        out_dir = ROOT / "debug" / "autoplay"
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            out_dir = Path(tempfile.gettempdir())
        out = out_dir / f"map_shot_{time.strftime('%Y%m%d_%H%M%S')}.png"
        try:
            out.write_bytes(p.stdout)
        except Exception as e:
            messagebox.showerror("保存截图失败", f"{out}\n\n{e}")
            return
        self.load_image(str(out))

    # ------------------------------------------------------------------
    # 坐标变换 / 绘制
    # ------------------------------------------------------------------
    def _fit(self) -> None:
        cw = max(1, self.canvas.winfo_width())
        ch = max(1, self.canvas.winfo_height())
        if self.img is None:
            self.scale, self.ox, self.oy = 1.0, 0.0, 0.0
            return
        s = min(cw / self.img.width, ch / self.img.height)
        self.scale = min(s if s > 0 else 1.0, 1.0)
        self.ox = (cw - self.img.width * self.scale) / 2.0
        self.oy = (ch - self.img.height * self.scale) / 2.0

    def _to_screen(self, x: float, y: float) -> tuple[float, float]:
        return self.ox + x * self.scale, self.oy + y * self.scale

    def _to_image(self, sx: float, sy: float) -> tuple[float, float]:
        return (sx - self.ox) / self.scale, (sy - self.oy) / self.scale

    def _redraw(self) -> None:
        self._fit()
        c = self.canvas
        c.delete("all")
        if self.img is not None:
            w = max(1, int(round(self.img.width * self.scale)))
            h = max(1, int(round(self.img.height * self.scale)))
            disp = self.img if (w, h) == self.img.size else self.img.resize((w, h), Image.LANCZOS)
            self.photo = ImageTk.PhotoImage(disp)
            c.create_image(self.ox, self.oy, anchor="nw", image=self.photo, tags="bg")
        self._draw_cells()

    def _draw_cells(self) -> None:
        c = self.canvas
        c.delete("cells")
        for i, (x, y, w, h) in enumerate(self.cells):
            sx, sy = self._to_screen(x, y)
            ex, ey = self._to_screen(x + w, y + h)
            selected = (i == self.sel)
            c.create_rectangle(sx, sy, ex, ey, outline="#ffd24a" if selected else "#35e0a1",
                               width=2 if selected else 1, tags="cells")
            if self.show_labels.get():
                r, col = divmod(i, self.cols)
                c.create_text(sx + 3, sy + 2, anchor="nw", text=f"{r + 1},{col + 1}",
                              fill="#ffffff", font=("Segoe UI", 8), tags="cells")
        if self.sel is not None and 0 <= self.sel < len(self.cells):
            for hx, hy in self._handle_points():
                c.create_rectangle(hx - 4, hy - 4, hx + 4, hy + 4,
                                   fill="#ffd24a", outline="#1e1e1e", tags="cells")

    def _handle_points(self) -> list[tuple[float, float]]:
        if self.sel is None:
            return []
        x, y, w, h = self.cells[self.sel]
        pts = {"nw": (x, y), "n": (x + w / 2, y), "ne": (x + w, y),
               "e": (x + w, y + h / 2), "se": (x + w, y + h),
               "s": (x + w / 2, y + h), "sw": (x, y + h), "w": (x, y + h / 2)}
        return [self._to_screen(*pts[k]) for k in HANDLE_NAMES]

    def _handle_at(self, sx: float, sy: float) -> str | None:
        for name, (hx, hy) in zip(HANDLE_NAMES, self._handle_points()):
            if abs(sx - hx) <= HANDLE_TOL and abs(sy - hy) <= HANDLE_TOL:
                return name
        return None

    def _cell_at(self, ix: float, iy: float) -> int | None:
        for i in range(len(self.cells) - 1, -1, -1):
            x, y, w, h = self.cells[i]
            if x <= ix <= x + w and y <= iy <= y + h:
                return i
        return None

    # ------------------------------------------------------------------
    # 鼠标
    # ------------------------------------------------------------------
    def _on_press(self, ev) -> None:
        self.canvas.focus_set()
        if self.img is None:
            return
        if self.sel is not None:
            h = self._handle_at(ev.x, ev.y)
            if h:
                self.mode = "resize"
                self.drag_handle = h
                self.drag_origin = (ev.x, ev.y)
                self.drag_rect = list(self.cells[self.sel])
                self.drag_snapshot = copy.deepcopy(self.cells)
                return
        ix, iy = self._to_image(ev.x, ev.y)
        idx = self._cell_at(ix, iy)
        if idx is None:
            self.sel = None
            self._draw_cells()
            self._sync_selected()
            return
        self.sel = idx
        self.mode = "move"
        self.drag_origin = (ev.x, ev.y)
        self.drag_rect = list(self.cells[idx])
        self.drag_snapshot = copy.deepcopy(self.cells)
        self._draw_cells()
        self._sync_selected()

    def _on_drag(self, ev) -> None:
        if self.mode not in ("move", "resize") or self.sel is None:
            return
        if self.drag_origin is None or self.drag_rect is None:
            return
        dx = (ev.x - self.drag_origin[0]) / self.scale
        dy = (ev.y - self.drag_origin[1]) / self.scale
        x, y, w, h = self.drag_rect
        if self.mode == "move":
            nx, ny = x + dx, y + dy
            if self.img is not None:
                nx = max(0.0, min(nx, self.img.width - w))
                ny = max(0.0, min(ny, self.img.height - h))
            self.cells[self.sel] = [int(round(nx)), int(round(ny)), w, h]
        else:
            x0, y0, x1, y1 = float(x), float(y), float(x + w), float(y + h)
            hname = self.drag_handle or ""
            if hname in ("nw", "w", "sw"):
                x0 += dx
            if hname in ("ne", "e", "se"):
                x1 += dx
            if hname in ("nw", "n", "ne"):
                y0 += dy
            if hname in ("sw", "s", "se"):
                y1 += dy
            if self.img is not None:
                x0 = max(0.0, min(x0, self.img.width))
                x1 = max(0.0, min(x1, self.img.width))
                y0 = max(0.0, min(y0, self.img.height))
                y1 = max(0.0, min(y1, self.img.height))
            if x1 - x0 < MIN_SIZE:
                if hname in ("nw", "w", "sw"):
                    x0 = x1 - MIN_SIZE
                else:
                    x1 = x0 + MIN_SIZE
            if y1 - y0 < MIN_SIZE:
                if hname in ("nw", "n", "ne"):
                    y0 = y1 - MIN_SIZE
                else:
                    y1 = y0 + MIN_SIZE
            self.cells[self.sel] = [int(round(x0)), int(round(y0)),
                                    int(round(x1 - x0)), int(round(y1 - y0))]
        self._draw_cells()
        self._sync_selected()

    def _on_release(self, ev) -> None:
        if self.mode and self.drag_snapshot is not None and self.sel is not None:
            if self.cells[self.sel] != self.drag_snapshot[self.sel]:
                self.undo_stack.append(self.drag_snapshot)
                if len(self.undo_stack) > 200:
                    self.undo_stack.pop(0)
                self.redo_stack.clear()
        self.mode = None
        self.drag_origin = None
        self.drag_rect = None
        self.drag_handle = None
        self.drag_snapshot = None
        self._sync_selected()

    def _on_motion(self, ev) -> None:
        if self.img is None:
            return
        ix, iy = self._to_image(ev.x, ev.y)
        idx = self._cell_at(ix, iy)
        if idx is None:
            self.status(f"光标 ({int(ix)}, {int(iy)}) 不在任何格子内")
        else:
            r, col = divmod(idx, self.cols)
            self.status(f"光标 ({int(ix)}, {int(iy)}) → 格子 行{r + 1} 列{col + 1}"
                        f"（第 {idx + 1} 个，共 {len(self.cells)} 个）")

    # ------------------------------------------------------------------
    # 编辑操作
    # ------------------------------------------------------------------
    def _sync_selected(self) -> None:
        if self.sel is None or not (0 <= self.sel < len(self.cells)):
            self.sel_info.set("（未选中）")
            for v in self.cell_vars.values():
                v.set("")
            return
        r, col = divmod(self.sel, self.cols)
        self.sel_info.set(f"行{r + 1} 列{col + 1}")
        x, y, w, h = self.cells[self.sel]
        for k, val in (("x", x), ("y", y), ("w", w), ("h", h)):
            self.cell_vars[k].set(str(val))

    def _push_undo(self) -> None:
        self.undo_stack.append(copy.deepcopy(self.cells))
        if len(self.undo_stack) > 200:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self) -> None:
        if not self.undo_stack:
            self.status("没有可撤销的操作")
            return
        self.redo_stack.append(copy.deepcopy(self.cells))
        self.cells = self.undo_stack.pop()
        self._draw_cells()
        self._sync_selected()
        self.status("已撤销")

    def redo(self) -> None:
        if not self.redo_stack:
            self.status("没有可重做的操作")
            return
        self.undo_stack.append(copy.deepcopy(self.cells))
        self.cells = self.redo_stack.pop()
        self._draw_cells()
        self._sync_selected()
        self.status("已重做")

    def _nudge(self, dx: int, dy: int, step: int = 1) -> None:
        if self.sel is None:
            return
        self._push_undo()
        x, y, w, h = self.cells[self.sel]
        nx, ny = x + dx * step, y + dy * step
        if self.img is not None:
            nx = max(0, min(nx, self.img.width - w))
            ny = max(0, min(ny, self.img.height - h))
        self.cells[self.sel] = [nx, ny, w, h]
        self._draw_cells()
        self._sync_selected()
        r, col = divmod(self.sel, self.cols)
        self.status(f"格子 行{r + 1} 列{col + 1} 移动到 ({nx}, {ny})")

    def apply_uniform_grid(self) -> None:
        try:
            vals = {k: float(self.grid_vars[k].get()) for k in ("x0", "y0", "dx", "dy", "w", "h")}
        except ValueError:
            messagebox.showerror("统一网格", "x0/y0/dx/dy/w/h 必须是数字")
            return
        if vals["w"] < MIN_SIZE or vals["h"] < MIN_SIZE:
            messagebox.showerror("统一网格", f"w/h 不能小于 {MIN_SIZE}")
            return
        self._push_undo()
        self.cells = default_cells(self.rows, self.cols, vals)
        self._draw_cells()
        self._sync_selected()
        self.status(f"已生成统一网格：{self.rows}x{self.cols}，x0={vals['x0']:g} y0={vals['y0']:g} "
                    f"dx={vals['dx']:g} dy={vals['dy']:g} w={vals['w']:g} h={vals['h']:g}")

    def reset_default(self) -> None:
        self._push_undo()
        self.rows, self.cols = DEFAULT_ROWS, DEFAULT_COLS
        self.cells = default_cells()
        self.sel = None
        self._draw_cells()
        self._sync_selected()
        self.status("已重置为 1280x720 默认 5x9 网格")

    def apply_selected(self) -> None:
        if self.sel is None:
            return
        try:
            x = int(self.cell_vars["x"].get())
            y = int(self.cell_vars["y"].get())
            w = int(self.cell_vars["w"].get())
            h = int(self.cell_vars["h"].get())
        except ValueError:
            messagebox.showerror("选中格", "x/y/w/h 必须是整数")
            return
        if w < MIN_SIZE or h < MIN_SIZE:
            messagebox.showerror("选中格", f"w/h 不能小于 {MIN_SIZE}")
            return
        if self.img is not None:
            x = max(0, min(x, self.img.width - w))
            y = max(0, min(y, self.img.height - h))
        self._push_undo()
        self.cells[self.sel] = [x, y, w, h]
        self._draw_cells()
        self._sync_selected()
        self.status(f"已更新选中格：{self.cells[self.sel]}")

    def apply_size_to_all(self) -> None:
        if self.sel is None:
            messagebox.showinfo("统一尺寸", "先选中一个格子")
            return
        _, _, w, h = self.cells[self.sel]
        self._push_undo()
        new_cells = []
        for x, y, ow, oh in self.cells:
            cx, cy = x + ow / 2.0, y + oh / 2.0
            new_cells.append([int(round(cx - w / 2.0)), int(round(cy - h / 2.0)), w, h])
        self.cells = new_cells
        self._draw_cells()
        self._sync_selected()
        self.status(f"已把尺寸 {w}x{h} 应用到全部 {len(self.cells)} 格（中心不动）")

    # ------------------------------------------------------------------
    # 棋盘读写
    # ------------------------------------------------------------------
    def open_board(self, path: str | None = None) -> None:
        if not path:
            initial = DEFAULT_BOARD_DIR if DEFAULT_BOARD_DIR.is_dir() else ROOT
            path = filedialog.askopenfilename(
                title="打开棋盘 JSON", initialdir=str(initial),
                filetypes=[("棋盘 JSON", "*.json"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            rows, cols, cells = cells_from_raw(raw)
        except Exception as e:
            messagebox.showerror("打开棋盘失败", f"{path}\n\n{e}")
            return
        self.rows, self.cols, self.cells = rows, cols, cells
        self.board_path = Path(path)
        # 从路径反推 世界/关卡（board/<世界>/<关卡>.json）
        try:
            rel = Path(path).resolve().relative_to(DEFAULT_BOARD_DIR.resolve())
            if len(rel.parts) == 2 and rel.suffix.lower() == ".json":
                self.world_var.set(rel.parts[0])
                self.level_var.set(rel.stem)
        except Exception:
            pass
        self.sel = None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._draw_cells()
        self._sync_selected()
        self.status(f"已载入棋盘：{path}（{rows}x{cols}，{len(cells)} 格）")

    def _board_name(self) -> str:
        w = self.world_var.get().strip()
        lv = self.level_var.get().strip()
        return f"{w}_{lv}" if (w and lv) else "board"

    def _write_board(self, path: Path, name: str) -> None:
        grid = cells_to_grid(self.cells, self.rows, self.cols)
        data: dict = {"name": name, "rows": self.rows, "cols": self.cols}
        if grid is not None:
            # 仍是统一网格 → 保持 grid 紧凑写法（与 default.json 原格式一致）
            data["grid"] = grid
            kind = "grid"
        else:
            data["cells"] = [[int(v) for v in rect] for rect in self.cells]
            kind = "cells"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
        except Exception as e:
            messagebox.showerror("保存失败", f"{path}\n\n{e}")
            return
        self.board_path = path
        self.status(f"已保存棋盘（{kind}）：{path}")

    def save_default(self) -> None:
        """写 board/default.json（所有没有单独覆盖的关卡共用）。"""
        self._write_board(DEFAULT_BOARD_DIR / "default.json", "default")

    def save_override(self) -> None:
        """写 board/<世界>/<关卡>.json（该关专用覆盖）。"""
        world = self.world_var.get().strip()
        lv = self.level_var.get().strip()
        if not world or not lv:
            messagebox.showerror("保存世界/关卡", "先填世界名和关卡号（如 神秘埃及 / 2）")
            return
        if not re.fullmatch(r"\d+", lv):
            messagebox.showerror("保存世界/关卡", "关卡号必须是数字")
            return
        n = int(lv)
        self.level_var.set(str(n))
        self._write_board(DEFAULT_BOARD_DIR / world / f"{n}.json", f"{world}_{n}")

    def save_as(self) -> None:
        path = self.board_path
        initial_dir = DEFAULT_BOARD_DIR if DEFAULT_BOARD_DIR.is_dir() else ROOT
        initial_file = path.name if path is not None else "default.json"
        try:
            DEFAULT_BOARD_DIR.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        chosen = filedialog.asksaveasfilename(
            title="另存棋盘 JSON", initialdir=str(initial_dir),
            initialfile=initial_file, defaultextension=".json",
            filetypes=[("棋盘 JSON", "*.json")])
        if not chosen:
            return
        self._write_board(Path(chosen), self._board_name())

    def save_board(self) -> None:
        """Ctrl+S：有当前文件就存回当前文件，否则写 default。"""
        if self.board_path is not None:
            self._write_board(self.board_path, self._board_name())
        else:
            self.save_default()


def main() -> int:
    image_path = None
    board_path = None
    for arg in sys.argv[1:]:
        if arg.lower().endswith(".json"):
            board_path = arg
        else:
            image_path = arg
    app = Calibrator(image_path=image_path, board_path=board_path)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
