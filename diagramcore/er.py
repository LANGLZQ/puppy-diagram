"""Mermaid ER 图（erDiagram）解析 / 规范化回写 / SVG 渲染 / JSON。
纯标准库，自写实现。支持：实体关系行 ``USER ||--o{ POST : writes``、两端
crow's foot 基数标记（外侧最大值、内侧最小值，左右镜像）、``--`` identifying
实线 / ``..`` non-identifying 虚线、属性块 ``ENTITY { type name PK/FK/UK
"comment" }``（type 可含 ``()``/``[]`` 如 varchar(255)/string[]，多键逗号
分隔）、实体别名 ``ENTITY["显示名"]``、direction TB/BT/LR/RL、%% 注释、
标签含空格需引号、空标签 ``""``。未知语句 / 非法基数 / 属性块未闭合 /
非法键等报错带行号，不静默吞。"""
from __future__ import annotations
import html, json, math, re
from dataclasses import dataclass, field
from pathlib import Path
from .core import _text_width, _wrap_label

DIRECTIONS = ("TB", "BT", "LR", "RL")
KEYS = ("PK", "FK", "UK")
# 左端标记（外侧在左）：|o 零或一、|| 恰一、}o 零或多、}| 一或多
LEFT_CARDINALITY = {"|o": "0..1", "||": "1", "}o": "0..*", "}|": "1..*"}
# 右端镜像：o| 零或一、|| 恰一、o{ 零或多、|{ 一或多
RIGHT_CARDINALITY = {"o|": "0..1", "||": "1", "o{": "0..*", "|{": "1..*"}
_ID = r"[A-Za-z0-9_一-鿿]+(?:-[A-Za-z0-9_一-鿿]+)*"  # 含 LINE-ITEM 式连字符名
_ENTITY = rf"(?P<{{p}}id>{_ID})(?:\[\s*(?:\"(?P<{{p}}alias_q>(?:\\.|[^\"\\])*)\"|(?P<{{p}}alias>[^\[\]]+?))\s*\])?"
_REL_RE = re.compile(
    "^" + _ENTITY.format(p="s") +
    r"\s*(?P<left>\|\||\|o|\}o|\}\|)\s*(?P<line>--|\.\.)\s*"
    r"(?P<right>\|\||o\||o\{|\|\{)\s*" +
    _ENTITY.format(p="d") +
    r"\s*:\s*(?P<label>\"(?:\\.|[^\"\\])*\"|\S+)\s*$")
_ENTITY_ONLY_RE = re.compile("^" + _ENTITY.format(p="e") + r"\s*$")
_BLOCK_OPEN_RE = re.compile("^" + _ENTITY.format(p="e") + r"\s*\{(?P<rest>.*)$")
_DIR_RE = re.compile(r"^direction\s+(\S+)\s*$")
_ATTR_RE = re.compile(
    r"^(?P<type>[A-Za-z][A-Za-z0-9_]*(?:\(\s*\d+(?:\s*,\s*\d+)?\s*\))?(?:\[\])?)"
    rf"\s+(?P<name>{_ID})"
    r"(?:\s+(?P<keys>[A-Za-z]+(?:\s*,\s*[A-Za-z]+)*))?"
    r"(?:\s+\"(?P<comment>(?:\\.|[^\"\\])*)\")?\s*$")


class ErError(ValueError):
    """ER 图解析错误，带行号。"""
    def __init__(self, line_no, message):
        self.line_no = line_no
        super().__init__(f"第{line_no}行：{message}")


def _unquote(text):
    return text.replace('\\"', '"').replace("\\\\", "\\")


