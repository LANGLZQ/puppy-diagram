"""Mermaid 类图（classDiagram）解析 / 规范化回写 / SVG 渲染 / JSON。
纯标准库，自写实现。支持：``class Name`` 声明、``class Name { ... }`` 成员块、
冒号式 ``Name : member`` 逐行加成员、成员可见性（+ 公开 / - 私有 / # 保护 /
~ 包）、有括号为方法（``name(args) 返回类型``）无括号为属性（``类型 名字``，
可带 ``= 默认值``）、尾 ``$`` 静态 / 尾 ``*`` 抽象、泛型 ``List~T~``（显示为
List<T>，类名也可带 ``~T~``）、annotation（块内 ``<<interface>>``、
``class Shape <<interface>>``、``<<interface>> Shape``、冒号式均可）、八种关系
双向写法（<|-- 继承 / *-- 组合 / o-- 聚合 / --> 关联 / -- 实线连接 /
..> 依赖 / <|.. 实现 / .. 虚线连接，及 --|>、--*、--o、<--、<..、..|>
等反向）、两端基数引号 ``Order "1" *-- "many" LineItem : contains``、
关系标签、direction TB/BT/LR/RL、%% 注释保留、类在关系中首次出现自动建类、
后声明补成员不挪顺序。未知语句 / 非法箭头 / 块未闭合等报错带行号，不静默吞。
namespace / note / classDef 等长尾语法不支持，遇到会报错指行。"""
from __future__ import annotations
import html, json, math, re
from dataclasses import dataclass, field
from pathlib import Path
from .core import _text_width, _wrap_label
from .er import _split_comment, _split_statements

DIRECTIONS = ("TB", "BT", "LR", "RL")
VISIBILITIES = ("+", "-", "#", "~")
# 箭头 -> (关系种类, 标记所在端)；标记端 = 三角/菱形/箭头所在的那一端
ARROWS = {
    "<|--": ("inheritance", "src"),   # 三角指父类（左端为父类）
    "--|>": ("inheritance", "dst"),
    "*--": ("composition", "src"),    # 实心菱形在整体端
    "--*": ("composition", "dst"),
    "o--": ("aggregation", "src"),    # 空心菱形在整体端
    "--o": ("aggregation", "dst"),
    "-->": ("association", "dst"),
    "<--": ("association", "src"),
    "--": ("solid_link", ""),
    "..>": ("dependency", "dst"),
    "<..": ("dependency", "src"),
    "<|..": ("realization", "src"),   # 三角指接口，虚线
    "..|>": ("realization", "dst"),
    "..": ("dashed_link", ""),
}
ARROW_OF = {(kind, side): arrow for arrow, (kind, side) in ARROWS.items()}
KIND_LABELS = {"inheritance": "继承", "composition": "组合",
               "aggregation": "聚合", "association": "关联",
               "solid_link": "实线连接", "dependency": "依赖",
               "realization": "实现", "dashed_link": "虚线连接"}
DASHED_KINDS = ("dependency", "realization", "dashed_link")
_ID = r"[A-Za-z0-9_一-鿿]+(?:~[^~\s]+~)?"   # 类名可带泛型 List~T~
_CLASS_RE = re.compile(
    rf"^class\s+(?P<id>{_ID})(?:\s*<<(?P<ann>[^<>]+)>>)?\s*(?P<brace>\{{.*)?$")
_ANN_ONLY_RE = re.compile(rf"^<<(?P<ann>[^<>]+)>>\s+(?P<id>{_ID})$")
_DIR_RE = re.compile(r"^direction\s+(\S+)\s*$")
_ARROW_ALT = r"<\|--|\.\.\|>|--\|>|\*--|--\*|o--|--o|-->|<--|\.\.>|<\.\.|<\|\.\.|--|\.\."
_REL_RE = re.compile(
    rf"^(?P<src>{_ID})(?:\s+\"(?P<src_card>[^\"]*)\")?\s*"
    rf"(?P<arrow>{_ARROW_ALT})\s*"
    rf"(?:\"(?P<dst_card>[^\"]*)\"\s+)?(?P<dst>{_ID})"
    rf"(?:\s*:\s*(?P<label>.*))?$")
_COLON_RE = re.compile(rf"^(?P<id>{_ID})\s*:\s*(?P<member>.+)$")
_ANN_RE = re.compile(r"^<<(?P<ann>[^<>]+)>>$")
_MEMBER_NAME_RE = re.compile(r"^[A-Za-z_一-鿿][A-Za-z0-9_一-鿿]*(?:~[^~\s]+~)?$")
_ATTR_RE = re.compile(
    r"^(?:(?P<type>.+?)\s+)?(?P<name>[A-Za-z_一-鿿][A-Za-z0-9_一-鿿]*)$")


