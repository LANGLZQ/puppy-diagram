"""Mermaid 时序图（sequenceDiagram）解析 / 规范化回写 / SVG 渲染 / JSON。
纯标准库，自写实现。支持：participant/actor 别名与顺序、box 分组参与者
（box [颜色] 标签 … end，顶层、内只能声明 participant/actor、成员须首次声明）、
8 种消息箭头、自消息、activate/deactivate 与箭头后 +/-、
Note left/right/over（含 over A,B）、
loop/alt/else/opt/par/and/critical/option/break 嵌套块、
rect [颜色] [标签] … end 高亮区（可与块互相嵌套、rect 可套 rect）、
autonumber（含起始/步长）、%% 注释保留。
未知语句 / 缺 end / 分隔词无匹配块 / box 内放消息等报错带行号，不静默吞。"""
from __future__ import annotations
import html, json, re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from .core import _text_width, _wrap_label

ARROWS = ("->>", "-->>", "->", "-->", "-x", "--x", "-)", "--)")
DASHED_ARROWS = ("-->>", "-->", "--x", "--)")
BLOCK_KINDS = ("loop", "alt", "opt", "par", "critical", "break", "rect")
# box/rect 颜色：rgb()/rgba()/#hex/常用命名色；标签以命名色开头会被认作颜色
NAMED_COLORS = frozenset(
    "red orange yellow green blue purple pink brown gray grey black white "
    "aqua cyan magenta lime navy teal olive maroon silver gold coral salmon "
    "khaki lavender beige ivory turquoise violet indigo crimson tomato "
    "skyblue lightblue lightgreen lightyellow lightpink lightgray lightgrey "
    "darkblue darkgreen darkred darkgray darkgrey hotpink deeppink "
    "mediumblue royalblue steelblue seagreen forestgreen goldenrod orchid "
    "plum slateblue slategray tan wheat snow mintcream aliceblue".split())
BOX_DEFAULT_COLOR = "#e0f2fe"
RECT_DEFAULT_COLOR = "rgb(191, 223, 255)"
DIVIDER_FOR = {"else": "alt", "and": "par", "option": "critical"}
_ID = r"[A-Za-z0-9_一-鿿]+"
_MSG_RE = re.compile(
    rf"^(?P<src>{_ID})\s*(?P<arrow>-->>|->>|--x|-x|--\)|-\)|-->|->)"
    rf"\s*(?P<act>[+-])?\s*(?P<dst>{_ID})\s*(?::[ ]?(?P<label>.*))?$")
_NOTE_RE = re.compile(
    rf"^[Nn]ote\s+(?P<pos>left of|right of|over)\s+(?P<a>{_ID})"
    rf"(?:\s*,\s*(?P<b>{_ID}))?\s*:[ ]?(?P<text>.*)$")
_PART_RE = re.compile(rf"^(participant|actor)\s+({_ID})(?:\s+as\s+(.+))?$")
_ACT_RE = re.compile(rf"^(activate|deactivate)\s+({_ID})$")
_BLOCK_RE = re.compile(r"^(loop|alt|opt|par|critical|break)(?:\s+(.*))?$")
_DIV_RE = re.compile(r"^(else|and|option)(?:\s+(.*))?$")
_AUTO_RE = re.compile(r"^autonumber(?:\s+(\d+)(?:\s+(\d+))?)?$")
_BOX_RE = re.compile(r"^box(?:\s+(.*))?$")
_RECT_RE = re.compile(r"^rect(?:\s+(.*))?$")
_RGB_RE = re.compile(r"^(rgba?)\(([^)]*)\)\s*(.*)$")


def _parse_color_prefix(rest, line_no):
    """box/rect 头：拆出可选颜色前缀，余下为标签。返回 (color, label)。"""
    rest = (rest or "").strip()
    if not rest:
        return "", ""
    if rest.lower().startswith(("rgb(", "rgba(")):
        m = _RGB_RE.match(rest)
        if not m:
            raise SequenceError(line_no, f"颜色写法不合法「{rest}」，"
                                         "应为 rgb(r, g, b) 或 rgba(r, g, b, a)")
        fn, body, label = m.group(1).lower(), m.group(2), m.group(3).strip()
        parts = [p.strip() for p in body.split(",")]
        want = 4 if fn == "rgba" else 3
        if len(parts) != want:
            raise SequenceError(line_no, f"{fn} 需要 {want} 个分量，"
                                         f"实际 {len(parts)} 个「{rest}」")
        try:
            rgb = [int(p) for p in parts[:3]]
            alpha = float(parts[3]) if fn == "rgba" else None
        except ValueError:
            raise SequenceError(line_no, f"颜色分量须为数字「{rest}」")
        if any(not 0 <= v <= 255 for v in rgb):
            raise SequenceError(line_no, f"rgb 分量须在 0-255「{rest}」")
        if alpha is not None and not 0 <= alpha <= 1:
            raise SequenceError(line_no, f"rgba 透明度须在 0-1「{rest}」")
        color = f"rgb({rgb[0]}, {rgb[1]}, {rgb[2]})" if fn == "rgb" else \
            f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, {alpha:g})"
        return color, _clean(label)
    if rest.startswith("#"):
        m = re.match(r"^#([0-9a-fA-F]+)(?:\s+(.*))?$", rest)
        if not m or len(m.group(1)) not in (3, 6, 8):
            raise SequenceError(line_no, f"十六进制颜色须为 #rgb/#rrggbb/"
                                         f"#rrggbbaa「{rest}」")
        return "#" + m.group(1).lower(), _clean(m.group(2) or "")
    first, _, tail = rest.partition(" ")
    if first.lower() in NAMED_COLORS:
        return first.lower(), _clean(tail.strip())
    return "", _clean(rest)