def _quote(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


@dataclass
class Attribute:
    type: str
    name: str
    keys: list = field(default_factory=list)   # PK/FK/UK 子集
    comment: str = ""

    def to_dict(self):
        return {"type": self.type, "name": self.name,
                "keys": list(self.keys), "comment": self.comment}


@dataclass
class Entity:
    id: str
    label: str = ""
    attributes: list = field(default_factory=list)  # Attribute 列表
    comments: list = field(default_factory=list)    # 属性块内 %% 注释

    def __post_init__(self):
        if not self.label:
            self.label = self.id

    @property
    def has_pk(self):
        return any("PK" in a.keys for a in self.attributes)

    def to_dict(self):
        return {"id": self.id, "label": self.label,
                "attributes": [a.to_dict() for a in self.attributes],
                "comments": list(self.comments)}


@dataclass
class Relationship:
    src: str
    dst: str
    left: str          # 左端基数标记，如 ||
    right: str         # 右端基数标记，如 o{
    identifying: bool = True   # True=-- 实线，False=.. 虚线
    label: str = ""

    @property
    def left_range(self):
        return LEFT_CARDINALITY[self.left]

    @property
    def right_range(self):
        return RIGHT_CARDINALITY[self.right]

    def to_dict(self):
        return {"src": self.src, "dst": self.dst, "left": self.left,
                "right": self.right, "identifying": self.identifying,
                "label": self.label}


@dataclass
class ErDiagram:
    entities: dict = field(default_factory=dict)   # id -> Entity，有序
    relationships: list = field(default_factory=list)
    direction: str = ""                            # ""=未声明
    items: list = field(default_factory=list)      # 语句顺序（注释/实体/关系）

    # ---------- 基础 ----------
    def ensure_entity(self, eid, label=None):
        e = self.entities.get(eid)
        if e is None:
            e = Entity(eid, label or eid)
            self.entities[eid] = e
        elif label:  # 后声明只补别名，顺序按首次出现不变
            e.label = label
        return e

    @property
    def attribute_count(self):
        return sum(len(e.attributes) for e in self.entities.values())

    def validate(self):
        """只做能真判定的检查。FK 只标了键、没写指向哪张表，erDiagram
        语法本身判定不了 FK 目标是否存在，明示为 info 不假装查过。"""
        issues = []
        if not self.entities:
            issues.append({"level": "warn", "message": "ER 图没有任何实体"})
        connected = set()
        for r in self.relationships:
            connected.update((r.src, r.dst))
        seen_rel = set()
        for r in self.relationships:
            key = (r.src, r.dst, r.left, r.right, r.identifying, r.label)
            if key in seen_rel:
                issues.append({"level": "warn",
                               "message": f"关系 {r.src} 与 {r.dst}（{r.label}）"
                                          f"重复出现"})
            seen_rel.add(key)
        has_fk = False
        for e in self.entities.values():
            if not e.has_pk:
                why = "没有任何属性" if not e.attributes else "属性里没有 PK"
                issues.append({"level": "warn",
                               "message": f"实体「{e.label}」无主键（{why}）"})
            if e.id not in connected:
                issues.append({"level": "warn",
                               "message": f"实体「{e.label}」是孤立实体"
                                          f"（不参与任何关系）"})
            names = [a.name for a in e.attributes]
            for name in sorted({n for n in names if names.count(n) > 1}):
                issues.append({"level": "warn",
                               "message": f"实体「{e.label}」属性 {name} 重复定义"})
            if any("FK" in a.keys for a in e.attributes):
                has_fk = True
        if has_fk:
            issues.append({"level": "info",
                           "message": "FK 只标记了键、未写指向哪张表，"
                                      "erDiagram 语法无法判定 FK 指向的实体"
                                      "是否存在，此项未做检查"})
        return issues

    # ---------- Mermaid 规范化回写 ----------
    def _entity_lines(self, e):
        head = e.id + (f"[{_quote(e.label)}]" if e.label != e.id else "")
        if not e.attributes and not e.comments:
            return [f"    {head}"]
        lines = [f"    {head} {{"]
        for a in e.attributes:
            s = f"        {a.type} {a.name}"
            if a.keys:
                s += " " + ", ".join(a.keys)
            if a.comment:
                s += f" {_quote(a.comment)}"
            lines.append(s)
        for c in e.comments:
            lines.append("        %%" + (f" {c}" if c else ""))
        lines.append("    }")
        return lines

    def _relationship_line(self, r):
        label = r.label
        shown = _quote(label) if (not label or re.search(r"\s", label)) else label
        line = "--" if r.identifying else ".."
        return f"    {r.src} {r.left}{line}{r.right} {r.dst} : {shown}"

    def to_mermaid(self):
        lines = ["erDiagram"]
        if self.direction:
            lines.append(f"    direction {self.direction}")
        emitted, rel_done = set(), set()
        for item in self.items:
            t = item.get("type")
            if t == "comment":
                lines.append("    %%" + (f" {item['text']}" if item["text"] else ""))
            elif t == "entity" and item["id"] in self.entities \
                    and item["id"] not in emitted:
                lines += self._entity_lines(self.entities[item["id"]])
                emitted.add(item["id"])
            elif t == "relationship" and item["index"] not in rel_done \
                    and 0 <= item["index"] < len(self.relationships):
                lines.append(self._relationship_line(
                    self.relationships[item["index"]]))
                rel_done.add(item["index"])
        connected = set()
        for r in self.relationships:
            connected.update((r.src, r.dst))
        for e in self.entities.values():
            # 关系行本身能声明实体；带别名/属性/注释或孤立的实体必须补声明，
            # 否则往返会丢
            if e.id not in emitted and (e.label != e.id or e.attributes
                                        or e.comments or e.id not in connected):
                lines += self._entity_lines(e)
                emitted.add(e.id)
        for i, r in enumerate(self.relationships):
            if i not in rel_done:
                lines.append(self._relationship_line(r))
        return "\n".join(lines) + "\n"

    def to_markdown(self):
        return f"# ER 图\n\n```mermaid\n{self.to_mermaid()}```\n"

    # ---------- JSON ----------
    def to_dict(self):
        return {"kind": "er", "version": 1, "direction": self.direction,
                "entities": [e.to_dict() for e in self.entities.values()],
                "relationships": [r.to_dict() for r in self.relationships],
                "items": [dict(i) for i in self.items]}

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict) or d.get("kind") != "er":
            raise ValueError("不是 ER 图 JSON（缺少 kind=er）")
        direction = d.get("direction", "") or ""
        if direction and direction not in DIRECTIONS:
            raise ValueError(f"未知 ER 图方向: {direction}（可选 TB/BT/LR/RL）")
        er = cls(direction=direction)
        for ed in d.get("entities", []):
            eid = str(ed.get("id", ""))
            if not eid:
                raise ValueError("ER 图 JSON 实体缺少 id")
            if eid in er.entities:
                raise ValueError(f"ER 图 JSON 实体 id 重复: {eid}")
            e = er.ensure_entity(eid, ed.get("label") or None)
            for ad in ed.get("attributes", []):
                atype, aname = str(ad.get("type", "")), str(ad.get("name", ""))
                if not atype or not aname:
                    raise ValueError(f"实体 {eid} 的属性缺少 type/name")
                keys = list(ad.get("keys", []))
                bad = [k for k in keys if k not in KEYS]
                if bad:
                    raise ValueError(f"实体 {eid} 属性 {aname} 有非法键: "
                                     f"{', '.join(bad)}（只允许 PK/FK/UK）")
                e.attributes.append(Attribute(atype, aname, keys,
                                              str(ad.get("comment", ""))))
            e.comments = [str(c) for c in ed.get("comments", [])]
        for rd in d.get("relationships", []):
            src, dst = rd.get("src"), rd.get("dst")
            for end in (src, dst):
                if end not in er.entities:
                    raise ValueError(f"关系引用了未声明实体: {end}")
            if rd.get("left") not in LEFT_CARDINALITY:
                raise ValueError(f"非法左端基数标记: {rd.get('left')}"
                                 f"（可选 |o/||/}}o/}}|）")
            if rd.get("right") not in RIGHT_CARDINALITY:
                raise ValueError(f"非法右端基数标记: {rd.get('right')}"
                                 f"（可选 o|/||/o{{/|{{）")
            er.relationships.append(Relationship(
                src, dst, rd["left"], rd["right"],
                bool(rd.get("identifying", True)), str(rd.get("label", ""))))
        items = d.get("items")
        if items is None:
            er.items = ([{"type": "entity", "id": e.id}
                         for e in er.entities.values()]
                        + [{"type": "relationship", "index": i}
                           for i in range(len(er.relationships))])
        else:
            for item in items:
                t = item.get("type")
                if t == "comment":
                    er.items.append({"type": "comment",
                                     "text": str(item.get("text", ""))})
                elif t == "entity":
                    if item.get("id") not in er.entities:
                        raise ValueError(f"items 引用了未声明实体: {item.get('id')}")
                    er.items.append({"type": "entity", "id": item["id"]})
                elif t == "relationship":
                    idx = item.get("index")
                    if not isinstance(idx, int) \
                            or not 0 <= idx < len(er.relationships):
                        raise ValueError(f"items 关系下标越界: {idx}")
                    er.items.append({"type": "relationship", "index": idx})
                else:
                    raise ValueError(f"未知 ER 图 items 类型: {t}")
        return er

    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False,
                                          indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    # ---------- SVG ----------
    def to_svg(self):
        esc = html.escape
        entities = list(self.entities.values())
        if not entities:
            return ('<svg xmlns="http://www.w3.org/2000/svg" width="240" height="80">'
                    '<rect width="240" height="80" fill="#ffffff"/>'
                    '<text x="120" y="45" font-size="14" text-anchor="middle" '
                    'fill="#666">（空 ER 图）</text></svg>')
        # 盒子尺寸：标题 + 属性行（长行折行）
        boxes = {}
        for e in entities:
            title = e.label if e.label == e.id else f"{e.label}（{e.id}）"
            rows = []
            for a in e.attributes:
                text = f"{a.type} {a.name}"
                if a.keys:
                    text += "  " + ", ".join(a.keys)
                if a.comment:
                    text += f"  {a.comment}"
                rows.append((a, _wrap_label(text, 380)))
            content_w = max([_text_width(title, 15)]
                            + [_text_width(l, 13) for _, ls in rows for l in ls]
                            + [120])
            w = min(max(content_w + 28, 180), 430)
            header_h = 34
            body_h = sum(len(ls) * 19 + 5 for _, ls in rows) or 24
            boxes[e.id] = {"e": e, "title": title, "rows": rows, "w": w,
                           "h": header_h + body_h + 8, "header_h": header_h}
        # 网格排布：LR/RL 横向多列，TB/BT 纵向多行，BT/RL 逆序
        n = len(entities)
        if self.direction in ("LR", "RL"):
            cols = min(n, max(1, math.ceil(math.sqrt(n * 1.8))))
        else:
            cols = min(n, max(1, math.ceil(math.sqrt(n / 1.8))))
        order = entities[::-1] if self.direction in ("BT", "RL") else entities
        col_w = [0.0] * cols
        for i, e in enumerate(order):
            col_w[i % cols] = max(col_w[i % cols], boxes[e.id]["w"])
        row_h = []
        for i, e in enumerate(order):
            r = i // cols
            while len(row_h) <= r:
                row_h.append(0.0)
            row_h[r] = max(row_h[r], boxes[e.id]["h"])
        gap_x, gap_y, margin = 110, 84, 36
        col_x, cursor = [], margin
        for w in col_w:
            col_x.append(cursor)
            cursor += w + gap_x
        row_y, cursor = [], margin
        for h in row_h:
            row_y.append(cursor)
            cursor += h + gap_y
        for i, e in enumerate(order):
            b = boxes[e.id]
            b["x"] = col_x[i % cols] + (col_w[i % cols] - b["w"]) / 2
            b["y"] = row_y[i // cols]
            b["cx"], b["cy"] = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
        W = margin * 2 + sum(col_w) + gap_x * (cols - 1)
        H = margin * 2 + sum(row_h) + gap_y * (len(row_h) - 1)
        # 自环/标签可能溢出右侧，预留
        if any(r.src == r.dst for r in self.relationships):
            W += 90

        def clip(b, tx, ty):
            dx, dy = tx - b["cx"], ty - b["cy"]
            if dx == 0 and dy == 0:
                return b["cx"], b["cy"]
            scale = min((b["w"] / 2) / abs(dx) if dx else 1e9,
                        (b["h"] / 2) / abs(dy) if dy else 1e9)
            return b["cx"] + dx * scale, b["cy"] + dy * scale

        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" '
               f'height="{H:.0f}" viewBox="0 0 {W:.0f} {H:.0f}">',
               '<title>小狗 ER 图</title>',
               f'<rect width="{W:.0f}" height="{H:.0f}" fill="#ffffff"/>']
        # 关系线（先画，实体框盖住线头）
        for r in self.relationships:
            a, b = boxes[r.src], boxes[r.dst]
            dash = '' if r.identifying else ' stroke-dasharray="7,5"'
            kind = "identifying" if r.identifying else "non-identifying"
            if r.src == r.dst:
                x0, y0 = a["x"] + a["w"], a["cy"] - 16
                x1, y1 = a["x"] + a["w"], a["cy"] + 16
                out.append(
                    f'<path class="relationship" data-kind="{kind}" '
                    f'data-src="{esc(r.src, quote=True)}" '
                    f'data-dst="{esc(r.dst, quote=True)}" '
                    f'd="M{x0:.0f},{y0:.0f} h56 v{y1 - y0:.0f} h-56" fill="none" '
                    f'stroke="#334155" stroke-width="1.7"{dash}/>')
                lx, ly = x0 + 62, a["cy"]
                card = [(f"{r.left} {r.left_range}", x0 + 30, y0 - 8, "left"),
                        (f"{r.right} {r.right_range}", x0 + 30, y1 + 18, "right")]
                anchor = "start"
            else:
                x0, y0 = clip(a, b["cx"], b["cy"])
                x1, y1 = clip(b, a["cx"], a["cy"])
                out.append(
                    f'<line class="relationship" data-kind="{kind}" '
                    f'data-src="{esc(r.src, quote=True)}" '
                    f'data-dst="{esc(r.dst, quote=True)}" '
                    f'x1="{x0:.0f}" y1="{y0:.0f}" x2="{x1:.0f}" y2="{y1:.0f}" '
                    f'stroke="#334155" stroke-width="1.7"{dash}/>')
                dx, dy = x1 - x0, y1 - y0
                length = math.hypot(dx, dy) or 1.0
                ux, uy = dx / length, dy / length
                px, py = -uy, ux  # 垂直方向，基数标注偏到一侧
                lx, ly = (x0 + x1) / 2, (y0 + y1) / 2
                card = [(f"{r.left} {r.left_range}",
                         x0 + ux * 26 + px * 14, y0 + uy * 26 + py * 14, "left"),
                        (f"{r.right} {r.right_range}",
                         x1 - ux * 26 + px * 14, y1 - uy * 26 + py * 14, "right")]
                anchor = "middle"
            for text, tx, ty, side in card:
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
        # 实体框 + 属性行
        for e in entities:
            b = boxes[e.id]
            out.append(
                f'<g class="entity" data-id="{esc(e.id, quote=True)}">'
                f'<rect x="{b["x"]:.0f}" y="{b["y"]:.0f}" width="{b["w"]:.0f}" '
                f'height="{b["h"]:.0f}" rx="4" fill="#ffffff" stroke="#4a7fb5" '
                f'stroke-width="1.7"/>'
                f'<rect x="{b["x"]:.0f}" y="{b["y"]:.0f}" width="{b["w"]:.0f}" '
                f'height="{b["header_h"]}" rx="4" fill="#e8f2ff"/>'
                f'<line x1="{b["x"]:.0f}" y1="{b["y"] + b["header_h"]:.0f}" '
                f'x2="{b["x"] + b["w"]:.0f}" y2="{b["y"] + b["header_h"]:.0f}" '
                f'stroke="#4a7fb5" stroke-width="1.4"/>'
                f'<text class="entity-title" x="{b["cx"]:.0f}" '
                f'y="{b["y"] + 22:.0f}" font-size="15" font-weight="bold" '
                f'text-anchor="middle" fill="#1a2a3a">{esc(b["title"])}</text>')
            ry = b["y"] + b["header_h"]
            if not b["rows"]:
                out.append(f'<text x="{b["cx"]:.0f}" y="{ry + 17:.0f}" '
                           f'font-size="12" text-anchor="middle" fill="#94a3b8">'
                           f'（无属性）</text>')
            for idx, (attr, lines) in enumerate(b["rows"]):
                rh = len(lines) * 19 + 5
                if idx % 2:
                    out.append(f'<rect x="{b["x"] + 1:.0f}" y="{ry:.0f}" '
                               f'width="{b["w"] - 2:.0f}" height="{rh:.0f}" '
                               f'fill="#f8fafc"/>')
                keys = ", ".join(attr.keys)
                for li, line in enumerate(lines):
                    out.append(
                        f'<text class="attribute" '
                        f'data-name="{esc(attr.name, quote=True)}" '
                        f'x="{b["x"] + 12:.0f}" y="{ry + 17 + li * 19:.0f}" '
                        f'font-size="13" fill="#1a2a3a">{esc(line)}</text>')
                if keys:
                    out.append(
                        f'<text class="attribute-keys" '
                        f'data-name="{esc(attr.name, quote=True)}" '
                        f'x="{b["x"] + b["w"] - 10:.0f}" y="{ry + 17:.0f}" '
                        f'font-size="12" font-weight="bold" text-anchor="end" '
                        f'fill="#b45309">{esc(keys)}</text>')
                ry += rh
            out.append('</g>')
        out.append("</svg>")
        return "\n".join(out)

    def save_svg(self, path):
        Path(path).write_text(self.to_svg(), encoding="utf-8")