class ClassError(ValueError):
    """类图解析错误，带行号。"""
    def __init__(self, line_no, message):
        self.line_no = line_no
        super().__init__(f"第{line_no}行：{message}")


def _display(text):
    """泛型 ~T~ 显示为 <T>（Mermaid 的画法）。"""
    return re.sub(r"~([^~]+)~", r"<\1>", str(text))


@dataclass
class Member:
    name: str
    kind: str = "attribute"        # attribute | method
    type: str = ""                 # 属性类型 / 方法返回类型
    visibility: str = ""           # + - # ~ 或 ""
    args: str = ""                 # 方法参数（括号内原文）
    default: str = ""              # 属性默认值（= 之后）
    static: bool = False           # 尾 $
    abstract: bool = False         # 尾 *

    def to_mermaid(self):
        if self.kind == "method":
            s = f"{self.visibility}{self.name}({self.args})"
            if self.type:
                s += f" {self.type}"
        else:
            s = self.visibility + (f"{self.type} " if self.type else "") \
                + self.name
            if self.default:
                s += f" = {self.default}"
        if self.static:
            s += "$"
        if self.abstract:
            s += "*"
        return s

    def display(self):
        return _display(self.to_mermaid())

    def to_dict(self):
        return {"name": self.name, "kind": self.kind, "type": self.type,
                "visibility": self.visibility, "args": self.args,
                "default": self.default, "static": self.static,
                "abstract": self.abstract}


@dataclass
class ClassInfo:
    id: str
    annotation: str = ""           # interface/abstract/enumeration/…
    members: list = field(default_factory=list)   # Member 列表
    comments: list = field(default_factory=list)  # 块内 %% 注释

    @property
    def display_name(self):
        return _display(self.id)

    @property
    def attributes(self):
        return [m for m in self.members if m.kind == "attribute"]

    @property
    def methods(self):
        return [m for m in self.members if m.kind == "method"]

    def to_dict(self):
        return {"id": self.id, "annotation": self.annotation,
                "members": [m.to_dict() for m in self.members],
                "comments": list(self.comments)}


@dataclass
class ClassRelationship:
    src: str
    dst: str
    kind: str                      # inheritance/composition/…
    marker_side: str = ""          # src/dst/""（三角/菱形/箭头所在端）
    src_card: str = ""             # 左端基数（引号内文字）
    dst_card: str = ""
    label: str = ""

    @property
    def arrow(self):
        return ARROW_OF[(self.kind, self.marker_side)]

    @property
    def dashed(self):
        return self.kind in DASHED_KINDS

    @property
    def parent(self):
        """继承：三角所在端为父类。"""
        return self.src if self.marker_side == "src" else self.dst

    @property
    def child(self):
        return self.dst if self.marker_side == "src" else self.src

    def to_dict(self):
        return {"src": self.src, "dst": self.dst, "kind": self.kind,
                "marker_side": self.marker_side, "src_card": self.src_card,
                "dst_card": self.dst_card, "label": self.label}


