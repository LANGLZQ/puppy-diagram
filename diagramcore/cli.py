"""小狗流程图 CLI：demo / import-mermaid（flowchart / sequenceDiagram /
erDiagram / classDiagram 自动识别）/ export / info / validate / template。"""
import argparse, json, sys
from pathlib import Path
from .core import Diagram, parse_mermaid, demo_diagram, TEMPLATES, make_template
from .sequence import SequenceDiagram, parse_sequence, is_sequence_text
from .er import ErDiagram, parse_er, is_er_text
from .classdiagram import ClassDiagram, parse_class, is_class_text, KIND_LABELS

def _load_any(path):
    p = Path(path)
    if p.suffix.lower() == ".json":
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("kind") == "sequence":
            return SequenceDiagram.from_dict(data)
        if isinstance(data, dict) and data.get("kind") == "er":
            return ErDiagram.from_dict(data)
        if isinstance(data, dict) and data.get("kind") == "class":
            return ClassDiagram.from_dict(data)
        return Diagram.from_dict(data)
    text = p.read_text(encoding="utf-8")
    if is_sequence_text(text):
        return parse_sequence(text)
    if is_er_text(text):
        return parse_er(text)
    if is_class_text(text):
        return parse_class(text)
    dg = parse_mermaid(text); dg.layout()
    return dg

def _kind_name(dg):
    if isinstance(dg, SequenceDiagram):
        return "时序图"
    if isinstance(dg, ErDiagram):
        return "ER 图"
    return "类图"

def _emit(dg, args):
    if isinstance(dg, (SequenceDiagram, ErDiagram, ClassDiagram)) \
            and getattr(args, "dot", ""):
        kind = _kind_name(dg)
        raise ValueError(f"{kind}不支持 DOT 导出，请用 --svg/--mermaid/--json/--md")
    if isinstance(dg, (SequenceDiagram, ErDiagram, ClassDiagram)) \
            and getattr(args, "routing", ""):
        raise ValueError(f"{_kind_name(dg)}没有 --routing 走线参数")
    done = False
    if getattr(args, "json", ""):
        dg.save(args.json); print(f"已保存 JSON: {args.json}"); done = True
    if getattr(args, "svg", ""):
        if isinstance(dg, (SequenceDiagram, ErDiagram, ClassDiagram)):
            dg.save_svg(args.svg)
        else:
            dg.save_svg(args.svg, routing=getattr(args, "routing", "") or None)
        print(f"已导出 SVG: {args.svg}"); done = True
    if getattr(args, "mermaid", ""):
        Path(args.mermaid).write_text(dg.to_mermaid(), encoding="utf-8")
        print(f"已导出 Mermaid: {args.mermaid}"); done = True
    if getattr(args, "dot", ""):
        Path(args.dot).write_text(dg.to_dot(), encoding="utf-8")
        print(f"已导出 Graphviz DOT: {args.dot}"); done = True
    if getattr(args, "md", ""):
        Path(args.md).write_text(dg.to_markdown(), encoding="utf-8")
        print(f"已导出 Markdown: {args.md}"); done = True
    return done

def _add_outputs(p):
    p.add_argument("--json", default=""); p.add_argument("--svg", default="")
    p.add_argument("--mermaid", default=""); p.add_argument("--dot", default="")
    p.add_argument("--md", default="")
    p.add_argument("--routing", choices=["straight", "elbow"], default="",
                   help="SVG 连线走线：straight 直线 / elbow 正交折线")