def is_er_text(text):
    """首个有效行是否为 erDiagram（跳过空行/注释/代码围栏）。"""
    for raw in str(text).splitlines():
        line = raw.strip()
        if not line or line.startswith("%%") or line.startswith("```"):
            continue
        return line == "erDiagram" or line.startswith("erDiagram ")
    return False


def _split_comment(line):
    """拆出行尾 %% 注释（引号内的 %% 不算），返回 (正文, 注释或 None)。"""
    in_quote = False
    i = 0
    while i < len(line) - 1:
        c = line[i]
        if c == '"' and (i == 0 or line[i - 1] != "\\"):
            in_quote = not in_quote
        elif not in_quote and line[i:i + 2] == "%%" \
                and (i == 0 or line[i - 1] in " \t;"):
            return line[:i].rstrip(), line[i + 2:].strip()
        i += 1
    return line, None


def _split_statements(line):
    """按引号外的分号拆多语句。"""
    parts, cur, in_quote = [], "", False
    for i, c in enumerate(line):
        if c == '"' and (i == 0 or line[i - 1] != "\\"):
            in_quote = not in_quote
        if c == ";" and not in_quote:
            parts.append(cur)
            cur = ""
        else:
            cur += c
    parts.append(cur)
    return [p.strip() for p in parts if p.strip()]