@dataclass
class ClassDiagram:
    classes: dict = field(default_factory=dict)   # id -> ClassInfo，有序
    relationships: list = field(default_factory=list)
    direction: str = ""                           # ""=未声明
    items: list = field(default_factory=list)     # 语句顺序（注释/类/关系）

    def ensure_class(self, cid):
        c = self.classes.get(cid)
        if c is None:
            c = ClassInfo(cid)
            self.classes[cid] = c
        return c

    @property
    def member_count(self):
        return sum(len(c.members) for c in self.classes.values())

    @property
    def annotation_count(self):
        return sum(1 for c in self.classes.values() if c.annotation)

    def set_annotation(self, cls, annotation, line_no):
        annotation = annotation.strip()
        if not annotation:
            raise ClassError(line_no, f"类 {cls.id} 的 annotation 为空（<<>>）")
        if cls.annotation and cls.annotation != annotation:
            raise ClassError(line_no, f"类 {cls.id} 已有 annotation "
                                      f"<<{cls.annotation}>>，不能再设 "
                                      f"<<{annotation}>>")
        cls.annotation = annotation

    # ---------- 校验 ----------
    def validate(self):
        issues = []
        if not self.classes:
            issues.append({"level": "warn", "message": "类图没有任何类"})
        connected = set()
        for r in self.relationships:
            connected.update((r.src, r.dst))
        seen_rel = set()
        for r in self.relationships:
            key = (r.src, r.dst, r.kind, r.marker_side,
                   r.src_card, r.dst_card, r.label)
            if key in seen_rel:
                issues.append({"level": "warn",
                               "message": f"关系 {r.src} {r.arrow} {r.dst}"
                                          f"（{KIND_LABELS[r.kind]}）重复出现"})
            seen_rel.add(key)
            if r.kind == "inheritance" and r.src == r.dst:
                issues.append({"level": "warn",
                               "message": f"类「{r.src}」自继承"
                                          f"（{r.src} {r.arrow} {r.dst}）"})
        for c in self.classes.values():
            if c.id not in connected:
                issues.append({"level": "warn",
                               "message": f"类「{c.display_name}」是孤立类"
                                          f"（不参与任何关系）"})
            if not c.members:
                issues.append({"level": "warn",
                               "message": f"类「{c.display_name}」是空类"
                                          f"（没有任何成员）"})
            seen, dup = set(), []
            for m in c.members:
                key = (m.kind, m.name, m.args if m.kind == "method" else "")
                if key in seen and key not in dup:
                    dup.append(key)
                seen.add(key)
            for kind, name, args in dup:
                shown = f"{name}({args})" if kind == "method" else name
                issues.append({"level": "warn",
                               "message": f"类「{c.display_name}」成员 {shown} "
                                          f"重复定义"})
        # 继承环：child -> parent 有向图找环（自继承已单独报，不再重复）
        parents = {}
        for r in self.relationships:
            if r.kind == "inheritance" and r.src != r.dst:
                parents.setdefault(r.child, []).append(r.parent)
        reported = set()
        state, stack = {}, []

        def dfs(node):
            state[node] = 1
            stack.append(node)
            for nxt in parents.get(node, []):
                if state.get(nxt) == 1:
                    cycle = stack[stack.index(nxt):]
                    pivot = cycle.index(min(cycle))
                    canon = tuple(cycle[pivot:] + cycle[:pivot])
                    if canon not in reported:
                        reported.add(canon)
                        path = " -> ".join(cycle + [cycle[0]])
                        issues.append({"level": "warn",
                                       "message": f"继承成环：{path}"
                                                  f"（箭头指向父类）"})
                elif state.get(nxt, 0) == 0:
                    dfs(nxt)
            stack.pop()
            state[node] = 2

        for cid in self.classes:
            if state.get(cid, 0) == 0:
                dfs(cid)
        return issues

    # ---------- Mermaid 规范化回写 ----------
    def _class_lines(self, c):
        if not c.members and not c.annotation and not c.comments:
            return [f"    class {c.id}"]
        lines = [f"    class {c.id} {{"]
        if c.annotation:
            lines.append(f"        <<{c.annotation}>>")
        for m in c.members:
            lines.append(f"        {m.to_mermaid()}")
        for comment in c.comments:
            lines.append("        %%" + (f" {comment}" if comment else ""))
        lines.append("    }")
        return lines

    def _relationship_line(self, r):
        s = f"    {r.src}"
        if r.src_card:
            s += f' "{r.src_card}"'
        s += f" {r.arrow}"
        if r.dst_card:
            s += f' "{r.dst_card}"'
        s += f" {r.dst}"
        if r.label:
            s += f" : {r.label}"
        return s

    def to_mermaid(self):
        lines = ["classDiagram"]
        if self.direction:
            lines.append(f"    direction {self.direction}")
        emitted, rel_done = set(), set()
        for item in self.items:
            t = item.get("type")
            if t == "comment":
                lines.append("    %%" + (f" {item['text']}" if item["text"] else ""))
            elif t == "class" and item["id"] in self.classes \
                    and item["id"] not in emitted:
                lines += self._class_lines(self.classes[item["id"]])
                emitted.add(item["id"])
            elif t == "relationship" and item["index"] not in rel_done \
                    and 0 <= item["index"] < len(self.relationships):
                lines.append(self._relationship_line(
                    self.relationships[item["index"]]))
                rel_done.add(item["index"])
        connected = set()
        for r in self.relationships:
            connected.update((r.src, r.dst))
        for c in self.classes.values():
            # 关系行本身能声明类；带成员/annotation/注释或孤立的类必须补声明，
            # 否则往返会丢
            if c.id not in emitted and (c.members or c.annotation
                                        or c.comments or c.id not in connected):
                lines += self._class_lines(c)
                emitted.add(c.id)
        for i, r in enumerate(self.relationships):
            if i not in rel_done:
                lines.append(self._relationship_line(r))
        return "\n".join(lines) + "\n"

    def to_markdown(self):
        return f"# 类图\n\n```mermaid\n{self.to_mermaid()}```\n"

    # ---------- JSON ----------
    def to_dict(self):
        return {"kind": "class", "version": 1, "direction": self.direction,
                "classes": [c.to_dict() for c in self.classes.values()],
                "relationships": [r.to_dict() for r in self.relationships],
                "items": [dict(i) for i in self.items]}

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict) or d.get("kind") != "class":
            raise ValueError("不是类图 JSON（缺少 kind=class）")
        direction = d.get("direction", "") or ""
        if direction and direction not in DIRECTIONS:
            raise ValueError(f"未知类图方向: {direction}（可选 TB/BT/LR/RL）")
        dg = cls(direction=direction)
        for cd in d.get("classes", []):
            cid = str(cd.get("id", ""))
            if not cid:
                raise ValueError("类图 JSON 类缺少 id")
            if cid in dg.classes:
                raise ValueError(f"类图 JSON 类 id 重复: {cid}")
            c = dg.ensure_class(cid)
            c.annotation = str(cd.get("annotation", "") or "")
            for md in cd.get("members", []):
                name = str(md.get("name", ""))
                kind = str(md.get("kind", "attribute"))
                visibility = str(md.get("visibility", "") or "")
                if not name:
                    raise ValueError(f"类 {cid} 的成员缺少 name")
                if kind not in ("attribute", "method"):
                    raise ValueError(f"类 {cid} 成员 {name} 种类非法: {kind}"
                                     f"（只允许 attribute/method）")
                if visibility and visibility not in VISIBILITIES:
                    raise ValueError(f"类 {cid} 成员 {name} 可见性非法: "
                                     f"{visibility}（只允许 + - # ~）")
                c.members.append(Member(
                    name, kind, str(md.get("type", "") or ""), visibility,
                    str(md.get("args", "") or ""),
                    str(md.get("default", "") or ""),
                    bool(md.get("static", False)),
                    bool(md.get("abstract", False))))
            c.comments = [str(x) for x in cd.get("comments", [])]
        for rd in d.get("relationships", []):
            src, dst = rd.get("src"), rd.get("dst")
            for end in (src, dst):
                if end not in dg.classes:
                    raise ValueError(f"关系引用了未声明类: {end}")
            kind = rd.get("kind")
            side = rd.get("marker_side", "") or ""
            if (kind, side) not in ARROW_OF:
                raise ValueError(f"非法关系种类/标记端: {kind}/{side}"
                                 f"（种类可选 {'/'.join(KIND_LABELS)}）")
            dg.relationships.append(ClassRelationship(
                src, dst, kind, side,
                str(rd.get("src_card", "") or ""),
                str(rd.get("dst_card", "") or ""),
                str(rd.get("label", "") or "")))
        items = d.get("items")
        if items is None:
            dg.items = ([{"type": "class", "id": c.id}
                         for c in dg.classes.values()]
                        + [{"type": "relationship", "index": i}
                           for i in range(len(dg.relationships))])
        else:
            for item in items:
                t = item.get("type")
                if t == "comment":
                    dg.items.append({"type": "comment",
                                     "text": str(item.get("text", ""))})
                elif t == "class":
                    if item.get("id") not in dg.classes:
                        raise ValueError(f"items 引用了未声明类: {item.get('id')}")
                    dg.items.append({"type": "class", "id": item["id"]})
                elif t == "relationship":
                    idx = item.get("index")
                    if not isinstance(idx, int) \
                            or not 0 <= idx < len(dg.relationships):
                        raise ValueError(f"items 关系下标越界: {idx}")
                    dg.items.append({"type": "relationship", "index": idx})
                else:
                    raise ValueError(f"未知类图 items 类型: {t}")
        return dg

    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False,
                                          indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    # ---------- SVG ----------
    def to_svg(self):
        esc = html.escape
        classes = list(self.classes.values())
        if not classes:
            return ('<svg xmlns="http://www.w3.org/2000/svg" width="240" height="80">'
                    '<rect width="240" height="80" fill="#ffffff"/>'
                    '<text x="120" y="45" font-size="14" text-anchor="middle" '
                    'fill="#666">（空类图）</text></svg>')
        # 类框三段：类名(+annotation) / 属性区 / 方法区（长行折行）
        boxes = {}
        for c in classes:
            attr_rows = [(m, _wrap_label(m.display(), 380))
                         for m in c.attributes]
            meth_rows = [(m, _wrap_label(m.display(), 380))
                         for m in c.methods]
            ann_text = f"<<{c.annotation}>>" if c.annotation else ""
            content_w = max(
                [_text_width(c.display_name, 15), _text_width(ann_text, 12)]
                + [_text_width(l, 13)
                   for _, ls in attr_rows + meth_rows for l in ls]
                + [120])
            w = min(max(content_w + 28, 180), 430)
            header_h = 46 if ann_text else 34
            attr_h = max(sum(len(ls) * 19 + 5 for _, ls in attr_rows), 22)
            meth_h = max(sum(len(ls) * 19 + 5 for _, ls in meth_rows), 22)
            boxes[c.id] = {"c": c, "ann": ann_text, "attr_rows": attr_rows,
                           "meth_rows": meth_rows, "w": w, "header_h": header_h,
                           "attr_h": attr_h, "meth_h": meth_h,
                           "h": header_h + attr_h + meth_h + 6}
        # 网格排布：LR/RL 横向多列，TB/BT 纵向多行，BT/RL 逆序（不智能避线）
        n = len(classes)
        if self.direction in ("LR", "RL"):
            cols = min(n, max(1, math.ceil(math.sqrt(n * 1.8))))
        else:
            cols = min(n, max(1, math.ceil(math.sqrt(n / 1.8))))
        order = classes[::-1] if self.direction in ("BT", "RL") else classes
        col_w = [0.0] * cols
        for i, c in enumerate(order):
            col_w[i % cols] = max(col_w[i % cols], boxes[c.id]["w"])
        row_h = []
        for i, c in enumerate(order):
            r = i // cols
            while len(row_h) <= r:
                row_h.append(0.0)
            row_h[r] = max(row_h[r], boxes[c.id]["h"])
        gap_x, gap_y, margin = 120, 88, 36
        col_x, cursor = [], margin
        for w in col_w:
            col_x.append(cursor)
            cursor += w + gap_x
        row_y, cursor = [], margin
        for h in row_h:
            row_y.append(cursor)
            cursor += h + gap_y
        for i, c in enumerate(order):
            b = boxes[c.id]
            b["x"] = col_x[i % cols] + (col_w[i % cols] - b["w"]) / 2
            b["y"] = row_y[i // cols]
            b["cx"], b["cy"] = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
        W = margin * 2 + sum(col_w) + gap_x * (cols - 1)
        H = margin * 2 + sum(row_h) + gap_y * (len(row_h) - 1)
        if any(r.src == r.dst for r in self.relationships):
            W += 100

        def clip(b, tx, ty):
            dx, dy = tx - b["cx"], ty - b["cy"]
            if dx == 0 and dy == 0:
                return b["cx"], b["cy"]
            scale = min((b["w"] / 2) / abs(dx) if dx else 1e9,
                        (b["h"] / 2) / abs(dy) if dy else 1e9)
            return b["cx"] + dx * scale, b["cy"] + dy * scale

        def marker(kind, px, py, ux, uy):
            """在端点 (px,py) 画标记，(ux,uy) 为从该端指向另一端的单位向量。
            三角/菱形/箭头的尖都贴端点、身子朝另一端伸展。"""
            qx, qy = -uy, ux  # 垂直方向
            if kind in ("inheritance", "realization"):
                bx, by = px + ux * 18, py + uy * 18
                pts = (f"{px:.0f},{py:.0f} {bx + qx * 9:.0f},{by + qy * 9:.0f} "
                       f"{bx - qx * 9:.0f},{by - qy * 9:.0f}")
                return (f'<polygon class="marker marker-triangle" '
                        f'data-kind="{kind}" points="{pts}" fill="#ffffff" '
                        f'stroke="#334155" stroke-width="1.7"/>')
            if kind in ("composition", "aggregation"):
                cx, cy = px + ux * 11, py + uy * 11
                fx, fy = px + ux * 22, py + uy * 22
                pts = (f"{px:.0f},{py:.0f} {cx + qx * 7:.0f},{cy + qy * 7:.0f} "
                       f"{fx:.0f},{fy:.0f} {cx - qx * 7:.0f},{cy - qy * 7:.0f}")
                fill = "#334155" if kind == "composition" else "#ffffff"
                return (f'<polygon class="marker marker-diamond" '
                        f'data-kind="{kind}" points="{pts}" fill="{fill}" '
                        f'stroke="#334155" stroke-width="1.7"/>')
            if kind in ("association", "dependency"):
                bx, by = px + ux * 13, py + uy * 13
                pts = (f"{px:.0f},{py:.0f} {bx + qx * 5.5:.0f},{by + qy * 5.5:.0f} "
                       f"{bx - qx * 5.5:.0f},{by - qy * 5.5:.0f}")
                return (f'<polygon class="marker marker-arrow" '
                        f'data-kind="{kind}" points="{pts}" fill="#334155"/>')
            return ""

        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" '
               f'height="{H:.0f}" viewBox="0 0 {W:.0f} {H:.0f}">',
               '<title>小狗类图</title>',
               f'<rect width="{W:.0f}" height="{H:.0f}" fill="#ffffff"/>']
        # 关系线（先画，类框盖住线头，标记画在线上）
        for r in self.relationships:
            a, b = boxes[r.src], boxes[r.dst]
            dash = ' stroke-dasharray="7,5"' if r.dashed else ''
            if r.src == r.dst:
                x0, y0 = a["x"] + a["w"], a["cy"] - 16
                x1, y1 = a["x"] + a["w"], a["cy"] + 16
                out.append(
                    f'<path class="relationship" data-kind="{r.kind}" '
                    f'data-src="{esc(r.src, quote=True)}" '
                    f'data-dst="{esc(r.dst, quote=True)}" '
                    f'd="M{x0:.0f},{y0:.0f} h56 v{y1 - y0:.0f} h-56" fill="none" '
                    f'stroke="#334155" stroke-width="1.7"{dash}/>')
                if r.marker_side:
                    out.append(marker(r.kind, x1, y1, 1.0, 0.0))
                lx, ly, anchor = x0 + 64, a["cy"], "start"
                card = [(r.src_card, x0 + 30, y0 - 8, "src"),
                        (r.dst_card, x0 + 30, y1 + 20, "dst")]
            else:
                x0, y0 = clip(a, b["cx"], b["cy"])
                x1, y1 = clip(b, a["cx"], a["cy"])
                out.append(
                    f'<line class="relationship" data-kind="{r.kind}" '
                    f'data-src="{esc(r.src, quote=True)}" '
                    f'data-dst="{esc(r.dst, quote=True)}" '
                    f'x1="{x0:.0f}" y1="{y0:.0f}" x2="{x1:.0f}" y2="{y1:.0f}" '
                    f'stroke="#334155" stroke-width="1.7"{dash}/>')
                dx, dy = x1 - x0, y1 - y0
                length = math.hypot(dx, dy) or 1.0
                ux, uy = dx / length, dy / length
                px, py = -uy, ux
                if r.marker_side == "src":
                    out.append(marker(r.kind, x0, y0, ux, uy))
                elif r.marker_side == "dst":
                    out.append(marker(r.kind, x1, y1, -ux, -uy))
                lx, ly, anchor = (x0 + x1) / 2, (y0 + y1) / 2, "middle"
                card = [(r.src_card, x0 + ux * 30 + px * 15,
                         y0 + uy * 30 + py * 15, "src"),
                        (r.dst_card, x1 - ux * 30 + px * 15,
                         y1 - uy * 30 + py * 15, "dst")]
            for text, tx, ty, side in card:
                if not text:
                    continue
                tw = _text_width(text, 12) + 8
                out.append(
                    f'<rect x="{tx - tw / 2:.0f}" y="{ty - 12:.0f}" '
                    f'width="{tw:.0f}" height="16" fill="#ffffff" opacity="0.92"/>'
                    f'<text class="cardinality" data-side="{side}" x="{tx:.0f}" '
                    f'y="{ty:.0f}" font-size="12" font-weight="bold" '
                    f'text-anchor="middle" fill="#7c2d12">{esc(text)}</text>')
            if r.label:
                lw = _text_width(r.label, 13) + 10
                lx_text = lx if anchor == "middle" else lx + lw / 2
                out.append(
                    f'<rect x="{lx_text - lw / 2:.0f}" y="{ly - 21:.0f}" '
                    f'width="{lw:.0f}" height="17" fill="#ffffff" opacity="0.92"/>'
                    f'<text class="relationship-label" x="{lx_text:.0f}" '
                    f'y="{ly - 8:.0f}" font-size="13" text-anchor="middle" '
                    f'fill="#1a2a3a">{esc(r.label)}</text>')
        # 类框三段
        for c in classes:
            b = boxes[c.id]
            out.append(
                f'<g class="class" data-id="{esc(c.id, quote=True)}">'
                f'<rect x="{b["x"]:.0f}" y="{b["y"]:.0f}" width="{b["w"]:.0f}" '
                f'height="{b["h"]:.0f}" rx="4" fill="#ffffff" stroke="#4a7fb5" '
                f'stroke-width="1.7"/>'
                f'<rect x="{b["x"]:.0f}" y="{b["y"]:.0f}" width="{b["w"]:.0f}" '
                f'height="{b["header_h"]}" rx="4" fill="#e8f2ff"/>')
            if b["ann"]:
                out.append(
                    f'<text class="annotation" x="{b["cx"]:.0f}" '
                    f'y="{b["y"] + 17:.0f}" font-size="12" font-style="italic" '
                    f'text-anchor="middle" fill="#475569">{esc(b["ann"])}</text>')
            out.append(
                f'<text class="class-title" x="{b["cx"]:.0f}" '
                f'y="{b["y"] + b["header_h"] - 11:.0f}" font-size="15" '
                f'font-weight="bold" text-anchor="middle" fill="#1a2a3a">'
                f'{esc(c.display_name)}</text>')
            ry = b["y"] + b["header_h"]
            for section, rows, sec_h in (
                    ("attributes", b["attr_rows"], b["attr_h"]),
                    ("methods", b["meth_rows"], b["meth_h"])):
                out.append(
                    f'<line class="section-divider" data-section="{section}" '
                    f'x1="{b["x"]:.0f}" y1="{ry:.0f}" '
                    f'x2="{b["x"] + b["w"]:.0f}" y2="{ry:.0f}" '
                    f'stroke="#4a7fb5" stroke-width="1.4"/>')
                sy = ry
                for member, lines in rows:
                    style = (' text-decoration="underline"'
                             if member.static else '') + \
                            (' font-style="italic"' if member.abstract else '')
                    for li, line in enumerate(lines):
                        out.append(
                            f'<text class="member" data-kind="{member.kind}" '
                            f'data-name="{esc(member.name, quote=True)}" '
                            f'x="{b["x"] + 12:.0f}" '
                            f'y="{sy + 17 + li * 19:.0f}" font-size="13" '
                            f'fill="#1a2a3a"{style}>{esc(line)}</text>')
                    sy += len(lines) * 19 + 5
                ry += sec_h
            out.append('</g>')
        out.append("</svg>")
        return "\n".join(out)

    def save_svg(self, path):
        Path(path).write_text(self.to_svg(), encoding="utf-8")


