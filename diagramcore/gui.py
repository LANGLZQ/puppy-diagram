"""小狗流程图 GUI：形状库、拖动、连线、撤销重做、缩放平移、网格吸附、模板、
校验、搜索、配色、分组框、折线走线、JSON/SVG/Mermaid/DOT/Markdown。无广告。"""
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
from pathlib import Path
from .core import (Diagram, SHAPES, History, TEMPLATES, make_template,
                   parse_mermaid, demo_diagram, _edge_points)

BG, ACCENT = "#f4f8fc", "#2f7fd0"
PALETTE = ["#e8f2ff", "#dcfce7", "#fef9c3", "#ffe4e6", "#ede9fe", "#ffedd5", "#ffffff"]
GRID = 20

class DiagramApp:
    def __init__(self, root):
        self.root = root; root.title("小狗流程图"); root.geometry("1180x760")
        root.configure(bg=BG)
        self.dg = demo_diagram(); self.selected = None; self.connect_from = None
        self._drag = None; self._drag_moved = False; self._pan = None
        self.history = History(); self.zoom = 1.0; self.ox = self.oy = 0.0
        self.snap = True; self.show_grid = True; self.highlight = set()
        bar = tk.Frame(root, bg=BG); bar.pack(fill="x", padx=8, pady=(6, 2))
        for text, fn in [("新建", self.new), ("打开", self.open_json),
                         ("保存 JSON", self.save_json), ("导出 SVG", self.export_svg),
                         ("导入 Mermaid", self.import_mermaid),
                         ("导出 Mermaid", self.export_mermaid),
                         ("导出 DOT", self.export_dot), ("模板", self.pick_template),
                         ("校验", self.validate)]:
            tk.Button(bar, text=text, command=fn, bg="white", fg="#1a2a3a",
                      activebackground="#dbeafe", relief="groove").pack(side="left", padx=3)
        bar2 = tk.Frame(root, bg=BG); bar2.pack(fill="x", padx=8, pady=(0, 6))
        for text, fn in [("撤销", self.undo), ("重做", self.redo),
                         ("自动布局", self.auto_layout), ("换方向", self.cycle_direction),
                         ("连线模式", self.toggle_connect), ("复制节点", self.duplicate),
                         ("删除选中", self.delete_selected), ("搜索", self.search),
                         ("折线/直线", self.toggle_routing), ("网格吸附", self.toggle_snap),
                         ("放大", lambda: self.set_zoom(self.zoom * 1.2)),
                         ("缩小", lambda: self.set_zoom(self.zoom / 1.2)),
                         ("适应视图", self.fit_view)]:
            tk.Button(bar2, text=text, command=fn, bg="white", fg="#1a2a3a",
                      activebackground="#dbeafe", relief="groove").pack(side="left", padx=3)
        body = tk.Frame(root, bg=BG); body.pack(fill="both", expand=True)
        left = tk.Frame(body, bg="white", width=180); left.pack(side="left", fill="y", padx=6, pady=6)
        tk.Label(left, text="形状库（点击添加）", bg="white", fg=ACCENT,
                 font=("", 11, "bold")).pack(pady=6)
        for shape, name in SHAPES.items():
            tk.Button(left, text=name, bg="#eef4fb", relief="groove",
                      command=lambda s=shape: self.add_shape(s)).pack(fill="x", padx=8, pady=2)
        tk.Label(left, text="选中节点填充色", bg="white", fg=ACCENT,
                 font=("", 11, "bold")).pack(pady=(10, 4))
        pal = tk.Frame(left, bg="white"); pal.pack(padx=8)
        for i, color in enumerate(PALETTE):
            tk.Button(pal, bg=color, width=2, relief="groove",
                      command=lambda c=color: self.apply_fill(c)).grid(row=i // 4, column=i % 4, padx=2, pady=2)
        tk.Label(left, text="拖动移动 · 双击改文字\n连线模式点两个节点\n滚轮缩放 · 右键拖动画布\nCtrl+Z/Y 撤销重做\nCtrl+D 复制 · Del 删除\n方向键微移选中节点",
                 bg="white", fg="#667", justify="left").pack(pady=10, padx=8)
        self.canvas = tk.Canvas(body, bg="white", highlightthickness=1,
                                highlightbackground="#cbd5e1")
        self.canvas.pack(side="left", fill="both", expand=True, padx=6, pady=6)
        self.status = tk.Label(root, text="就绪", bg=BG, fg="#445", anchor="w")
        self.status.pack(fill="x", padx=8, pady=4)
        c = self.canvas
        c.bind("<Button-1>", self.on_click); c.bind("<B1-Motion>", self.on_drag)
        c.bind("<Double-Button-1>", self.on_double)
        c.bind("<Button-3>", lambda e: setattr(self, "_pan", (e.x, e.y, self.ox, self.oy)))
        c.bind("<B3-Motion>", self.on_pan)
        c.bind("<MouseWheel>", lambda e: self.set_zoom(self.zoom * (1.1 if e.delta > 0 else 0.9)))
        c.bind("<Button-4>", lambda e: self.set_zoom(self.zoom * 1.1))
        c.bind("<Button-5>", lambda e: self.set_zoom(self.zoom * 0.9))
        root.bind("<Control-z>", lambda e: self.undo())
        root.bind("<Control-y>", lambda e: self.redo())
        root.bind("<Control-d>", lambda e: self.duplicate())
        root.bind("<Control-f>", lambda e: self.search())
        root.bind("<Delete>", lambda e: self.delete_selected())
        for key, dx, dy in [("<Left>", -GRID, 0), ("<Right>", GRID, 0),
                            ("<Up>", 0, -GRID), ("<Down>", 0, GRID)]:
            root.bind(key, lambda e, dx=dx, dy=dy: self.nudge(dx, dy))
        self.redraw()

    # 坐标变换（缩放/平移）
    def X(self, x): return x * self.zoom + self.ox
    def Y(self, y): return y * self.zoom + self.oy
    def inv(self, x, y): return (x - self.ox) / self.zoom, (y - self.oy) / self.zoom
    def set_zoom(self, z):
        self.zoom = min(3.0, max(0.25, z)); self.redraw()
    def fit_view(self):
        if not self.dg.nodes: return
        w = max(self.canvas.winfo_width(), 400); h = max(self.canvas.winfo_height(), 300)
        minx = min(n.x for n in self.dg.nodes.values()); miny = min(n.y for n in self.dg.nodes.values())
        maxx = max(n.x + n.w for n in self.dg.nodes.values())
        maxy = max(n.y + n.h for n in self.dg.nodes.values())
        self.zoom = min(2.0, max(0.2, min(w / max(maxx - minx + 80, 1),
                                          h / max(maxy - miny + 80, 1))))
        self.ox = 40 - minx * self.zoom; self.oy = 40 - miny * self.zoom
        self.redraw()
    def on_pan(self, ev):
        if self._pan:
            x0, y0, ox, oy = self._pan
            self.ox, self.oy = ox + ev.x - x0, oy + ev.y - y0; self.redraw()

    def snapshot(self): self.history.push(self.dg)

    def redraw(self):
        c = self.canvas; c.delete("all"); z = self.zoom
        if self.show_grid:
            w, h = max(c.winfo_width(), 800), max(c.winfo_height(), 600)
            step = GRID * z
            if step >= 8:
                x = self.ox % step
                while x < w:
                    c.create_line(x, 0, x, h, fill="#eef2f7"); x += step
                y = self.oy % step
                while y < h:
                    c.create_line(0, y, w, y, fill="#eef2f7"); y += step
        for gid, label in self.dg.groups.items():
            ns = [n for n in self.dg.nodes.values() if n.group == gid]
            if not ns: continue
            gx, gy = min(n.x for n in ns) - 22, min(n.y for n in ns) - 34
            gx2 = max(n.x + n.w for n in ns) + 22; gy2 = max(n.y + n.h for n in ns) + 22
            c.create_rectangle(self.X(gx), self.Y(gy), self.X(gx2), self.Y(gy2),
                               outline="#94a3b8", dash=(6, 4), fill="#f8fafc")
            c.create_text(self.X(gx) + 10, self.Y(gy) + 12, text=str(label),
                          anchor="w", fill="#475569", font=("", 11, "bold"))
        for e in self.dg.edges:
            if e.style == "invisible": continue
            a, b = self.dg.nodes[e.src], self.dg.nodes[e.dst]
            arrow = None if e.style in ("line", "dottedline", "thickline") else (
                tk.BOTH if e.style == "bidir" else tk.LAST)
            kw = dict(fill="#445", width=3 if e.style in ("thick", "thickline") else 2,
                      dash=(5, 4) if e.style in ("dotted", "dottedline") else None,
                      arrow=arrow)
            if e.src == e.dst:
                cx, cy = self.X(a.x + a.w / 2), self.Y(a.y)
                c.create_line(cx - 24 * z, cy, cx - 46 * z, cy - 52 * z,
                              cx + 46 * z, cy - 52 * z, cx + 24 * z, cy,
                              smooth=True, **kw)
                lx, ly = cx, cy - 44 * z
            else:
                pts = _edge_points(a, b, self.dg.edge_routing, self.dg.direction)
                flat = [v for x, y in pts for v in (self.X(x), self.Y(y))]
                c.create_line(*flat, **kw)
                mx, my = pts[len(pts) // 2] if len(pts) > 2 else (
                    (pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2)
                lx, ly = self.X(mx), self.Y(my)
            if e.label:
                t = c.create_text(lx, ly, text=e.label, fill="#333")
                bb = c.bbox(t)
                if bb:
                    bg = c.create_rectangle(bb[0] - 3, bb[1] - 1, bb[2] + 3, bb[3] + 1,
                                            fill="white", outline="")
                    c.tag_lower(bg, t)
        for n in self.dg.nodes.values():
            outline = "#e11d48" if n.id == self.selected else (
                "#f59e0b" if n.id in self.highlight else "#4a7fb5")
            width = 3 if n.id in (self.selected,) or n.id in self.highlight else 2
            x, y, w, h = self.X(n.x), self.Y(n.y), n.w * z, n.h * z
            if n.shape == "diamond":
                c.create_polygon(x + w/2, y, x + w, y + h/2, x + w/2, y + h, x, y + h/2,
                                 fill=n.fill, outline=outline, width=width)
            elif n.shape in ("ellipse", "circle", "cylinder", "doublecircle"):
                c.create_oval(x, y, x + w, y + h, fill=n.fill, outline=outline, width=width)
                if n.shape == "doublecircle":
                    c.create_oval(x + 7, y + 7, x + w - 7, y + h - 7, outline=outline)
            elif n.shape == "parallelogram":
                c.create_polygon(x + 18, y, x + w, y, x + w - 18, y + h, x, y + h,
                                 fill=n.fill, outline=outline, width=width)
            elif n.shape == "trapezoid":
                c.create_polygon(x + 18, y, x + w - 18, y, x + w, y + h, x, y + h,
                                 fill=n.fill, outline=outline, width=width)
            elif n.shape == "flag":
                c.create_polygon(x, y, x + w, y, x + w - 16, y + h/2, x + w, y + h, x, y + h,
                                 fill=n.fill, outline=outline, width=width)
            elif n.shape == "hexagon":
                c.create_polygon(x + 18, y, x + w - 18, y, x + w, y + h/2,
                                 x + w - 18, y + h, x + 18, y + h, x, y + h/2,
                                 fill=n.fill, outline=outline, width=width)
            else:
                c.create_rectangle(x, y, x + w, y + h, fill=n.fill,
                                   outline=outline, width=width)
            c.create_text(x + w/2, y + h/2, text=n.label, fill="#1a2a3a",
                          width=max(w - 12, 30))
        self.status.config(
            text=f"{self.dg.title} · 节点 {len(self.dg.nodes)} · 连线 {len(self.dg.edges)}"
                 f" · 分组 {len(self.dg.groups)} · {self.dg.direction} · 缩放 {self.zoom:.0%}"
                 + (" · 连线模式：点起点再点终点" if self.connect_from is not None else "")
                 + (" · 吸附开" if self.snap else " · 吸附关"))

    def _hit(self, x, y):
        wx, wy = self.inv(x, y)
        for n in reversed(list(self.dg.nodes.values())):
            if n.x <= wx <= n.x + n.w and n.y <= wy <= n.y + n.h: return n.id
        return None

    def on_click(self, ev):
        self.canvas.focus_set()
        nid = self._hit(ev.x, ev.y)
        if self.connect_from is not None and nid:
            if self.connect_from == "__start__":
                self.connect_from = nid; self.selected = nid
            elif nid != self.connect_from:
                label = simpledialog.askstring("连线标签", "标签（可空）：", parent=self.root) or ""
                self.snapshot(); self.dg.add_edge(self.connect_from, nid, label)
                self.connect_from = None
            self.redraw(); return
        self.selected = nid; self._drag_moved = False
        if nid:
            wx, wy = self.inv(ev.x, ev.y)
            n = self.dg.nodes[nid]; self._drag = (nid, wx - n.x, wy - n.y)
        self.redraw()

    def on_drag(self, ev):
        if self._drag:
            if not self._drag_moved:
                self.snapshot(); self._drag_moved = True
            nid, dx, dy = self._drag
            wx, wy = self.inv(ev.x, ev.y)
            nx, ny = max(0, wx - dx), max(0, wy - dy)
            if self.snap:
                nx, ny = round(nx / GRID) * GRID, round(ny / GRID) * GRID
            self.dg.move(nid, nx, ny); self.redraw()

    def on_double(self, ev):
        nid = self._hit(ev.x, ev.y)
        if nid:
            label = simpledialog.askstring("编辑文字", "节点文字：",
                                           initialvalue=self.dg.nodes[nid].label,
                                           parent=self.root)
            if label is not None and label != self.dg.nodes[nid].label:
                self.snapshot(); self.dg.rename(nid, label); self.dg.fit_sizes()
            self.redraw()

    def add_shape(self, shape):
        self.snapshot()
        n = self.dg.add_node(SHAPES[shape].split("（")[0], shape,
                             x=120 + (len(self.dg.nodes) % 5) * 40,
                             y=100 + (len(self.dg.nodes) % 5) * 30)
        self.selected = n.id; self.redraw()

    def toggle_connect(self):
        self.connect_from = None if self.connect_from is not None else "__start__"
        self.redraw()
    def toggle_snap(self): self.snap = not self.snap; self.redraw()
    def toggle_routing(self):
        self.dg.edge_routing = "elbow" if self.dg.edge_routing == "straight" else "straight"
        self.redraw()

    def duplicate(self):
        if not self.selected: return
        self.snapshot()
        self.selected = self.dg.duplicate_node(self.selected).id; self.redraw()

    def nudge(self, dx, dy):
        if not self.selected: return
        self.snapshot()
        n = self.dg.nodes[self.selected]
        self.dg.move(self.selected, max(0, n.x + dx), max(0, n.y + dy)); self.redraw()

    def apply_fill(self, color):
        if not self.selected:
            messagebox.showinfo("提示", "先点选一个节点再选颜色"); return
        self.snapshot(); self.dg.set_fill(self.selected, color); self.redraw()

    def undo(self):
        prev = self.history.undo(self.dg)
        if prev is not None:
            self.dg = prev; self.selected = None; self.highlight = set(); self.redraw()
    def redo(self):
        nxt = self.history.redo(self.dg)
        if nxt is not None:
            self.dg = nxt; self.selected = None; self.highlight = set(); self.redraw()

    def search(self):
        q = simpledialog.askstring("搜索节点", "输入文字或 id：", parent=self.root)
        if q is None: return
        hits = self.dg.search(q); self.highlight = set(hits)
        if hits: self.selected = hits[0]
        self.redraw()
        self.status.config(text=f"搜索「{q}」命中 {len(hits)} 个节点（橙框）")

    def validate(self):
        issues = self.dg.validate()
        text = "校验通过：未发现问题" if not issues else "\n".join(
            f"[{i['level']}] {i['message']}" for i in issues)
        messagebox.showinfo("图校验", text)

    def pick_template(self):
        win = tk.Toplevel(self.root); win.title("选择模板"); win.geometry("300x260")
        lb = tk.Listbox(win, font=("", 12)); lb.pack(fill="both", expand=True, padx=10, pady=10)
        keys = list(TEMPLATES)
        for k in keys: lb.insert("end", f"{TEMPLATES[k][0]}（{k}）")
        lb.selection_set(0)
        def use():
            sel = lb.curselection()
            if sel:
                self.snapshot(); self.dg = make_template(keys[sel[0]])
                self.selected = None; self.highlight = set(); win.destroy(); self.fit_view()
        tk.Button(win, text="使用此模板", command=use).pack(pady=8)
        lb.bind("<Double-Button-1>", lambda e: use())

    def delete_selected(self):
        if not self.selected: return
        if messagebox.askyesno("确认删除",
                               f"删除节点「{self.dg.nodes[self.selected].label}」及其连线？"):
            self.snapshot(); self.dg.remove_node(self.selected)
            self.selected = None; self.redraw()

    def auto_layout(self):
        self.snapshot(); self.dg.layout(); self.fit_view()
    def cycle_direction(self):
        order = ["TD", "LR", "BT", "RL"]
        nxt = order[(order.index(self.dg.direction) + 1) % len(order)]
        self.snapshot(); self.dg.layout(nxt); self.fit_view()
    def new(self):
        if messagebox.askyesno("新建", "清空当前画布？（可撤销）"):
            self.snapshot(); self.dg = Diagram(); self.selected = None; self.redraw()
    def open_json(self):
        p = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if p:
            try:
                dg = Diagram.load(p)
            except Exception as e:
                messagebox.showerror("打开失败", str(e)); return
            self.snapshot(); self.dg = dg; self.selected = None; self.fit_view()
    def save_json(self):
        p = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if p: self.dg.save(p); self.status.config(text=f"已保存 {p}")
    def export_svg(self):
        p = filedialog.asksaveasfilename(defaultextension=".svg", filetypes=[("SVG", "*.svg")])
        if p: self.dg.save_svg(p); self.status.config(text=f"已导出 {p}")
    def import_mermaid(self):
        p = filedialog.askopenfilename(filetypes=[("Mermaid", "*.mmd *.md *.txt")])
        if p:
            self.snapshot()
            self.dg = parse_mermaid(Path(p).read_text(encoding="utf-8"))
            self.dg.layout(); self.selected = None; self.fit_view()
    def export_mermaid(self):
        p = filedialog.asksaveasfilename(defaultextension=".mmd", filetypes=[("Mermaid", "*.mmd")])
        if p:
            Path(p).write_text(self.dg.to_mermaid(), encoding="utf-8")
            self.status.config(text=f"已导出 {p}")
    def export_dot(self):
        p = filedialog.asksaveasfilename(defaultextension=".dot", filetypes=[("DOT", "*.dot")])
        if p:
            Path(p).write_text(self.dg.to_dot(), encoding="utf-8")
            self.status.config(text=f"已导出 {p}")

def create_app(root=None):
    root = root or tk.Tk(); return DiagramApp(root)

def main():
    root = tk.Tk(); DiagramApp(root); root.mainloop()

if __name__ == "__main__":
    main()