def main(argv=None):
    p = argparse.ArgumentParser(prog="puppy-diagram", description="小狗流程图（无广告）")
    sub = p.add_subparsers(dest="cmd")
    d = sub.add_parser("demo", help="生成演示图"); _add_outputs(d)
    a = sub.add_parser("import-mermaid",
        help="Mermaid 文本 -> JSON/SVG/DOT/Markdown（自动识别 flowchart / sequenceDiagram 时序图 / erDiagram ER 图 / classDiagram 类图）")
    a.add_argument("input"); _add_outputs(a)
    a.add_argument("--direction", choices=["TD", "LR", "BT", "RL"], default="")
    b = sub.add_parser("export", help="JSON/Mermaid -> SVG/Mermaid/DOT/Markdown/JSON")
    b.add_argument("input"); _add_outputs(b)
    b.add_argument("--layout", choices=["TD", "LR", "BT", "RL"], default="",
                   help="导出前按方向重新自动布局")
    c = sub.add_parser("info", help="查看图信息（JSON 或 Mermaid）"); c.add_argument("input")
    v = sub.add_parser("validate", help="校验图：流程图孤儿/环等、时序图未用参与者、ER 图无主键/孤立实体、类图孤立/空类/重复成员/继承环")
    v.add_argument("input")
    t = sub.add_parser("template", help="内置模板：list 或模板名")
    t.add_argument("name", nargs="?", default="list"); _add_outputs(t)
    args = p.parse_args(argv)
    try:
        if args.cmd in ("demo", None):
            dg = demo_diagram()
            if not _emit(dg, args): print(dg.to_mermaid())
            print(f"节点 {len(dg.nodes)} 个，连线 {len(dg.edges)} 条")
            return 0
        if args.cmd == "template":
            if args.name == "list":
                for k, (title, _) in TEMPLATES.items(): print(f"{k}\t{title}")
                return 0
            dg = make_template(args.name)
            if not _emit(dg, args): print(dg.to_mermaid())
            print(f"模板「{dg.title}」节点 {len(dg.nodes)} 个，连线 {len(dg.edges)} 条")
            return 0
        if args.cmd == "import-mermaid":
            text = Path(args.input).read_text(encoding="utf-8")
            if is_sequence_text(text):
                if args.direction:
                    raise ValueError("时序图没有 --direction 方向参数")
                if args.routing:
                    raise ValueError("时序图没有 --routing 走线参数")
                dg = parse_sequence(text)
                if not _emit(dg, args): print(dg.to_mermaid())
                print(f"时序图：参与者 {len(dg.participants)} 个，"
                      f"消息 {len(dg.messages)} 条，事件 {len(dg.events)} 条")
                return 0
            if is_er_text(text):
                if args.direction:
                    raise ValueError("ER 图方向写在文本的 direction 行里，"
                                     "不支持 --direction 参数")
                if args.routing:
                    raise ValueError("ER 图没有 --routing 走线参数")
                dg = parse_er(text)
                if not _emit(dg, args): print(dg.to_mermaid())
                print(f"ER 图：实体 {len(dg.entities)} 个，"
                      f"关系 {len(dg.relationships)} 条，"
                      f"属性 {dg.attribute_count} 个")
                return 0
            if is_class_text(text):
                if args.direction:
                    raise ValueError("类图方向写在文本的 direction 行里，"
                                     "不支持 --direction 参数")
                if args.routing:
                    raise ValueError("类图没有 --routing 走线参数")
                dg = parse_class(text)
                if not _emit(dg, args): print(dg.to_mermaid())
                print(f"类图：类 {len(dg.classes)} 个，"
                      f"成员 {dg.member_count} 个，"
                      f"关系 {len(dg.relationships)} 条")
                return 0
            dg = parse_mermaid(text)
            dg.layout(args.direction or None)
            if not _emit(dg, args): print(dg.to_mermaid())
            print(f"节点 {len(dg.nodes)} 个，连线 {len(dg.edges)} 条，分组 {len(dg.groups)} 个")
            return 0
        if args.cmd == "export":
            dg = _load_any(args.input)
            if args.layout:
                if isinstance(dg, SequenceDiagram):
                    raise ValueError("时序图没有 --layout 方向参数")
                if isinstance(dg, ErDiagram):
                    raise ValueError("ER 图方向写在文本的 direction 行里，"
                                     "不支持 --layout 参数")
                if isinstance(dg, ClassDiagram):
                    raise ValueError("类图方向写在文本的 direction 行里，"
                                     "不支持 --layout 参数")
                dg.layout(args.layout)
            if not _emit(dg, args): print(dg.to_mermaid())
            return 0
        if args.cmd == "info":
            dg = _load_any(args.input)
            if isinstance(dg, SequenceDiagram):
                print(f"类型: 时序图（sequenceDiagram）\n参与者: {len(dg.participants)}\n"
                      f"消息: {len(dg.messages)}\n事件: {len(dg.events)}\n"
                      f"box 分组: {len(dg.boxes)}\nrect 高亮区: {dg.rect_count}")
                for b in dg.boxes:
                    print(f"  box「{b['label'] or '（无标签）'}」"
                          + (f" 颜色 {b['color']}" if b["color"] else "")
                          + f" 成员: {', '.join(b['members']) or '（空）'}")
                for pt in dg.participants.values():
                    box = dg.box_of(pt.id)
                    print(f"  {pt.id} [{pt.kind}] {pt.label}"
                          + (f"（box:{box['label'] or '无标签'}）" if box else ""))
                return 0
            if isinstance(dg, ErDiagram):
                print(f"类型: ER 图（erDiagram）\n"
                      f"方向: {dg.direction or '未声明（默认 TB）'}\n"
                      f"实体: {len(dg.entities)}\n关系: {len(dg.relationships)}\n"
                      f"属性: {dg.attribute_count}")
                for e in dg.entities.values():
                    print(f"  {e.id} {e.label}（属性 {len(e.attributes)} 个"
                          + ("，有 PK" if e.has_pk else "，无 PK") + "）")
                for r in dg.relationships:
                    line = "--" if r.identifying else ".."
                    print(f"  {r.src} {r.left}{line}{r.right} {r.dst} : {r.label}")
                return 0
            if isinstance(dg, ClassDiagram):
                attrs = sum(len(c.attributes) for c in dg.classes.values())
                meths = sum(len(c.methods) for c in dg.classes.values())
                print(f"类型: 类图（classDiagram）\n"
                      f"方向: {dg.direction or '未声明（默认 TB）'}\n"
                      f"类: {len(dg.classes)}\n"
                      f"成员: {dg.member_count}（属性 {attrs}，方法 {meths}）\n"
                      f"关系: {len(dg.relationships)}\n"
                      f"annotation: {dg.annotation_count}")
                for c in dg.classes.values():
                    print(f"  {c.display_name}"
                          + (f" <<{c.annotation}>>" if c.annotation else "")
                          + f"（属性 {len(c.attributes)} 个，"
                            f"方法 {len(c.methods)} 个）")
                for r in dg.relationships:
                    card = ""
                    if r.src_card or r.dst_card:
                        card = f' 基数 "{r.src_card}" / "{r.dst_card}"'
                    print(f"  {r.src} {r.arrow} {r.dst}"
                          f"（{KIND_LABELS[r.kind]}）{card}"
                          + (f" : {r.label}" if r.label else ""))
                return 0
            s = dg.stats()
            print(f"标题: {s['title']}\n方向: {s['direction']}\n节点: {s['nodes']}\n"
                  f"连线: {s['edges']}\n分组: {s['groups']}\n形状: {s['shapes']}")
            for n in dg.nodes.values():
                print(f"  {n.id} [{n.shape}] {n.label}" + (f"（组:{n.group}）" if n.group else ""))
            return 0
        if args.cmd == "validate":
            dg = _load_any(args.input); issues = dg.validate()
            if not issues:
                print("校验通过：未发现问题"); return 0
            for i in issues:
                print(f"[{i['level']}] {i['message']}")
            print(f"共 {len(issues)} 条提示")
            return 1 if any(i["level"] == "warn" for i in issues) else 0
    except FileNotFoundError as e:
        print(f"错误：文件不存在 {e.filename}", file=sys.stderr); return 2
    except (ValueError, KeyError, json.JSONDecodeError) as e:
        print(f"错误：{e}", file=sys.stderr); return 2
    return 0

if __name__ == "__main__":
    sys.exit(main())
