"""小狗流程图核心：节点/连线/分组、分层布局、SVG/DOT/Markdown 导出、
Mermaid 子集导入导出、JSON、撤销历史、校验、模板。纯标准库，自写实现。"""
from __future__ import annotations
import copy, json, re, html
from dataclasses import dataclass, field, asdict
from pathlib import Path

SHAPES = {
    "rect": "矩形（处理）", "rounded": "圆角矩形", "diamond": "菱形（判断）",
    "ellipse": "椭圆", "circle": "圆形", "stadium": "体育场形（开始/结束）",
    "cylinder": "圆柱（数据库）", "parallelogram": "平行四边形（输入输出）",
    "hexagon": "六边形", "subroutine": "子程序", "trapezoid": "梯形（手动操作）",
    "doublecircle": "双圆（终止）", "flag": "旗形（文档/标记）",
}
EDGE_STYLES = ("arrow", "line", "dotted", "thick", "bidir", "dottedline",
               "thickline", "circle", "cross", "invisible")
DIRECTIONS = ("TD", "LR", "BT", "RL")
DEFAULT_FILL = "#e8f2ff"
_MERMAID_SHAPES = [
    (r"\(\(\((?P<t>.*?)\)\)\)", "doublecircle"),
    (r"\(\[(?P<t>.*?)\]\)", "stadium"), (r"\[\((?P<t>.*?)\)\]", "cylinder"),
    (r"\(\((?P<t>.*?)\)\)", "circle"), (r"\[\[(?P<t>.*?)\]\]", "subroutine"),
    (r"\{\{(?P<t>.*?)\}\}", "hexagon"),
    (r"\[/\s*(?P<t>.*?)\s*/\]", "parallelogram"),
    (r"\[/\s*(?P<t>.*?)\s*\\\]", "trapezoid"),
    (r"\[\\\s*(?P<t>.*?)\s*/\]", "trapezoid"),
    (r"\[\\\s*(?P<t>.*?)\s*\\\]", "parallelogram"),
    (r">(?P<t>.*?)\]", "flag"),
    (r"\[(?P<t>.*?)\]", "rect"), (r"\{(?P<t>.*?)\}", "diamond"),
    (r"\((?P<t>.*?)\)", "rounded"),
]
_SHAPE_TO_MERMAID = {
    "rect": ("[", "]"), "rounded": ("(", ")"), "diamond": ("{", "}"),
    "stadium": ("([", "])"), "cylinder": ("[(", ")]"), "circle": ("((", "))"),
    "subroutine": ("[[", "]]"), "ellipse": ("((", "))"),
    "parallelogram": ("[/", "/]"), "hexagon": ("{{", "}}"),
    "trapezoid": ("[/", "\\]"), "doublecircle": ("(((", ")))"), "flag": (">", "]"),
}
_AT_SHAPE_ALIASES = {
    "rect": "rect", "proc": "rect", "process": "rect", "rectangle": "rect",
    "rounded": "rounded", "event": "rounded", "stadium": "stadium",
    "terminal": "stadium", "pill": "stadium", "fr-rect": "subroutine",
    "subprocess": "subroutine", "subroutine": "subroutine", "cyl": "cylinder",
    "db": "cylinder", "database": "cylinder", "cylinder": "cylinder",
    "circle": "circle", "circ": "circle", "diam": "diamond",
    "decision": "diamond", "diamond": "diamond", "question": "diamond",
    "hex": "hexagon", "hexagon": "hexagon", "lean-r": "parallelogram",
    "lean-l": "parallelogram", "in-out": "parallelogram",
    "trap-b": "trapezoid", "trap-t": "trapezoid", "trapezoid": "trapezoid",
    "dbl-circ": "doublecircle", "double-circle": "doublecircle",
    "doc": "flag", "document": "flag", "flag": "flag",
}
_EDGE_TO_MERMAID = {"arrow": "-->", "line": "---", "dotted": "-.->", "thick": "==>",
                    "bidir": "<-->", "dottedline": "-.-", "thickline": "===",
                    "circle": "--o", "cross": "--x", "invisible": "~~~"}

@dataclass
class Node:
    id: str; label: str; shape: str = "rect"; x: float = 80.0; y: float = 80.0
    w: float = 150.0; h: float = 56.0; fill: str = DEFAULT_FILL; group: str = ""

@dataclass
class Edge:
    src: str; dst: str; label: str = ""; style: str = "arrow"