def is_class_text(text):
    """首个有效行是否为 classDiagram（跳过空行/注释/代码围栏）。"""
    for raw in str(text).splitlines():
        line = raw.strip()
        if not line or line.startswith("%%") or line.startswith("```"):
            continue
        return line == "classDiagram" or line.startswith("classDiagram ")
    return False


def _check_type(type_text, line_no, cls_id):
    if re.search(r"[+<>(){}:;$*]", type_text) or type_text.count("~") % 2:
        raise ClassError(line_no, f"类 {cls_id} 成员类型「{type_text}」不合法"
                                  f"（泛型用 ~T~ 写法如 List~T~；静态 $/抽象 * "
                                  f"写在成员行尾，如 +String owner$）")


def _parse_member(dg, cls, text, line_no):
    """解析一行成员（块内或冒号式），annotation 行也走这里。"""
    text = text.strip()
    if (m := _ANN_RE.match(text)):
        dg.set_annotation(cls, m.group("ann"), line_no)
        return
    if text.startswith("<<"):
        raise ClassError(line_no, f"类 {cls.id} annotation 写法不合法「{text}」"
                                  f"（应为 <<interface>> 这类）")
    visibility = ""
    if text and text[0] in VISIBILITIES:
        visibility, text = text[0], text[1:].lstrip()
    if not text:
        raise ClassError(line_no, f"类 {cls.id} 成员为空（只有可见性符号）")
    static = abstract = False
    if text.endswith("$"):
        static, text = True, text[:-1].rstrip()
    elif text.endswith("*"):
        abstract, text = True, text[:-1].rstrip()
    if not text:
        raise ClassError(line_no, f"类 {cls.id} 成员为空（只有 $/* 标记）")
    if "(" in text:  # 有括号 = 方法
        name, _, rest = text.partition("(")
        name = name.strip()
        if ")" not in rest:
            raise ClassError(line_no, f"类 {cls.id} 方法「{text}」括号未闭合")
        args, _, ret = rest.rpartition(")")
        ret = ret.strip()
        if not _MEMBER_NAME_RE.match(name):
            raise ClassError(line_no, f"类 {cls.id} 方法名「{name}」不合法")
        if ret:
            _check_type(ret, line_no, cls.id)
        cls.members.append(Member(name, "method", ret, visibility,
                                  args.strip(), "", static, abstract))
        return
    default = ""
    if "=" in text:
        left, _, default = text.partition("=")
        text, default = left.strip(), default.strip()
        if not default:
            raise ClassError(line_no, f"类 {cls.id} 属性默认值为空「{text} =」")
    m = _ATTR_RE.match(text)
    if not m:
        raise ClassError(line_no, f"类 {cls.id} 成员无法识别「{text}」"
                                  f"（属性应为 类型 名字，方法应为 名字(参数) 返回类型）")
    type_text = (m.group("type") or "").strip()
    if type_text:
        _check_type(type_text, line_no, cls.id)
    cls.members.append(Member(m.group("name"), "attribute", type_text,
                              visibility, "", default, static, abstract))