def _valid_color(color):
    if not color:
        return True
    try:
        parsed, label = _parse_color_prefix(str(color), 0)
    except SequenceError:
        return False
    return bool(parsed) and not label


class SequenceError(ValueError):
    """时序图解析错误，带行号。"""
    def __init__(self, line_no, message):
        self.line_no = line_no
        super().__init__(f"第{line_no}行：{message}")


def _clean(text):
    return str(text).strip().replace("<br/>", "\n").replace("<br>", "\n")


def _mermaid_text(text):
    return str(text).replace("\n", "<br/>")


@dataclass
class Participant:
    id: str
    label: str = ""
    kind: str = "participant"  # participant | actor

    def __post_init__(self):
        if not self.label:
            self.label = self.id


@dataclass
class SequenceDiagram:
    participants: dict = field(default_factory=dict)  # id -> Participant，有序
    events: list = field(default_factory=list)        # dict 列表，见 parse_sequence
    # box 分组：[{label, color, members:[参与者id], position:空组锚点}]，
    # 成员在 participants 中连续（解析与 JSON 回读都校验）
    boxes: list = field(default_factory=list)

    # ---------- 基础 ----------
    def ensure_participant(self, pid, label=None, kind=None):
        p = self.participants.get(pid)
        if p is None:
            p = Participant(pid, label or pid, kind or "participant")
            self.participants[pid] = p
        else:  # 后声明只更新别名/类型，顺序按首次出现不变
            if label:
                p.label = label
            if kind:
                p.kind = kind
        return p

    @property
    def messages(self):
        return [e for e in self.events if e["type"] == "message"]

    @property
    def rect_count(self):
        return sum(1 for e in self.events
                   if e["type"] == "block_start" and e.get("kind") == "rect")

    def box_of(self, pid):
        for b in self.boxes:
            if pid in b["members"]:
                return b
        return None

    def validate(self):
        issues = []
        if not self.participants:
            issues.append({"level": "warn", "message": "时序图没有任何参与者"})
        used = set()
        for e in self.messages:
            used.update((e["src"], e["dst"]))
        for p in self.participants.values():
            if p.id not in used:
                issues.append({"level": "warn",
                               "message": f"参与者「{p.label}」没有任何消息"})
        depth = {}
        for e in self.events:
            if e["type"] == "activate":
                depth[e["participant"]] = depth.get(e["participant"], 0) + 1
            elif e["type"] == "deactivate":
                depth[e["participant"]] = depth.get(e["participant"], 0) - 1
            elif e["type"] == "message":
                if e.get("activate") == "+":
                    depth[e["dst"]] = depth.get(e["dst"], 0) + 1
                elif e.get("activate") == "-":
                    depth[e["src"]] = depth.get(e["src"], 0) - 1
        for pid, d in depth.items():
            if d > 0:
                issues.append({"level": "warn",
                               "message": f"参与者「{self.participants[pid].label}」"
                                          f"激活未关闭（{d} 层）"})
        for b in self.boxes:
            if not b["members"]:
                issues.append({"level": "warn",
                               "message": f"box 分组「{b['label'] or '（无标签）'}」"
                                          "没有任何参与者"})
        blk_stack = []  # [kind, label, 内部是否有消息/Note]（rect 专用第三项）
        for e in self.events:
            if e["type"] == "block_start":
                blk_stack.append([e.get("kind"), e.get("label", ""), False])
            elif e["type"] in ("message", "note"):
                for r in blk_stack:
                    r[2] = True
            elif e["type"] == "block_end" and blk_stack:
                kind, label, filled = blk_stack.pop()
                if kind == "rect" and not filled:
                    issues.append({"level": "warn",
                                   "message": f"rect 高亮区「{label or '（无标签）'}」"
                                              "里面没有任何消息"})
        return issues

    # ---------- Mermaid 规范化回写 ----------
    def _participant_line(self, p, indent="    "):
        if p.label and p.label != p.id:
            return f"{indent}{p.kind} {p.id} as {_mermaid_text(p.label)}"
        return f"{indent}{p.kind} {p.id}"

    def to_mermaid(self):
        lines = ["sequenceDiagram"]
        member_box = {}
        for i, b in enumerate(self.boxes):
            for pid in b["members"]:
                member_box[pid] = i
        emitted = set()

        def emit_box(i):
            b = self.boxes[i]
            head = " ".join(x for x in (b.get("color", ""),
                                        _mermaid_text(b.get("label", ""))) if x)
            lines.append("    box" + (f" {head}" if head else ""))
            for pid in b["members"]:
                lines.append(self._participant_line(self.participants[pid],
                                                    "        "))
            lines.append("    end")
            emitted.add(i)

        plist = list(self.participants.values())
        for idx, p in enumerate(plist):
            for i, b in enumerate(self.boxes):  # 空组按锚点位置输出
                if not b["members"] and b.get("position", 0) == idx \
                        and i not in emitted:
                    emit_box(i)
            if p.id in member_box:
                if member_box[p.id] not in emitted:
                    emit_box(member_box[p.id])
            else:
                lines.append(self._participant_line(p))
        for i, b in enumerate(self.boxes):  # 锚点在末尾/越界的空组
            if i not in emitted:
                emit_box(i)
        depth = 0
        for e in self.events:
            t = e["type"]
            if t in ("block_end", "block_divider"):
                depth = max(0, depth - 1)
            ind = "    " * (depth + 1)
            if t == "comment":
                lines.append(ind + "%%" + (f" {e['text']}" if e["text"] else ""))
            elif t == "autonumber":
                suffix = ""
                if e.get("step", 1) != 1:
                    suffix = f" {e.get('start', 1)} {e['step']}"
                elif e.get("start", 1) != 1:
                    suffix = f" {e['start']}"
                lines.append(ind + "autonumber" + suffix)
            elif t == "message":
                s = f"{ind}{e['src']}{e['arrow']}{e.get('activate', '')}{e['dst']}"
                if e.get("label"):
                    s += f": {_mermaid_text(e['label'])}"
                lines.append(s)
            elif t in ("activate", "deactivate"):
                lines.append(f"{ind}{t} {e['participant']}")
            elif t == "note":
                who = ",".join(e["participants"])
                lines.append(f"{ind}Note {e['position']} {who}: "
                             f"{_mermaid_text(e['text'])}")
            elif t == "block_start" and e["kind"] == "rect":
                head = " ".join(x for x in (e.get("color", ""),
                                            _mermaid_text(e.get("label", "")))
                                if x)
                lines.append(ind + "rect" + (f" {head}" if head else ""))
            elif t == "block_start":
                lines.append(ind + e["kind"] +
                             (f" {_mermaid_text(e['label'])}" if e.get("label") else ""))
            elif t == "block_divider":
                lines.append(ind + e["kind"] +
                             (f" {_mermaid_text(e['label'])}" if e.get("label") else ""))
            elif t == "block_end":
                lines.append(ind + "end")
            if t in ("block_start", "block_divider"):
                depth += 1
        return "\n".join(lines) + "\n"

    def to_markdown(self):
        return f"# 时序图\n\n```mermaid\n{self.to_mermaid()}```\n"

    # ---------- JSON ----------
    def to_dict(self):
        return {"kind": "sequence", "version": 1,
                "participants": [asdict(p) for p in self.participants.values()],
                "boxes": [{"label": b.get("label", ""),
                           "color": b.get("color", ""),
                           "members": list(b["members"]),
                           "position": b.get("position", 0)}
                          for b in self.boxes],
                "events": [dict(e) for e in self.events]}

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict) or d.get("kind") != "sequence":
            raise ValueError("不是时序图 JSON（缺少 kind=sequence）")
        sd = cls()
        for pd in d.get("participants", []):
            kind = pd.get("kind", "participant")
            if kind not in ("participant", "actor"):
                raise ValueError(f"未知参与者类型: {kind}")
            sd.ensure_participant(str(pd["id"]), pd.get("label"), kind)
        order = list(sd.participants)
        seen_members = set()
        for bd in d.get("boxes", []):  # 旧 JSON 无 boxes 字段时为空
            if not isinstance(bd, dict):
                raise ValueError("box 分组须为对象")
            members = [str(m) for m in bd.get("members", [])]
            color = bd.get("color", "")
            if not _valid_color(color):
                raise ValueError(f"box 颜色不合法: {color}")
            for pid in members:
                if pid not in sd.participants:
                    raise ValueError(f"box 引用了未声明参与者: {pid}")
                if pid in seen_members:
                    raise ValueError(f"参与者 {pid} 同时在多个 box 分组里")
                seen_members.add(pid)
            if members:  # 成员须在参与者顺序中连续，否则回写会挪位
                idxs = sorted(order.index(m) for m in members)
                if idxs != list(range(idxs[0], idxs[0] + len(idxs))) or \
                        members != [order[i] for i in idxs]:
                    raise ValueError("box 成员须按参与者顺序连续排列")
                position = idxs[0]
            else:
                position = bd.get("position", 0)
                if not isinstance(position, int) or \
                        not 0 <= position <= len(order):
                    raise ValueError(f"空 box 锚点位置不合法: {position}")
            sd.boxes.append({"label": str(bd.get("label", "")),
                             "color": color, "members": members,
                             "position": position})
        known = {"message", "activate", "deactivate", "note", "block_start",
                 "block_divider", "block_end", "autonumber", "comment"}
        depth = []
        for e in d.get("events", []):
            t = e.get("type")
            if t not in known:
                raise ValueError(f"未知时序图事件类型: {t}")
            for key in ("src", "dst", "participant"):
                if key in e and e[key] not in sd.participants:
                    raise ValueError(f"事件引用了未声明参与者: {e[key]}")
            for pid in e.get("participants", []):
                if pid not in sd.participants:
                    raise ValueError(f"Note 引用了未声明参与者: {pid}")
            if t == "message" and e.get("arrow") not in ARROWS:
                raise ValueError(f"未知消息箭头: {e.get('arrow')}")
            if t == "block_start":
                if e.get("kind") not in BLOCK_KINDS:
                    raise ValueError(f"未知块类型: {e.get('kind')}")
                if e["kind"] == "rect" and not _valid_color(e.get("color", "")):
                    raise ValueError(f"rect 颜色不合法: {e.get('color')}")
                depth.append(e["kind"])
            elif t == "block_divider":
                if not depth or DIVIDER_FOR.get(e.get("kind")) != depth[-1]:
                    raise ValueError(f"分隔词 {e.get('kind')} 无匹配的块")
            elif t == "block_end":
                if not depth:
                    raise ValueError("end 无匹配的块")
                depth.pop()
            sd.events.append(dict(e))
        if depth:
            raise ValueError(f"块 {depth[-1]} 缺少 end")
        return sd

    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False,
                                          indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    # ---------- SVG ----------
    def to_svg(self):
        parts = list(self.participants.values())
        if not parts:
            labels = "、".join(b.get("label") or "（无标签）"
                                for b in self.boxes)
            note = f"（空时序图，box 分组：{labels}）" if labels else "（空时序图）"
            return ('<svg xmlns="http://www.w3.org/2000/svg" width="360" height="80">'
                    '<rect width="360" height="80" fill="#ffffff"/>'
                    '<text x="180" y="45" font-size="14" text-anchor="middle" '
                    f'fill="#666">{html.escape(note)}</text></svg>')
        widths = [min(max(_text_width(p.label, 14) + 30, 110), 240) for p in parts]
        centers, cursor = {}, 30.0
        for p, w in zip(parts, widths):
            centers[p.id] = cursor + w / 2
            cursor += w + 70
        header_h = 46
        header_y = 42 if self.boxes else 16  # box 标签占顶部一行
        # 第一遍：给每个事件定 y/高，算块跨度、Note 框、激活条
        rows, blocks, stack, notes, bars = {}, [], [], {}, []
        act_stack = {p.id: [] for p in parts}
        y = header_y + header_h + 22
        for idx, e in enumerate(self.events):
            t = e["type"]
            if t == "message":
                h = 54 if e["src"] == e["dst"] else 38
                rows[idx] = (y, y + (18 if e["src"] == e["dst"] else 22))
                for b in stack:
                    b["who"].update((e["src"], e["dst"]))
                if e.get("activate") == "+":
                    act_stack[e["dst"]].append((rows[idx][1],
                                                 len(act_stack[e["dst"]])))
                elif e.get("activate") == "-" and act_stack[e["src"]]:
                    y0, dep = act_stack[e["src"]].pop()
                    bars.append((e["src"], y0, rows[idx][1], dep))
                y += h
            elif t == "note":
                who = e["participants"]
                for b in stack:
                    b["who"].update(who)
                if e["position"] == "over" and len(who) == 2:
                    x0, x1 = centers[who[0]], centers[who[1]]
                    w = abs(x1 - x0) + 30
                    nx = min(x0, x1) - 15
                else:
                    w = min(max(_text_width(e["text"].replace("\n", ""), 13) + 26,
                                130), 260)
                    c = centers[who[0]]
                    nx = {"left of": c - 14 - w, "right of": c + 14,
                          "over": c - w / 2}[e["position"]]
                lines = _wrap_label(e["text"], w - 18)
                h = len(lines) * 18 + 20
                notes[idx] = (nx, y, w, h, lines)
                rows[idx] = (y, y + h / 2)
                y += h + 8
            elif t == "block_start":
                blk = {"kind": e["kind"], "label": e.get("label", ""),
                       "color": e.get("color", ""),
                       "y0": y, "y1": None, "depth": len(stack),
                       "who": set(), "dividers": []}
                blocks.append(blk)
                stack.append(blk)
                rows[idx] = (y, y + 14)
                y += 30
            elif t == "block_divider":
                if stack:
                    stack[-1]["dividers"].append((y + 12, e["kind"],
                                                  e.get("label", "")))
                rows[idx] = (y, y + 12)
                y += 28
            elif t == "block_end":
                if stack:
                    stack.pop()["y1"] = y + 12
                rows[idx] = (y, y + 6)
                y += 18
            elif t in ("activate", "deactivate"):
                pid = e["participant"]
                for b in stack:
                    b["who"].add(pid)
                if t == "activate":
                    act_stack[pid].append((y + 4, len(act_stack[pid])))
                elif act_stack[pid]:
                    y0, dep = act_stack[pid].pop()
                    bars.append((pid, y0, y + 4, dep))
                rows[idx] = (y, y + 4)
                y += 8
            else:  # autonumber / comment 不占行
                rows[idx] = (y, y)
        bottom_y = y + 14
        for pid, st in act_stack.items():
            for y0, dep in st:
                bars.append((pid, y0, bottom_y, dep))
        # 块的 x 范围（按块内参与者，嵌套内缩）
        all_c = list(centers.values())
        for b in blocks:
            if b["kind"] == "rect":  # 高亮区横贯全部参与者列
                b["x0"], b["x1"] = min(all_c) - 78, max(all_c) + 78
                continue
            cs = [centers[i] for i in b["who"]] or all_c
            inset = b["depth"] * 12
            b["x0"] = min(cs) - 72 + inset
            b["x1"] = max(cs) + 72 - inset
            if b["x1"] - b["x0"] < 120:
                mid = (b["x0"] + b["x1"]) / 2
                b["x0"], b["x1"] = mid - 60, mid + 60
            if b["y1"] is None:
                b["y1"] = bottom_y
        # box 分组框：框住成员列（头到尾），标签在顶部
        width_of = {p.id: w for p, w in zip(parts, widths)}
        box_rects = []
        for b in self.boxes:
            if b["members"]:
                first, last = b["members"][0], b["members"][-1]
                bx0 = centers[first] - width_of[first] / 2 - 12
                bx1 = centers[last] + width_of[last] / 2 + 12
            else:  # 空组：按锚点位置画小虚线框
                pos = min(b.get("position", 0), len(parts))
                anchor = (centers[parts[pos - 1].id]
                          + width_of[parts[pos - 1].id] / 2 + 16) if pos else 18.0
                bx0 = anchor
                bx1 = anchor + max(_text_width(b.get("label", ""), 13) + 24, 90)
            box_rects.append((b, bx0, bx1))
        # 画布范围（Note/块/box/自消息标签可能溢出，整体平移）
        min_x = min([30.0] + [n[0] for n in notes.values()]
                    + [b["x0"] for b in blocks]
                    + [r[1] for r in box_rects])
        max_x = max([cursor - 70 + 30] + [n[0] + n[2] for n in notes.values()]
                    + [b["x1"] for b in blocks]
                    + [r[2] for r in box_rects]
                    + [b["x0"] + _text_width(b["label"], 12) + 24
                       for b in blocks if b["kind"] == "rect" and b["label"]])
        for idx, e in enumerate(self.events):
            if e["type"] == "message" and e["src"] == e["dst"]:
                max_x = max(max_x, centers[e["src"]] + 62
                            + _text_width(e.get("label", ""), 13))
            elif e["type"] == "message" and e.get("label"):
                mid = (centers[e["src"]] + centers[e["dst"]]) / 2
                half = _text_width(e["label"], 13) / 2 + 8
                min_x, max_x = min(min_x, mid - half), max(max_x, mid + half)
        shift = max(0.0, 12 - min_x)
        W = max_x + shift + 24
        H = bottom_y + header_h + (30 if self.boxes else 16)

        def X(v):
            return v + shift

        esc = html.escape
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" '
               f'height="{H:.0f}" viewBox="0 0 {W:.0f} {H:.0f}">',
               '<title>小狗时序图</title>',
               '<defs>'
               '<marker id="seq-arrow" markerWidth="11" markerHeight="9" refX="9" '
               'refY="4" orient="auto"><path d="M0,0 L10,4 L0,8 Z" fill="#334155"/>'
               '</marker>'
               '<marker id="seq-cross" markerWidth="11" markerHeight="11" refX="5" '
               'refY="5" orient="auto"><path d="M1,1 L9,9 M9,1 L1,9" '
               'stroke="#b91c1c" stroke-width="1.8" fill="none"/></marker>'
               '<marker id="seq-open" markerWidth="11" markerHeight="9" refX="9" '
               'refY="4" orient="auto"><path d="M0,0 L10,4 L0,8" fill="none" '
               'stroke="#334155" stroke-width="1.6"/></marker>'
               '</defs>',
               f'<rect width="{W:.0f}" height="{H:.0f}" fill="#ffffff"/>']
        # box 分组框（最底层，框住成员参与者列）
        for b, bx0, bx1 in box_rects:
            color = b.get("color") or BOX_DEFAULT_COLOR
            dash = ' stroke-dasharray="6,4"' if not b["members"] else ""
            out.append(
                f'<g class="box" data-label="{esc(b.get("label", ""), quote=True)}" '
                f'data-color="{esc(color, quote=True)}">'
                f'<rect x="{X(bx0):.0f}" y="6" width="{bx1 - bx0:.0f}" '
                f'height="{bottom_y + header_h + 8 - 6:.0f}" rx="8" '
                f'fill="{esc(color, quote=True)}" fill-opacity="0.18" '
                f'stroke="{esc(color, quote=True)}" stroke-width="1.6"{dash}/>')
            if b.get("label"):
                out.append(
                    f'<text class="box-label" x="{X(bx0) + 10:.0f}" y="26" '
                    f'font-size="13" font-weight="bold" fill="#334155">'
                    f'{esc(b["label"])}</text>')
            out.append('</g>')
        # 块框（外层先画；rect 为半透明高亮背景，无页签）
        for b in blocks:
            if b["kind"] == "rect":
                color = b.get("color") or RECT_DEFAULT_COLOR
                opacity = "" if color.startswith("rgba(") \
                    else ' fill-opacity="0.35"'
                out.append(
                    f'<g class="rect" data-kind="rect" '
                    f'data-color="{esc(color, quote=True)}">'
                    f'<rect x="{X(b["x0"]):.0f}" y="{b["y0"]:.0f}" '
                    f'width="{b["x1"] - b["x0"]:.0f}" '
                    f'height="{b["y1"] - b["y0"]:.0f}" '
                    f'fill="{esc(color, quote=True)}"{opacity} '
                    f'stroke="{esc(color, quote=True)}" stroke-width="1"/>')
                if b["label"]:
                    out.append(
                        f'<text class="rect-label" x="{X(b["x0"]) + 8:.0f}" '
                        f'y="{b["y0"] + 17:.0f}" font-size="12" '
                        f'font-weight="bold" fill="#334155">'
                        f'{esc(b["label"])}</text>')
                out.append('</g>')
                continue
            out.append(
                f'<g class="block" data-kind="{esc(b["kind"], quote=True)}">'
                f'<rect x="{X(b["x0"]):.0f}" y="{b["y0"]:.0f}" '
                f'width="{b["x1"] - b["x0"]:.0f}" height="{b["y1"] - b["y0"]:.0f}" '
                f'fill="#f8fafc" fill-opacity="0.55" stroke="#64748b" '
                f'stroke-width="1.3"/>')
            tab = b["kind"] + (f" [{b['label']}]" if b["label"] else "")
            tw = _text_width(tab, 12) + 14
            out.append(
                f'<path d="M{X(b["x0"]):.0f},{b["y0"]:.0f} h{tw:.0f} l-8,16 '
                f'h-{tw - 8:.0f} Z" fill="#e2e8f0" stroke="#64748b"/>'
                f'<text x="{X(b["x0"]) + 7:.0f}" y="{b["y0"] + 12:.0f}" '
                f'font-size="12" font-weight="bold" fill="#334155">'
                f'{esc(tab)}</text>')
            for dy, dkind, dlabel in b["dividers"]:
                dtab = dkind + (f" [{dlabel}]" if dlabel else "")
                out.append(
                    f'<line class="block-divider" x1="{X(b["x0"]):.0f}" '
                    f'y1="{dy:.0f}" x2="{X(b["x1"]):.0f}" y2="{dy:.0f}" '
                    f'stroke="#64748b" stroke-dasharray="6,4"/>'
                    f'<text x="{X(b["x0"]) + 7:.0f}" y="{dy + 14:.0f}" '
                    f'font-size="12" font-weight="bold" fill="#334155">'
                    f'{esc(dtab)}</text>')
            out.append('</g>')
        # 生命线 + 激活条
        for p in parts:
            c = X(centers[p.id])
            out.append(f'<line class="lifeline" data-participant='
                       f'"{esc(p.id, quote=True)}" x1="{c:.0f}" '
                       f'y1="{header_y + header_h:.0f}" x2="{c:.0f}" '
                       f'y2="{bottom_y:.0f}" stroke="#94a3b8" '
                       f'stroke-dasharray="5,4"/>')
        for pid, y0, y1, dep in bars:
            out.append(f'<rect class="activation" data-participant='
                       f'"{esc(pid, quote=True)}" '
                       f'x="{X(centers[pid]) - 5 + dep * 7:.0f}" y="{y0:.0f}" '
                       f'width="10" height="{max(y1 - y0, 4):.0f}" '
                       f'fill="#bfdbfe" stroke="#4a7fb5"/>')
        # Note 框
        for idx, (nx, ny, w, h, lines) in notes.items():
            tspans = "".join(
                f'<tspan x="{X(nx) + w / 2:.0f}" y="{ny + 20 + i * 18:.0f}">'
                f'{esc(l)}</tspan>' for i, l in enumerate(lines))
            out.append(
                f'<g class="note"><rect x="{X(nx):.0f}" y="{ny:.0f}" '
                f'width="{w:.0f}" height="{h:.0f}" fill="#fff7cc" '
                f'stroke="#d4a017"/>'
                f'<text font-size="13" text-anchor="middle" fill="#713f12">'
                f'{tspans}</text></g>')
        # 消息
        number, step = None, 1
        for idx, e in enumerate(self.events):
            if e["type"] == "autonumber":
                number, step = e.get("start", 1), e.get("step", 1)
                continue
            if e["type"] != "message":
                continue
            _, my = rows[idx]
            x1, x2 = X(centers[e["src"]]), X(centers[e["dst"]])
            dash = (' stroke-dasharray="6,4"'
                    if e["arrow"] in DASHED_ARROWS else "")
            marker = {"->>": "seq-arrow", "-->>": "seq-arrow",
                      "-x": "seq-cross", "--x": "seq-cross",
                      "-)": "seq-open", "--)": "seq-open"}.get(e["arrow"])
            mend = f' marker-end="url(#{marker})"' if marker else ""
            label = e.get("label", "")
            if number is not None:
                label = f"{number}. {label}" if label else f"{number}."
                number += step
            if e["src"] == e["dst"]:
                out.append(
                    f'<path class="message" data-arrow="{esc(e["arrow"], quote=True)}" '
                    f'd="M{x1:.0f},{my:.0f} h52 v24 h-52" fill="none" '
                    f'stroke="#334155" stroke-width="1.6"{dash}{mend}/>')
                if label:
                    out.append(
                        f'<text class="message-label" x="{x1 + 60:.0f}" '
                        f'y="{my + 16:.0f}" font-size="13" fill="#1a2a3a">'
                        f'{esc(label)}</text>')
            else:
                out.append(
                    f'<line class="message" data-arrow="{esc(e["arrow"], quote=True)}" '
                    f'x1="{x1:.0f}" y1="{my:.0f}" x2="{x2:.0f}" y2="{my:.0f}" '
                    f'stroke="#334155" stroke-width="1.6"{dash}{mend}/>')
                if label:
                    mid = (x1 + x2) / 2
                    lw = _text_width(label, 13) + 10
                    out.append(
                        f'<rect x="{mid - lw / 2:.0f}" y="{my - 20:.0f}" '
                        f'width="{lw:.0f}" height="17" fill="#ffffff" '
                        f'opacity="0.92"/>'
                        f'<text class="message-label" x="{mid:.0f}" '
                        f'y="{my - 7:.0f}" font-size="13" text-anchor="middle" '
                        f'fill="#1a2a3a">{esc(label)}</text>')
        # 参与者头/尾（actor 画小人，participant 画框）
        for top in (True, False):
            hy = header_y if top else bottom_y
            for p, w in zip(parts, widths):
                c = X(centers[p.id])
                if p.kind == "actor":
                    out.append(
                        f'<g class="participant" data-kind="actor" '
                        f'data-id="{esc(p.id, quote=True)}">'
                        f'<circle cx="{c:.0f}" cy="{hy + 10:.0f}" r="7" '
                        f'fill="#fff7ed" stroke="#9a3412" stroke-width="1.6"/>'
                        f'<path d="M{c:.0f},{hy + 17:.0f} v11 '
                        f'M{c - 11:.0f},{hy + 21:.0f} h22 '
                        f'M{c:.0f},{hy + 28:.0f} l-9,10 '
                        f'M{c:.0f},{hy + 28:.0f} l9,10" fill="none" '
                        f'stroke="#9a3412" stroke-width="1.6"/>'
                        f'<text x="{c:.0f}" y="{hy + header_h - 1:.0f}" '
                        f'font-size="13" text-anchor="middle" fill="#7c2d12">'
                        f'{esc(p.label)}</text></g>')
                else:
                    lines = _wrap_label(p.label, w - 14)[:2]
                    tspans = "".join(
                        f'<tspan x="{c:.0f}" '
                        f'y="{hy + header_h / 2 + 5 + (i - (len(lines) - 1) / 2) * 17:.0f}">'
                        f'{esc(l)}</tspan>' for i, l in enumerate(lines))
                    out.append(
                        f'<g class="participant" data-kind="participant" '
                        f'data-id="{esc(p.id, quote=True)}">'
                        f'<rect x="{c - w / 2:.0f}" y="{hy:.0f}" width="{w:.0f}" '
                        f'height="{header_h}" rx="4" fill="#e8f2ff" '
                        f'stroke="#4a7fb5" stroke-width="1.6"/>'
                        f'<text font-size="14" text-anchor="middle" '
                        f'fill="#1a2a3a">{tspans}</text></g>')
        out.append("</svg>")
        return "\n".join(out)

    def save_svg(self, path):
        Path(path).write_text(self.to_svg(), encoding="utf-8")