def _alias_of(m, prefix):
    quoted = m.group(prefix + "alias_q")
    if quoted is not None:
        return _unquote(quoted).strip()
    plain = m.group(prefix + "alias")
    return plain.strip() if plain else None


def _parse_attribute(er, entity, stmt, line_no):
    m = _ATTR_RE.match(stmt)
    if not m:
        raise ErError(line_no, f"实体 {entity.id} 属性行无法识别「{stmt}」"
                               f"（应为 type name [PK/FK/UK] [\"注释\"]）")
    keys = []
    if m.group("keys"):
        for k in (x.strip().upper() for x in m.group("keys").split(",")):
            if k not in KEYS:
                raise ErError(line_no, f"实体 {entity.id} 属性 {m.group('name')} "
                                       f"有非法键 {k}（只允许 PK/FK/UK）")
            if k in keys:
                raise ErError(line_no, f"实体 {entity.id} 属性 {m.group('name')} "
                                       f"键 {k} 重复")
            keys.append(k)
    entity.attributes.append(Attribute(
        m.group("type").replace(" ", ""), m.group("name"), keys,
        _unquote(m.group("comment")) if m.group("comment") else ""))


def parse_er(text):
    er = ErDiagram()
    header = False
    block = None  # (Entity, 起始行号)，属性块内

    def add_comment(comment):
        if block is not None:
            block[0].comments.append(comment)
        else:
            er.items.append({"type": "comment", "text": comment})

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
                entity = block[0]
                if stmt == "}":
                    block = None
                elif stmt.endswith("}") and not stmt.endswith('"}'):
                    inner = stmt[:-1].strip()
                    if inner:
                        _parse_attribute(er, entity, inner, line_no)
                    block = None
                else:
                    _parse_attribute(er, entity, stmt, line_no)
                continue
            if not header:
                if stmt != "erDiagram":
                    raise ErError(line_no, f"ER 图首行须为 erDiagram，"
                                           f"实际是「{stmt}」")
                header = True
                continue
            if stmt == "erDiagram":
                raise ErError(line_no, "erDiagram 头重复出现")
            if (m := _DIR_RE.match(stmt)):
                if m.group(1) not in DIRECTIONS:
                    raise ErError(line_no, f"ER 图 direction 只能是 TB/BT/LR/RL，"
                                           f"实际是「{m.group(1)}」")
                er.direction = m.group(1)
                continue
            if (m := _REL_RE.match(stmt)):
                src = er.ensure_entity(m.group("sid"), _alias_of(m, "s"))
                dst = er.ensure_entity(m.group("did"), _alias_of(m, "d"))
                raw_label = m.group("label")
                label = _unquote(raw_label[1:-1]) \
                    if raw_label.startswith('"') else raw_label
                er.relationships.append(Relationship(
                    src.id, dst.id, m.group("left"), m.group("right"),
                    m.group("line") == "--", label))
                er.items.append({"type": "relationship",
                                 "index": len(er.relationships) - 1})
                continue
            if (m := _BLOCK_OPEN_RE.match(stmt)):
                entity = er.ensure_entity(m.group("eid"), _alias_of(m, "e"))
                er.items.append({"type": "entity", "id": entity.id})
                rest = m.group("rest").strip()
                if rest.endswith("}") and not rest.endswith('"}'):
                    inner = rest[:-1].strip()
                    for part in _split_statements(inner):
                        _parse_attribute(er, entity, part, line_no)
                elif rest:
                    block = (entity, line_no)
                    _parse_attribute(er, entity, rest, line_no)
                else:
                    block = (entity, line_no)
                continue
            if (m := _ENTITY_ONLY_RE.match(stmt)):
                entity = er.ensure_entity(m.group("eid"), _alias_of(m, "e"))
                er.items.append({"type": "entity", "id": entity.id})
                continue
            if "--" in stmt or ".." in stmt or re.search(r"\|\||\|o|o\||\}o|o\{", stmt):
                raise ErError(
                    line_no, f"关系行基数/格式非法「{stmt}」（应为 "
                             f"实体 左基数--右基数 实体 : 标签，左基数 |o/||/}}o/}}|，"
                             f"右基数 o|/||/o{{/|{{，虚线用 ..，标签含空格需引号）")
            raise ErError(line_no, f"无法识别的 ER 图语句「{stmt}」")
        if trailing is not None:
            add_comment(trailing)
    if not header:
        raise ErError(1, "缺少 erDiagram 头（空文件或只有注释）")
    if block is not None:
        raise ErError(block[1], f"实体 {block[0].id} 的属性块未闭合（缺少 }}）")
    return er