def parse_class(text):
    dg = ClassDiagram()
    header = False
    block = None  # (ClassInfo, 起始行号)，成员块内

    def add_comment(comment):
        if block is not None:
            block[0].comments.append(comment)
        else:
            dg.items.append({"type": "comment", "text": comment})

    for line_no, raw in enumerate(str(text).splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("```"):
            continue
        body, trailing = _split_comment(line)
        if not body:
            add_comment(trailing or "")
            continue
        for stmt in _split_statements(body):
            if block is not None:
                cls = block[0]
                if stmt == "}":
                    block = None
                elif stmt.endswith("}"):
                    inner = stmt[:-1].strip()
                    if inner:
                        _parse_member(dg, cls, inner, line_no)
                    block = None
                else:
                    _parse_member(dg, cls, stmt, line_no)
                continue
            if not header:
                if stmt != "classDiagram":
                    raise ClassError(line_no, f"类图首行须为 classDiagram，"
                                              f"实际是「{stmt}」")
                header = True
                continue
            if stmt == "classDiagram":
                raise ClassError(line_no, "classDiagram 头重复出现")
            if (m := _DIR_RE.match(stmt)):
                if m.group(1) not in DIRECTIONS:
                    raise ClassError(line_no, f"类图 direction 只能是 TB/BT/LR/RL，"
                                              f"实际是「{m.group(1)}」")
                dg.direction = m.group(1)
                continue
            if (m := _CLASS_RE.match(stmt)):
                cls = dg.ensure_class(m.group("id"))
                dg.items.append({"type": "class", "id": cls.id})
                if m.group("ann"):
                    dg.set_annotation(cls, m.group("ann"), line_no)
                brace = m.group("brace")
                if brace is not None:
                    rest = brace[1:].strip()
                    if rest.endswith("}"):
                        inner = rest[:-1].strip()
                        if inner:
                            _parse_member(dg, cls, inner, line_no)
                    elif rest:
                        block = (cls, line_no)
                        _parse_member(dg, cls, rest, line_no)
                    else:
                        block = (cls, line_no)
                continue
            if (m := _ANN_ONLY_RE.match(stmt)):
                cls = dg.ensure_class(m.group("id"))
                dg.items.append({"type": "class", "id": cls.id})
                dg.set_annotation(cls, m.group("ann"), line_no)
                continue
            if (m := _REL_RE.match(stmt)):
                for side in ("src_card", "dst_card"):
                    if m.group(side) is not None and not m.group(side).strip():
                        raise ClassError(line_no, "关系基数引号不能为空 \"\"")
                src = dg.ensure_class(m.group("src"))
                dst = dg.ensure_class(m.group("dst"))
                kind, marker_side = ARROWS[m.group("arrow")]
                dg.relationships.append(ClassRelationship(
                    src.id, dst.id, kind, marker_side,
                    (m.group("src_card") or "").strip(),
                    (m.group("dst_card") or "").strip(),
                    (m.group("label") or "").strip()))
                dg.items.append({"type": "relationship",
                                 "index": len(dg.relationships) - 1})
                continue
            if (m := _COLON_RE.match(stmt)):
                cls = dg.ensure_class(m.group("id"))
                dg.items.append({"type": "class", "id": cls.id})
                _parse_member(dg, cls, m.group("member"), line_no)
                continue
            if re.match(r"^(namespace|note|classDef|cssClass|link|click|style)\b",
                        stmt):
                raise ClassError(line_no, f"类图暂不支持该语句「{stmt}」"
                                          f"（namespace/note/classDef 等长尾语法未实现）")
            if stmt.startswith("class"):
                raise ClassError(line_no, f"class 声明格式不合法「{stmt}」"
                                          f"（应为 class 名字、class 名字 {{ … }} "
                                          f"或 class 名字 <<annotation>>）")
            if stmt.startswith("<<"):
                raise ClassError(line_no, f"annotation 写法不合法「{stmt}」"
                                          f"（应为 <<interface>> 名字 或写在类块内）")
            if "--" in stmt or ".." in stmt or "<|" in stmt or "|>" in stmt:
                raise ClassError(
                    line_no, f"关系箭头/格式非法「{stmt}」（八种关系：<|-- 继承、"
                             f"*-- 组合、o-- 聚合、--> 关联、-- 实线连接、"
                             f"..> 依赖、<|.. 实现、.. 虚线连接，均可反向写；"
                             f"基数用引号写在类名与箭头之间）")
            raise ClassError(line_no, f"无法识别的类图语句「{stmt}」")
        if trailing is not None:
            add_comment(trailing)
    if not header:
        raise ClassError(1, "缺少 classDiagram 头（空文件或只有注释）")
    if block is not None:
        raise ClassError(block[1], f"类 {block[0].id} 的成员块未闭合（缺少 }}）")
    return dg