def is_sequence_text(text):
    """首个有效行是否为 sequenceDiagram（跳过空行/注释/代码围栏）。"""
    for raw in str(text).splitlines():
        line = raw.strip()
        if not line or line.startswith("%%") or line.startswith("```"):
            continue
        return line == "sequenceDiagram" or line.startswith("sequenceDiagram ")
    return False


def parse_sequence(text):
    sd = SequenceDiagram()
    header = False
    stack = []       # (kind, line_no)
    act_depth = {}   # pid -> 激活层数（校验 deactivate / -）

    def activate(pid, line_no):
        act_depth[pid] = act_depth.get(pid, 0) + 1

    def deactivate(pid, line_no):
        if act_depth.get(pid, 0) <= 0:
            raise SequenceError(line_no, f"deactivate {pid} 但它当前未激活")
        act_depth[pid] -= 1

    for line_no, raw in enumerate(str(text).splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("```"):
            continue
        if line.startswith("%%"):
            sd.events.append({"type": "comment",
                              "text": line[2:].strip(), "line": line_no})
            continue
        trailing = None
        pos = line.find(" %%")
        if pos >= 0:
            trailing = line[pos + 3:].strip()
            line = line[:pos].rstrip()
            if not line:
                sd.events.append({"type": "comment", "text": trailing,
                                  "line": line_no})
                continue
        if not header:
            if line != "sequenceDiagram":
                raise SequenceError(
                    line_no, f"时序图首行须为 sequenceDiagram，实际是「{line}」")
            header = True
        elif line == "sequenceDiagram":
            raise SequenceError(line_no, "sequenceDiagram 头重复出现")
        elif (m := _PART_RE.match(line)):
            kind, pid, label = m.group(1), m.group(2), m.group(3)
            if label:
                label = _clean(label.strip().strip('"').strip("'"))
            if stack and stack[-1][0] == "box":
                if pid in sd.participants:
                    raise SequenceError(
                        line_no, f"参与者 {pid} 已声明或已出现，不能再放入 "
                                 "box（box 成员须在 box 内首次声明）")
                sd.ensure_participant(pid, label, kind)
                sd.boxes[-1]["members"].append(pid)
            else:
                sd.ensure_participant(pid, label, kind)
        elif stack and stack[-1][0] == "box" and line != "end":
            raise SequenceError(
                line_no, f"box 分组内只能声明 participant/actor，"
                         f"不能放「{line}」（消息/Note/块等请写在 box 外）")
        elif (m := _BOX_RE.match(line)):
            if stack:
                raise SequenceError(
                    line_no, f"box 只能写在顶层，不能嵌套在 {stack[-1][0]} 块内")
            color, label = _parse_color_prefix(m.group(1), line_no)
            sd.boxes.append({"label": label, "color": color, "members": [],
                             "position": len(sd.participants)})
            stack.append(("box", line_no))
        elif (m := _RECT_RE.match(line)):
            color, label = _parse_color_prefix(m.group(1), line_no)
            stack.append(("rect", line_no))
            sd.events.append({"type": "block_start", "kind": "rect",
                              "label": label, "color": color,
                              "line": line_no})
        elif (m := _AUTO_RE.match(line)):
            sd.events.append({"type": "autonumber",
                              "start": int(m.group(1)) if m.group(1) else 1,
                              "step": int(m.group(2)) if m.group(2) else 1,
                              "line": line_no})
        elif (m := _ACT_RE.match(line)):
            pid = m.group(2)
            sd.ensure_participant(pid)
            if m.group(1) == "activate":
                activate(pid, line_no)
            else:
                deactivate(pid, line_no)
            sd.events.append({"type": m.group(1), "participant": pid,
                              "line": line_no})
        elif (m := _NOTE_RE.match(line)):
            posn, a, b = m.group("pos"), m.group("a"), m.group("b")
            if b and posn != "over":
                raise SequenceError(line_no,
                                    f"Note {posn} 只能跟一个参与者")
            sd.ensure_participant(a)
            if b:
                sd.ensure_participant(b)
            sd.events.append({"type": "note", "position": posn,
                              "participants": [a] + ([b] if b else []),
                              "text": _clean(m.group("text")),
                              "line": line_no})
        elif (m := _BLOCK_RE.match(line)):
            stack.append((m.group(1), line_no))
            sd.events.append({"type": "block_start", "kind": m.group(1),
                              "label": _clean(m.group(2) or ""),
                              "line": line_no})
        elif (m := _DIV_RE.match(line)):
            kind = m.group(1)
            if not stack or stack[-1][0] != DIVIDER_FOR[kind]:
                want = DIVIDER_FOR[kind]
                got = f"当前最内层块是 {stack[-1][0]}" if stack else "当前不在任何块内"
                raise SequenceError(
                    line_no, f"{kind} 只能出现在 {want} 块内，{got}")
            sd.events.append({"type": "block_divider", "kind": kind,
                              "label": _clean(m.group(2) or ""),
                              "line": line_no})
        elif line == "end":
            if not stack:
                raise SequenceError(line_no, "end 没有匹配的块（loop/alt/opt/"
                                             "par/critical/break/rect/box）")
            kind, _start = stack.pop()
            if kind != "box":  # box 是声明分组，不产生事件
                sd.events.append({"type": "block_end", "line": line_no})
        elif (m := _MSG_RE.match(line)):
            src, dst, act = m.group("src"), m.group("dst"), m.group("act") or ""
            sd.ensure_participant(src)
            sd.ensure_participant(dst)
            if act == "+":
                activate(dst, line_no)
            elif act == "-":
                deactivate(src, line_no)
            sd.events.append({"type": "message", "src": src, "dst": dst,
                              "arrow": m.group("arrow"), "activate": act,
                              "label": _clean(m.group("label") or ""),
                              "line": line_no})
        else:
            raise SequenceError(line_no, f"无法识别的时序图语句「{line}」")
        if trailing is not None:
            sd.events.append({"type": "comment", "text": trailing,
                              "line": line_no})
    if not header:
        raise SequenceError(1, "缺少 sequenceDiagram 头（空文件或只有注释）")
    if stack:
        kind, start = stack[-1]
        what = "box 分组" if kind == "box" else \
            "rect 高亮区" if kind == "rect" else f"{kind} 块"
        raise SequenceError(start, f"{what}缺少 end（文件已结束）")
    return sd