@dataclass
class Diagram:
    title: str = "未命名流程图"; direction: str = "TD"
    nodes: dict = field(default_factory=dict); edges: list = field(default_factory=list)
    groups: dict = field(default_factory=dict)
    edge_routing: str = "straight"
    _seq: int = 0

    def add_node(self, label="新节点", shape="rect", x=80, y=80, node_id=None,
                 fill=DEFAULT_FILL, group=""):
        if shape not in SHAPES: raise ValueError(f"未知形状: {shape}，可选 {list(SHAPES)}")
        if node_id is None:
            while True:
                self._seq += 1; node_id = f"N{self._seq}"
                if node_id not in self.nodes: break
        if node_id in self.nodes: raise ValueError(f"节点 id 已存在: {node_id}")
        n = Node(str(node_id), str(label), shape, float(x), float(y), fill=fill, group=group or "")
        self.nodes[n.id] = n; return n

    def get_or_add(self, node_id, label=None, shape=None, group=""):
        if node_id in self.nodes:
            n = self.nodes[node_id]
            if label is not None: n.label = label
            if shape is not None: n.shape = shape
            if group and not n.group: n.group = group
            return n
        return self.add_node(label if label is not None else node_id,
                             shape or "rect", node_id=node_id, group=group)

    def remove_node(self, node_id):
        if node_id not in self.nodes: raise KeyError(node_id)
        del self.nodes[node_id]
        self.edges = [e for e in self.edges if e.src != node_id and e.dst != node_id]

    def add_edge(self, src, dst, label="", style="arrow"):
        for i in (src, dst):
            if i not in self.nodes: raise KeyError(f"节点不存在: {i}")
        if style not in EDGE_STYLES: raise ValueError(f"未知连线样式: {style}，可选 {EDGE_STYLES}")
        e = Edge(src, dst, str(label), style); self.edges.append(e); return e

    def rename(self, node_id, label): self.nodes[node_id].label = str(label)
    def move(self, node_id, x, y):
        n = self.nodes[node_id]; n.x, n.y = float(x), float(y)
    def set_fill(self, node_id, fill): self.nodes[node_id].fill = str(fill)

    def duplicate_node(self, node_id, dx=36, dy=36):
        src = self.nodes[node_id]
        n = self.add_node(src.label, src.shape, src.x + dx, src.y + dy,
                          fill=src.fill, group=src.group)
        n.w, n.h = src.w, src.h
        return n

    def search(self, query):
        q = str(query).strip().lower()
        if not q: return []
        return [n.id for n in self.nodes.values()
                if q in n.label.lower() or q in n.id.lower()]

    def align(self, node_ids, mode="left"):
        ns = [self.nodes[i] for i in node_ids if i in self.nodes]
        if len(ns) < 2: return ns
        if mode == "left":
            v = min(n.x for n in ns)
            for n in ns: n.x = v
        elif mode == "right":
            v = max(n.x + n.w for n in ns)
            for n in ns: n.x = v - n.w
        elif mode == "top":
            v = min(n.y for n in ns)
            for n in ns: n.y = v
        elif mode == "bottom":
            v = max(n.y + n.h for n in ns)
            for n in ns: n.y = v - n.h
        elif mode == "center-x":
            v = sum(n.x + n.w / 2 for n in ns) / len(ns)
            for n in ns: n.x = v - n.w / 2
        elif mode == "center-y":
            v = sum(n.y + n.h / 2 for n in ns) / len(ns)
            for n in ns: n.y = v - n.h / 2
        else: raise ValueError(f"未知对齐方式: {mode}")
        return ns

    def distribute(self, node_ids, axis="x"):
        ns = sorted((self.nodes[i] for i in node_ids if i in self.nodes),
                    key=lambda n: n.x if axis == "x" else n.y)
        if len(ns) < 3: return ns
        c = [(n.x + n.w / 2) if axis == "x" else (n.y + n.h / 2) for n in ns]
        step = (c[-1] - c[0]) / (len(ns) - 1)
        for i, n in enumerate(ns):
            if axis == "x": n.x = c[0] + i * step - n.w / 2
            else: n.y = c[0] + i * step - n.h / 2
        return ns

    def snap_all(self, grid=20):
        if grid <= 0: raise ValueError("grid 必须为正")
        for n in self.nodes.values():
            n.x = round(n.x / grid) * grid; n.y = round(n.y / grid) * grid

    def fit_sizes(self):
        for n in self.nodes.values():
            lines = _wrap_label(n.label, 10 ** 9)
            widest = max((_text_width(l) for l in lines), default=0)
            n.w = min(320.0, max(110.0, widest + 36))
            wrapped = _wrap_label(n.label, n.w - 20)
            n.h = max(52.0, 30 + 19 * len(wrapped))
        return self

    def validate(self):
        issues = []
        def add(level, code, msg, node=""):
            issues.append({"level": level, "code": code, "message": msg, "node": node})
        if not self.nodes:
            add("warn", "empty", "图为空，没有节点"); return issues
        indeg = {i: 0 for i in self.nodes}; outdeg = {i: 0 for i in self.nodes}
        seen = set()
        for e in self.edges:
            outdeg[e.src] += 1; indeg[e.dst] += 1
            if e.src == e.dst: add("warn", "self-loop", f"节点「{self.nodes[e.src].label}」有自环连线", e.src)
            key = (e.src, e.dst, e.style)
            if key in seen: add("warn", "dup-edge", f"重复连线 {e.src} -> {e.dst}", e.src)
            seen.add(key)
        for n in self.nodes.values():
            if not n.label.strip(): add("warn", "empty-label", f"节点 {n.id} 文字为空", n.id)
            if len(self.nodes) > 1 and indeg[n.id] == 0 and outdeg[n.id] == 0:
                add("warn", "orphan", f"孤立节点「{n.label}」没有任何连线", n.id)
            if n.shape == "diamond" and outdeg[n.id] < 2:
                add("warn", "decision", f"判断节点「{n.label}」只有 {outdeg[n.id]} 条出边，通常应有是/否两条分支", n.id)
        color, stack, cycle = {}, [], []
        def dfs(u):
            color[u] = 1; stack.append(u)
            for e in self.edges:
                if e.src != u or e.dst == u: continue
                v = e.dst
                if color.get(v) == 1:
                    cycle.extend(stack[stack.index(v):] + [v]); return True
                if color.get(v, 0) == 0 and dfs(v): return True
            stack.pop(); color[u] = 2; return False
        for i in self.nodes:
            if color.get(i, 0) == 0 and dfs(i): break
        if cycle:
            add("info", "cycle", "存在环路：" + " -> ".join(self.nodes[i].label for i in cycle))
        starts = [i for i in self.nodes if indeg[i] == 0 and outdeg[i] > 0]
        if starts and len(self.nodes) > 1:
            reached, queue = set(starts), list(starts)
            while queue:
                u = queue.pop()
                for e in self.edges:
                    if e.src == u and e.dst not in reached:
                        reached.add(e.dst); queue.append(e.dst)
            for i in self.nodes:
                if i not in reached and not (indeg[i] == 0 and outdeg[i] == 0):
                    add("warn", "unreachable", f"节点「{self.nodes[i].label}」从起点出发不可达", i)
        return issues

    def stats(self):
        return {"title": self.title, "direction": self.direction,
                "nodes": len(self.nodes), "edges": len(self.edges),
                "groups": len(self.groups),
                "shapes": {s: sum(1 for n in self.nodes.values() if n.shape == s)
                           for s in SHAPES if any(n.shape == s for n in self.nodes.values())}}

    def layout(self, direction=None, gap_x=70, gap_y=90, margin=60):
        direction = (direction or self.direction or "TD").upper()
        if direction == "TB": direction = "TD"
        if direction not in DIRECTIONS: raise ValueError(f"direction 只支持 {DIRECTIONS}")
        self.direction = direction
        self.fit_sizes()
        indeg = {i: 0 for i in self.nodes}; children = {i: [] for i in self.nodes}
        parents = {i: [] for i in self.nodes}
        for e in self.edges:
            if e.dst not in children[e.src]:
                children[e.src].append(e.dst); parents[e.dst].append(e.src)
                indeg[e.dst] += 1
        layers, remaining, order = [], dict(indeg), list(self.nodes)
        while remaining:
            layer = [i for i in order if i in remaining and remaining[i] == 0]
            if not layer:
                layers.append([i for i in order if i in remaining]); break
            layers.append(layer)
            for i in layer:
                del remaining[i]
                for c in children[i]:
                    if c in remaining: remaining[c] -= 1
        for _ in range(4):  # 重心法上下扫掠，减少连线交叉
            for li in range(1, len(layers)):
                pos = {nid: i for i, nid in enumerate(layers[li - 1])}
                layers[li] = sorted(layers[li], key=lambda nid, pos=pos:
                    (sum(pos[p] for p in parents[nid] if p in pos) /
                     max(1, sum(1 for p in parents[nid] if p in pos)))
                    if any(p in pos for p in parents[nid]) else 1e9)
            for li in range(len(layers) - 2, -1, -1):
                pos = {nid: i for i, nid in enumerate(layers[li + 1])}
                layers[li] = sorted(layers[li], key=lambda nid, pos=pos:
                    (sum(pos[c] for c in children[nid] if c in pos) /
                     max(1, sum(1 for c in children[nid] if c in pos)))
                    if any(c in pos for c in children[nid]) else 1e9)
        vertical = direction in ("TD", "BT")
        def layer_span(layer):
            sizes = [(self.nodes[i].w if vertical else self.nodes[i].h) for i in layer]
            gap = gap_x if vertical else gap_y
            return sum(sizes) + gap * max(0, len(layer) - 1)
        max_span = max((layer_span(l) for l in layers), default=0)
        primaries, primary = [], margin
        for layer in layers:
            primaries.append(primary)
            thick = max(((self.nodes[i].h if vertical else self.nodes[i].w)
                         for i in layer), default=0)
            primary += thick + (gap_y if vertical else gap_x)
        total_primary = primary - (gap_y if vertical else gap_x)
        for li, layer in enumerate(layers):
            cursor = margin + (max_span - layer_span(layer)) / 2
            p = primaries[li]
            if direction == "BT":
                p = total_primary - (p - margin) - max(self.nodes[i].h for i in layer)
            if direction == "RL":
                p = total_primary - (p - margin) - max(self.nodes[i].w for i in layer)
            for nid in layer:
                n = self.nodes[nid]
                if vertical: n.x, n.y = cursor, p; cursor += n.w + gap_x
                else: n.x, n.y = p, cursor; cursor += n.h + gap_y
        return layers

    def to_dict(self):
        return {"title": self.title, "direction": self.direction, "version": 2,
                "groups": dict(self.groups), "edge_routing": self.edge_routing,
                "nodes": [asdict(n) for n in self.nodes.values()],
                "edges": [asdict(e) for e in self.edges]}
    @classmethod
    def from_dict(cls, d):
        dg = cls(d.get("title", "未命名流程图"), d.get("direction", "TD"))
        dg.groups = dict(d.get("groups") or {})
        dg.edge_routing = d.get("edge_routing", "straight")
        for nd in d.get("nodes", []):
            n = Node(**{k: nd[k] for k in Node.__dataclass_fields__ if k in nd})
            dg.nodes[n.id] = n
            m = re.fullmatch(r"N(\d+)", n.id)
            if m: dg._seq = max(dg._seq, int(m.group(1)))
        for ed in d.get("edges", []):
            if ed.get("src") in dg.nodes and ed.get("dst") in dg.nodes:
                dg.edges.append(Edge(**{k: ed[k] for k in Edge.__dataclass_fields__ if k in ed}))
        return dg
    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
    def clone(self): return Diagram.from_dict(copy.deepcopy(self.to_dict()))

    def to_mermaid(self):
        lines = [f"flowchart {self.direction}"]
        def node_line(n, indent="    "):
            l, r = _SHAPE_TO_MERMAID.get(n.shape, ("[", "]"))
            label = n.label.replace('"', "'").replace("\n", "<br/>")
            return f'{indent}{n.id}{l}"{label}"{r}'
        grouped = {}
        for n in self.nodes.values():
            if n.group: grouped.setdefault(n.group, []).append(n)
            else: lines.append(node_line(n))
        for gid, ns in grouped.items():
            label = str(self.groups.get(gid, gid)).replace('"', "'")
            lines.append(f'    subgraph {gid}["{label}"]')
            lines.extend(node_line(n, "        ") for n in ns)
            lines.append("    end")
        for e in self.edges:
            a = _EDGE_TO_MERMAID.get(e.style, "-->")
            label = e.label.replace("|", "/")
            lines.append(f"    {e.src} {a}|{label}| {e.dst}" if label
                         else f"    {e.src} {a} {e.dst}")
        for n in self.nodes.values():
            if n.fill and n.fill != DEFAULT_FILL:
                lines.append(f"    style {n.id} fill:{n.fill}")
        return "\n".join(lines) + "\n"

    def to_markdown(self):
        return f"# {self.title}\n\n```mermaid\n{self.to_mermaid()}```\n"

    def to_dot(self):
        shape_map = {"rect": "box", "rounded": "box", "diamond": "diamond",
                     "ellipse": "ellipse", "circle": "circle", "stadium": "box",
                     "cylinder": "cylinder", "parallelogram": "parallelogram",
                     "hexagon": "hexagon", "subroutine": "box",
                     "trapezoid": "trapezium", "doublecircle": "doublecircle", "flag": "note"}
        rankdir = {"TD": "TB", "LR": "LR", "BT": "BT", "RL": "RL"}[self.direction]
        out = [f'digraph "{_dot_escape(self.title)}" {{', f'    rankdir={rankdir};',
               '    node [style=filled, fontname="sans-serif"];']
        def node_line(n, indent="    "):
            style = "filled,rounded" if n.shape in ("rounded", "stadium") else "filled"
            return (f'{indent}"{_dot_escape(n.id)}" [label="{_dot_escape(n.label)}", '
                    f'shape={shape_map.get(n.shape, "box")}, style="{style}", '
                    f'fillcolor="{_dot_escape(n.fill)}"];')
        grouped = {}
        for n in self.nodes.values():
            if n.group: grouped.setdefault(n.group, []).append(n)
            else: out.append(node_line(n))
        for gid, ns in grouped.items():
            out.append(f'    subgraph "cluster_{_dot_escape(gid)}" {{')
            out.append(f'        label="{_dot_escape(self.groups.get(gid, gid))}";')
            out.append('        style="rounded,dashed"; color="#94a3b8";')
            out.extend(node_line(n, "        ") for n in ns)
            out.append("    }")
        for e in self.edges:
            if e.style == "invisible":
                out.append(f'    "{_dot_escape(e.src)}" -> "{_dot_escape(e.dst)}" [style=invis];')
                continue
            attrs = []
            if e.label: attrs.append(f'label="{_dot_escape(e.label)}"')
            if e.style in ("line", "dottedline", "thickline"): attrs.append("arrowhead=none")
            elif e.style == "bidir": attrs.append("dir=both")
            elif e.style == "circle": attrs.append("arrowhead=odot")
            elif e.style == "cross": attrs.append("arrowhead=crow")
            if e.style in ("dotted", "dottedline"): attrs.append("style=dotted")
            if e.style in ("thick", "thickline"): attrs.append("penwidth=2.5")
            suffix = f' [{", ".join(attrs)}]' if attrs else ""
            out.append(f'    "{_dot_escape(e.src)}" -> "{_dot_escape(e.dst)}"{suffix};')
        out.append("}")
        return "\n".join(out) + "\n"

    def to_svg(self, padding=40, routing=None):
        routing = routing or self.edge_routing or "straight"
        if routing not in ("straight", "elbow"): raise ValueError("routing 只支持 straight/elbow")
        if not self.nodes:
            return '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="80"></svg>'
        minx = min(n.x for n in self.nodes.values()) - padding
        miny = min(n.y for n in self.nodes.values()) - padding
        maxx = max(n.x + n.w for n in self.nodes.values()) + padding
        maxy = max(n.y + n.h for n in self.nodes.values()) + padding
        W, H = maxx - minx, maxy - miny
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H:.0f}" '
               f'viewBox="{minx:.0f} {miny:.0f} {W:.0f} {H:.0f}">',
               f'<title>{html.escape(self.title)}</title>',
               '<defs>'
               '<marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto-start-reverse">'
               '<path d="M0,0 L8,3 L0,6 Z" fill="#445"/></marker>'
               '<marker id="odot" markerWidth="10" markerHeight="10" refX="5" refY="5" orient="auto">'
               '<circle cx="5" cy="5" r="3.5" fill="white" stroke="#445"/></marker>'
               '<marker id="cross" markerWidth="10" markerHeight="10" refX="5" refY="5" orient="auto">'
               '<path d="M1,1 L9,9 M9,1 L1,9" stroke="#445" stroke-width="1.6"/></marker>'
               '</defs>',
               f'<rect x="{minx:.0f}" y="{miny:.0f}" width="{W:.0f}" height="{H:.0f}" fill="#ffffff"/>']
        for gid, label in self.groups.items():
            ns = [n for n in self.nodes.values() if n.group == gid]
            if not ns: continue
            gx = min(n.x for n in ns) - 22; gy = min(n.y for n in ns) - 34
            gw = max(n.x + n.w for n in ns) - gx + 22
            gh = max(n.y + n.h for n in ns) - gy + 22
            out.append(f'<rect x="{gx:.0f}" y="{gy:.0f}" width="{gw:.0f}" height="{gh:.0f}" '
                       f'rx="12" fill="#f8fafc" stroke="#94a3b8" stroke-dasharray="6,4"/>')
            out.append(f'<text x="{gx + 12:.0f}" y="{gy + 20:.0f}" font-size="13" '
                       f'font-weight="bold" fill="#475569">{html.escape(str(label))}</text>')
        for e in self.edges:
            if e.style == "invisible": continue
            a, b = self.nodes[e.src], self.nodes[e.dst]
            dash = ' stroke-dasharray="5,4"' if e.style in ("dotted", "dottedline") else ""
            width = 3 if e.style in ("thick", "thickline") else 1.6
            marker_end = {"line": "", "dottedline": "", "thickline": "",
                          "circle": ' marker-end="url(#odot)"',
                          "cross": ' marker-end="url(#cross)"'}.get(
                              e.style, ' marker-end="url(#arrow)"')
            marker_start = ' marker-start="url(#arrow)"' if e.style == "bidir" else ""
            if e.src == e.dst:
                cx, cy = a.x + a.w / 2, a.y
                out.append(f'<path d="M{cx - 24:.0f},{cy:.0f} C{cx - 46:.0f},{cy - 52:.0f} '
                           f'{cx + 46:.0f},{cy - 52:.0f} {cx + 24:.0f},{cy:.0f}" fill="none" '
                           f'stroke="#445" stroke-width="{width}"{dash}{marker_end}/>')
                lx, ly = cx, cy - 44
            else:
                pts = _edge_points(a, b, routing, self.direction)
                points = " ".join(f"{x:.0f},{y:.0f}" for x, y in pts)
                out.append(f'<polyline points="{points}" fill="none" stroke="#445" '
                           f'stroke-width="{width}"{dash}{marker_start}{marker_end}/>')
                lx, ly = pts[len(pts) // 2] if len(pts) > 2 else (
                    (pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2)
            if e.label:
                lw = _text_width(e.label, 13) + 10
                out.append(f'<rect x="{lx - lw / 2:.0f}" y="{ly - 11:.0f}" width="{lw:.0f}" '
                           f'height="18" rx="4" fill="#ffffff" opacity="0.92"/>')
                out.append(f'<text x="{lx:.0f}" y="{ly + 3:.0f}" font-size="13" '
                           f'text-anchor="middle" fill="#333">{html.escape(e.label)}</text>')
        for n in self.nodes.values():
            out.append(_svg_shape(n))
            lines = _wrap_label(n.label, n.w - 20)
            start_y = n.y + n.h / 2 - (len(lines) - 1) * 9 + 5
            tspans = "".join(
                f'<tspan x="{n.x + n.w / 2:.0f}" y="{start_y + i * 18:.0f}">{html.escape(l)}</tspan>'
                for i, l in enumerate(lines))
            out.append(f'<text font-size="14" text-anchor="middle" fill="#1a2a3a">{tspans}</text>')
        out.append("</svg>"); return "\n".join(out)
    def save_svg(self, path, routing=None):
        Path(path).write_text(self.to_svg(routing=routing), encoding="utf-8")

def _dot_escape(s): return str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")

def _text_width(text, font=14):
    return sum(font if ord(c) > 0x2E7F else font * 0.55 for c in str(text))

def _wrap_label(label, max_width):
    lines = []
    for part in re.split(r"\n|<br\s*/?>", str(label)):
        if _text_width(part) <= max_width:
            lines.append(part); continue
        cur = ""
        for c in part:
            if cur and _text_width(cur + c) > max_width:
                lines.append(cur); cur = c
            else: cur += c
        if cur: lines.append(cur)
    return lines or [""]

def _clip_to_border(node, tx, ty):
    cx, cy = node.x + node.w / 2, node.y + node.h / 2
    dx, dy = tx - cx, ty - cy
    if dx == 0 and dy == 0: return cx, cy
    scale = min((node.w / 2) / abs(dx) if dx else 1e9,
                (node.h / 2) / abs(dy) if dy else 1e9, 1.0)
    return cx + dx * scale, cy + dy * scale

def _edge_points(a, b, routing, direction):
    ac = (a.x + a.w / 2, a.y + a.h / 2); bc = (b.x + b.w / 2, b.y + b.h / 2)
    if routing == "elbow":
        if direction in ("TD", "BT"):
            mid_y = (ac[1] + bc[1]) / 2
            p1 = (ac[0], a.y + a.h if bc[1] >= ac[1] else a.y)
            p2 = (bc[0], b.y if bc[1] >= ac[1] else b.y + b.h)
            return [p1, (ac[0], mid_y), (bc[0], mid_y), p2]
        mid_x = (ac[0] + bc[0]) / 2
        p1 = (a.x + a.w if bc[0] >= ac[0] else a.x, ac[1])
        p2 = (b.x if bc[0] >= ac[0] else b.x + b.w, bc[1])
        return [p1, (mid_x, ac[1]), (mid_x, bc[1]), p2]
    return [_clip_to_border(a, *bc), _clip_to_border(b, *ac)]

def _svg_shape(n):
    x, y, w, h, f = n.x, n.y, n.w, n.h, html.escape(n.fill)
    s = f'fill="{f}" stroke="#4a7fb5" stroke-width="1.6"'
    if n.shape == "diamond":
        pts = f"{x+w/2:.0f},{y:.0f} {x+w:.0f},{y+h/2:.0f} {x+w/2:.0f},{y+h:.0f} {x:.0f},{y+h/2:.0f}"
        return f'<polygon points="{pts}" {s}/>'
    if n.shape in ("ellipse", "circle"):
        return f'<ellipse cx="{x+w/2:.0f}" cy="{y+h/2:.0f}" rx="{w/2:.0f}" ry="{h/2:.0f}" {s}/>'
    if n.shape == "doublecircle":
        return (f'<ellipse cx="{x+w/2:.0f}" cy="{y+h/2:.0f}" rx="{w/2:.0f}" ry="{h/2:.0f}" {s}/>'
                f'<ellipse cx="{x+w/2:.0f}" cy="{y+h/2:.0f}" rx="{max(w/2-7,4):.0f}" '
                f'ry="{max(h/2-7,4):.0f}" fill="none" stroke="#4a7fb5" stroke-width="1.4"/>')
    if n.shape == "parallelogram":
        pts = f"{x+18:.0f},{y:.0f} {x+w:.0f},{y:.0f} {x+w-18:.0f},{y+h:.0f} {x:.0f},{y+h:.0f}"
        return f'<polygon points="{pts}" {s}/>'
    if n.shape == "trapezoid":
        pts = f"{x+18:.0f},{y:.0f} {x+w-18:.0f},{y:.0f} {x+w:.0f},{y+h:.0f} {x:.0f},{y+h:.0f}"
        return f'<polygon points="{pts}" {s}/>'
    if n.shape == "flag":
        pts = (f"{x:.0f},{y:.0f} {x+w:.0f},{y:.0f} {x+w-16:.0f},{y+h/2:.0f} "
               f"{x+w:.0f},{y+h:.0f} {x:.0f},{y+h:.0f}")
        return f'<polygon points="{pts}" {s}/>'
    if n.shape == "hexagon":
        pts = (f"{x+18:.0f},{y:.0f} {x+w-18:.0f},{y:.0f} {x+w:.0f},{y+h/2:.0f} "
               f"{x+w-18:.0f},{y+h:.0f} {x+18:.0f},{y+h:.0f} {x:.0f},{y+h/2:.0f}")
        return f'<polygon points="{pts}" {s}/>'
    if n.shape == "cylinder":
        return (f'<path d="M{x:.0f},{y+10:.0f} v{h-20:.0f} a{w/2:.0f},10 0 0 0 {w:.0f},0 v{-h+20:.0f}" {s}/>'
                f'<ellipse cx="{x+w/2:.0f}" cy="{y+10:.0f}" rx="{w/2:.0f}" ry="10" {s}/>')
    rx = {"rounded": 14, "stadium": h / 2}.get(n.shape, 2)
    extra = ""
    if n.shape == "subroutine":
        extra = (f'<line x1="{x+10:.0f}" y1="{y:.0f}" x2="{x+10:.0f}" y2="{y+h:.0f}" stroke="#4a7fb5"/>'
                 f'<line x1="{x+w-10:.0f}" y1="{y:.0f}" x2="{x+w-10:.0f}" y2="{y+h:.0f}" stroke="#4a7fb5"/>')
    return f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="{rx:.0f}" {s}/>' + extra

class History:
    """撤销/重做快照栈（学 draw.io/Excalidraw 的 Ctrl+Z/Y）。"""
    def __init__(self, limit=100):
        self._undo, self._redo, self.limit = [], [], limit
    def push(self, diagram):
        self._undo.append(copy.deepcopy(diagram.to_dict()))
        if len(self._undo) > self.limit: self._undo.pop(0)
        self._redo.clear()
    def undo(self, diagram):
        if not self._undo: return None
        self._redo.append(copy.deepcopy(diagram.to_dict()))
        return Diagram.from_dict(self._undo.pop())
    def redo(self, diagram):
        if not self._redo: return None
        self._undo.append(copy.deepcopy(diagram.to_dict()))
        return Diagram.from_dict(self._redo.pop())
    @property
    def can_undo(self): return bool(self._undo)
    @property
    def can_redo(self): return bool(self._redo)

_NODE_RE = re.compile(r'^\s*(?P<id>[A-Za-z0-9_一-鿿]+)\s*(?P<rest>.*)$')
_EDGE_RE = re.compile(
    r'(?P<arrow><-->|o--o|x--x|-{2,}>|-{3,}|-\.->|-\.-|={2,}>|={3,}|--o|--x|~~~|--(?![->]))'
    r'\s*(?:\|(?P<label>[^|]*)\|)?')
_LABELED_RES = [
    (re.compile(r'--\s+(?P<label>.+?)\s+-->'), "-->"),
    (re.compile(r'-\.\s+(?P<label>.+?)\s+\.->'), "-.->"),
    (re.compile(r'==\s+(?P<label>.+?)\s+==>'), "==>"),
    (re.compile(r'---\s+(?P<label>.+?)\s+---'), "---"),
]
_STYLE_MAP = {"-->": "arrow", "---": "line", "-.->": "dotted", "==>": "thick",
              "<-->": "bidir", "-.-": "dottedline", "===": "thickline",
              "--o": "circle", "--x": "cross", "o--o": "circle",
              "x--x": "cross", "~~~": "invisible", "--": "line"}

def _edge_style(arrow):
    if arrow in _STYLE_MAP: return _STYLE_MAP[arrow]
    if arrow.endswith(">") and set(arrow) <= set("-"): return "arrow"
    if set(arrow) <= set("-"): return "line"
    if arrow.endswith(">") and set(arrow) <= set("="): return "thick"
    if set(arrow) <= set("="): return "thickline"
    return "arrow"

def _split_top(text, sep):
    parts, depth, quote, cur = [], 0, False, ""
    for c in text:
        if c == '"': quote = not quote
        if not quote:
            if c in "([{": depth += 1
            elif c in ")]}": depth = max(0, depth - 1)
            elif c == sep and depth == 0:
                parts.append(cur); cur = ""; continue
        cur += c
    parts.append(cur)
    return [p.strip() for p in parts if p.strip()]

def _parse_node_token(token, dg, group="", classes=None):
    token = token.strip()
    cls = ""
    m = re.search(r':::([A-Za-z0-9_-]+)\s*$', token)
    if m: cls, token = m.group(1), token[:m.start()].strip()
    m = _NODE_RE.match(token)
    if not m: return None
    nid, rest = m.group("id"), m.group("rest").strip()
    node = None
    if not rest:
        node = dg.get_or_add(nid, group=group)
    elif rest.startswith("@{"):
        shape_m = re.search(r'shape\s*:\s*([A-Za-z0-9_-]+)', rest)
        label_m = re.search(r'label\s*:\s*"([^"]*)"', rest) or \
            re.search(r"label\s*:\s*'([^']*)'", rest)
        shape = _AT_SHAPE_ALIASES.get(shape_m.group(1), "rect") if shape_m else "rect"
        node = dg.get_or_add(nid, label_m.group(1) if label_m else nid, shape, group=group)
    else:
        for pat, shape in _MERMAID_SHAPES:
            mm = re.fullmatch(pat, rest)
            if mm:
                label = mm.group("t").strip().strip('"').strip("'")
                label = label.replace("<br/>", "\n").replace("<br>", "\n")
                node = dg.get_or_add(nid, label, shape, group=group)
                break
        if node is None: node = dg.get_or_add(nid, group=group)
    if cls and classes and cls in classes: node.fill = classes[cls]
    return node

def parse_mermaid(text):
    """解析 flowchart 子集：TD/LR/BT/RL、13 形状、10 种边、标签、链式、& 多目标、
    subgraph 分组、classDef/class/style 填色、@{shape}。不支持行跳过不崩溃。"""
    dg = Diagram(); classes = {}; group_stack = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("%%") or line.startswith("```"): continue
        if "%%" in line: line = line.split("%%")[0].strip()
        for stmt in _split_top(line, ";"):
            _parse_statement(stmt, dg, classes, group_stack)
    return dg

def _parse_statement(line, dg, classes, group_stack):
    m = re.match(r"(?:flowchart|graph)\s+(TD|TB|LR|BT|RL)\b", line)
    if m:
        dg.direction = "TD" if m.group(1) == "TB" else m.group(1); return
    if re.match(r"(flowchart|graph|direction)\b", line): return
    m = re.match(r'subgraph\s+(?:(?P<id>[A-Za-z0-9_一-鿿]+)\s*(?:\[\s*"?(?P<label>[^"\]]*)"?\s*\])?|"(?P<qlabel>[^"]*)")', line)
    if m:
        gid = m.group("id") or re.sub(r"\W+", "_", m.group("qlabel") or "group")
        dg.groups[gid] = (m.group("label") or m.group("qlabel") or gid).strip()
        group_stack.append(gid); return
    if line == "end":
        if group_stack: group_stack.pop()
        return
    m = re.match(r'classDef\s+([A-Za-z0-9_-]+)\s+(.*)', line)
    if m:
        fill = re.search(r'fill\s*:\s*(#[0-9A-Fa-f]{3,8}|[A-Za-z]+)', m.group(2))
        if fill: classes[m.group(1)] = fill.group(1)
        return
    m = re.match(r'class\s+([A-Za-z0-9_,一-鿿]+)\s+([A-Za-z0-9_-]+)', line)
    if m:
        for nid in m.group(1).split(","):
            if nid in dg.nodes and m.group(2) in classes:
                dg.nodes[nid].fill = classes[m.group(2)]
        return
    m = re.match(r'style\s+([A-Za-z0-9_一-鿿]+)\s+(.*)', line)
    if m:
        fill = re.search(r'fill\s*:\s*(#[0-9A-Fa-f]{3,8}|[A-Za-z]+)', m.group(2))
        if fill and m.group(1) in dg.nodes: dg.nodes[m.group(1)].fill = fill.group(1)
        return
    if line.startswith(("click ", "linkStyle", "accTitle", "accDescr")): return
    for pat, arrow in _LABELED_RES:
        line = pat.sub(lambda mm, a=arrow: f"{a}|{mm.group('label').strip()}|", line)
    parts = _EDGE_RE.split(line)
    group = group_stack[-1] if group_stack else ""
    if len(parts) == 1:
        for tok in _split_top(parts[0], "&"):
            _parse_node_token(tok, dg, group, classes)
        return
    groups = []
    for i in range(0, len(parts), 3):
        nodes = [_parse_node_token(tok, dg, group, classes)
                 for tok in _split_top(parts[i], "&")]
        groups.append([n for n in nodes if n])
    for i in range(len(groups) - 1):
        arrow, label = parts[i * 3 + 1], (parts[i * 3 + 2] or "").strip()
        for a in groups[i]:
            for b in groups[i + 1]:
                dg.add_edge(a.id, b.id, label, _edge_style(arrow))

TEMPLATES = {
    "login": ("用户登录流程", """flowchart TD
    A([开始]) --> B[/输入账号密码/]
    B --> C{校验通过?}
    C -->|是| D[进入主页]
    C -->|否| E{失败次数超限?}
    E -->|是| F[锁定账号并提示]
    E -->|否| B
    D --> G([结束])
    F --> G
"""),
    "approval": ("审批流程", """flowchart TD
    subgraph STAFF["申请人"]
        A([提交申请]) --> B[填写表单]
    end
    subgraph MANAGER["主管"]
        C{主管审批}
    end
    subgraph FINANCE["财务"]
        D{财务复核}
        E[打款]
    end
    B --> C
    C -->|通过| D
    C -->|驳回| F(退回修改)
    F --> B
    D -->|通过| E
    D -->|驳回| F
    E --> G([结束])
"""),
    "order": ("电商下单流程", """flowchart LR
    A([浏览商品]) --> B[加入购物车] --> C{库存充足?}
    C -->|是| D[创建订单] --> E{支付成功?}
    C -->|否| F(提示缺货)
    E -->|是| G[(扣减库存)] --> H[发货] --> I([完成])
    E -->|否| J(取消订单) --> I
    F --> I
"""),
    "cicd": ("CI/CD 流水线", """flowchart LR
    A([提交代码]) --> B[[构建]] --> C{单元测试}
    C -->|通过| D[[打包镜像]] --> E{部署审批}
    C -->|失败| F(通知开发者) --> A
    E -->|批准| G[发布上线] --> H([完成])
    E -->|拒绝| H
"""),
    "bugfix": ("缺陷修复流程", """flowchart TD
    A([发现缺陷]) --> B[复现并定位]
    B --> C{严重程度}
    C -->|高| D[立即热修复]
    C -->|中低| E[排入迭代]
    D --> F[回归测试]
    E --> F
    F --> G{验证通过?}
    G -->|是| H([关闭缺陷])
    G -->|否| B
"""),
}

def make_template(name):
    if name not in TEMPLATES:
        raise ValueError(f"未知模板: {name}，可选 {list(TEMPLATES)}")
    title, text = TEMPLATES[name]
    dg = parse_mermaid(text); dg.title = title; dg.layout()
    return dg

def demo_diagram():
    dg = parse_mermaid("""flowchart TD
    A([开始]) --> B[读取数据]
    B --> C{数据有效?}
    C -->|是| D[处理] --> E[(存入数据库)]
    C -->|否| F(提示错误)
    E --> G([结束])
    F --> G
""")
    dg.title = "演示流程图"; dg.layout(); return dg
