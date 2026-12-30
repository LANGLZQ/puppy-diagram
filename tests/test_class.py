import json, sys, tempfile, unittest
import xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from diagramcore.classdiagram import (ARROWS, ClassDiagram, ClassError,
                                      is_class_text, parse_class)
from diagramcore.cli import main as cli_main

FULL = """classDiagram
    %% 订单模型
    direction LR
    class Shape {
        <<interface>>
        +draw() void*
    }
    class Circle {
        -double radius
        #String name
        ~int cache = 0
        +area() double
        +String owner$
    }
    Shape <|.. Circle : 实现
    class Order {
        +String id
        +List~LineItem~ items
        +total() double
    }
    Order "1" *-- "many" LineItem : contains
    Order o-- Customer : 属于
    LineItem : +int qty
    LineItem : +subtotal() double
"""

# 八种关系双向写法 -> (种类, 标记端)
ALL_ARROWS = [
    ("Animal <|-- Duck", "inheritance", "src"),
    ("Duck --|> Animal", "inheritance", "dst"),
    ("Order *-- LineItem", "composition", "src"),
    ("LineItem --* Order", "composition", "dst"),
    ("Team o-- Player", "aggregation", "src"),
    ("Player --o Team", "aggregation", "dst"),
    ("A --> B", "association", "dst"),
    ("B <-- A", "association", "src"),
    ("A -- B", "solid_link", ""),
    ("A ..> B", "dependency", "dst"),
    ("B <.. A", "dependency", "src"),
    ("Shape <|.. Circle", "realization", "src"),
    ("Circle ..|> Shape", "realization", "dst"),
    ("A .. B", "dashed_link", ""),
]


class TestParse(unittest.TestCase):
    def test_all_eight_relations_both_directions(self):
        for line, kind, side in ALL_ARROWS:
            dg = parse_class(f"classDiagram\n{line}\n")
            r = dg.relationships[0]
            self.assertEqual((r.kind, r.marker_side), (kind, side), line)
            self.assertEqual(dg.to_mermaid().strip().splitlines()[-1].strip(),
                             line)
        self.assertEqual(len(ARROWS), 14)

    def test_inheritance_parent_child_semantics(self):
        dg = parse_class("classDiagram\nAnimal <|-- Duck\nCat --|> Animal\n")
        self.assertEqual([(r.parent, r.child) for r in dg.relationships],
                         [("Animal", "Duck"), ("Animal", "Cat")])

    def test_cardinality_and_label(self):
        dg = parse_class(FULL)
        r = dg.relationships[1]
        self.assertEqual((r.src, r.dst, r.src_card, r.dst_card, r.label),
                         ("Order", "LineItem", "1", "many", "contains"))
        self.assertIn('Order "1" *-- "many" LineItem : contains',
                      dg.to_mermaid())
        one_side = parse_class('classDiagram\nA "0..*" --> B\n')
        self.assertEqual(one_side.relationships[0].src_card, "0..*")
        self.assertEqual(one_side.relationships[0].dst_card, "")

    def test_block_members_visibility_static_abstract_generic(self):
        dg = parse_class(FULL)
        circle = dg.classes["Circle"]
        got = [(m.visibility, m.kind, m.type, m.name, m.static, m.abstract)
               for m in circle.members]
        self.assertEqual(got, [
            ("-", "attribute", "double", "radius", False, False),
            ("#", "attribute", "String", "name", False, False),
            ("~", "attribute", "int", "cache", False, False),
            ("+", "method", "double", "area", False, False),
            ("+", "attribute", "String", "owner", True, False),
        ])
        self.assertEqual(circle.members[2].default, "0")
        shape_draw = dg.classes["Shape"].members[0]
        self.assertTrue(shape_draw.abstract)
        self.assertEqual(shape_draw.type, "void")
        items = dg.classes["Order"].members[1]
        self.assertEqual(items.type, "List~LineItem~")
        self.assertEqual(items.display(), "+List<LineItem> items")

    def test_method_args_and_return_type(self):
        dg = parse_class("classDiagram\nclass Bank {\n"
                         "    +deposit(amount, String note) boolean\n"
                         "    -find~T~(int id) List~T~\n"
                         "    +ping()\n}\n")
        ms = dg.classes["Bank"].members
        self.assertEqual((ms[0].args, ms[0].type),
                         ("amount, String note", "boolean"))
        self.assertEqual((ms[1].name, ms[1].type), ("find~T~", "List~T~"))
        self.assertEqual(ms[2].type, "")
        self.assertIn("+deposit(amount, String note) boolean", dg.to_mermaid())

    def test_colon_members_and_late_declaration_keeps_order(self):
        dg = parse_class(FULL)
        # LineItem 先在关系中出现、后用冒号式补成员，顺序不挪
        self.assertEqual(list(dg.classes),
                         ["Shape", "Circle", "Order", "LineItem", "Customer"])
        self.assertEqual([m.name for m in dg.classes["LineItem"].members],
                         ["qty", "subtotal"])
        out = dg.to_mermaid()
        self.assertEqual(parse_class(out).to_mermaid(), out)

    def test_annotation_forms(self):
        dg = parse_class("classDiagram\n"
                         "class Shape <<interface>>\n"
                         "<<abstract>> Animal\n"
                         "class Color {\n    <<enumeration>>\n}\n"
                         "Service : <<service>>\n")
        self.assertEqual(
            {c.id: c.annotation for c in dg.classes.values()},
            {"Shape": "interface", "Animal": "abstract",
             "Color": "enumeration", "Service": "service"})
        self.assertEqual(dg.annotation_count, 4)
        out = dg.to_mermaid()   # 规范化：annotation 进块首行
        self.assertIn("<<interface>>", out)
        self.assertEqual(parse_class(out).to_mermaid(), out)

    def test_direction_and_comment_roundtrip(self):
        dg = parse_class(FULL)
        self.assertEqual(dg.direction, "LR")
        out = dg.to_mermaid()
        self.assertIn("direction LR", out)
        self.assertIn("%% 订单模型", out)
        for d in ("TB", "BT", "RL"):
            self.assertEqual(
                parse_class(f"classDiagram\ndirection {d}\nclass A\n").direction,
                d)

    def test_generic_class_name(self):
        dg = parse_class("classDiagram\nclass Box~T~ {\n    +T value\n}\n"
                         "Box~T~ --> Item\n")
        self.assertIn("Box~T~", dg.classes)
        self.assertEqual(dg.classes["Box~T~"].display_name, "Box<T>")
        self.assertIn("Box&lt;T&gt;", dg.to_svg())  # SVG 中转义，渲染为 Box<T>

    def test_is_class_text(self):
        self.assertTrue(is_class_text("\n%% 注释\nclassDiagram\nclass A\n"))
        self.assertFalse(is_class_text("erDiagram\nUSER ||--o{ POST : x\n"))
        self.assertFalse(is_class_text("flowchart TD\nA-->B\n"))

    def test_errors_carry_line_numbers(self):
        cases = [
            ("class A\n", 1),                                   # 缺头
            ("classDiagram\ndirection XX\n", 2),                # 非法方向
            ("classDiagram\nA --x B\n", 2),                     # 非法箭头
            ("classDiagram\nA ==> B\n", 2),                     # 未知语句
            ("classDiagram\nclass A {\n    +int x\n", 2),       # 块未闭合指首行
            ("classDiagram\nclass A {\n    +int (\n}\n", 3),    # 方法名非法
            ("classDiagram\nclass A {\n    +foo( int\n}\n", 3), # 括号未闭合
            ("classDiagram\nnamespace Foo {\n}\n", 2),          # 不支持明示
            ("classDiagram\nclass Shape <<interface>>\n"
             "class Shape <<abstract>>\n", 3),                  # annotation 冲突
            ('classDiagram\nA "" *-- B\n', 2),                  # 基数空引号
            ("classDiagram\nclass A {\n    +count$ int\n}\n", 3),  # $ 不在尾
            ("classDiagram\nAnimal\n", 2),                      # 裸类名不合法
        ]
        for text, line_no in cases:
            with self.assertRaises(ClassError, msg=text) as ctx:
                parse_class(text)
            self.assertEqual(ctx.exception.line_no, line_no, text)
            self.assertIn(f"第{line_no}行", str(ctx.exception))


class TestExport(unittest.TestCase):
    def test_mermaid_roundtrip_full(self):
        dg = parse_class(FULL)
        out = dg.to_mermaid()
        dg2 = parse_class(out)
        self.assertEqual(dg2.to_mermaid(), out)
        self.assertEqual(list(dg2.classes), list(dg.classes))
        self.assertEqual(dg2.classes["Circle"].members[4].static, True)
        self.assertEqual(dg2.classes["Shape"].annotation, "interface")

    def test_json_roundtrip_and_validation(self):
        dg = parse_class(FULL)
        data = json.loads(json.dumps(dg.to_dict(), ensure_ascii=False))
        self.assertEqual(data["kind"], "class")
        dg2 = ClassDiagram.from_dict(data)
        self.assertEqual(dg2.to_mermaid(), dg.to_mermaid())
        bad = json.loads(json.dumps(data))
        bad["relationships"][0]["kind"] = "nope"
        with self.assertRaises(ValueError):
            ClassDiagram.from_dict(bad)
        bad2 = json.loads(json.dumps(data))
        bad2["relationships"][0]["dst"] = "Ghost"
        with self.assertRaises(ValueError):
            ClassDiagram.from_dict(bad2)
        with self.assertRaises(ValueError):
            ClassDiagram.from_dict({"kind": "er"})

    def test_svg_three_sections_markers_and_styles(self):
        svg = parse_class(FULL).to_svg()
        ET.fromstring(svg)  # XML 合法
        self.assertIn('class="class" data-id="Order"', svg)
        self.assertIn('data-section="attributes"', svg)
        self.assertIn('data-section="methods"', svg)
        self.assertIn("&lt;&lt;interface&gt;&gt;", svg)
        self.assertIn('data-kind="composition"', svg)
        self.assertIn('marker-diamond', svg)
        self.assertIn('fill="#334155"', svg)          # 组合实心菱形
        self.assertIn('marker-triangle', svg)         # 实现空心三角
        self.assertIn('stroke-dasharray="7,5"', svg)  # 实现虚线
        self.assertIn('text-decoration="underline"', svg)   # 静态
        self.assertIn('font-style="italic"', svg)           # 抽象/annotation
        self.assertIn('class="cardinality" data-side="src"', svg)
        self.assertIn(">1</text>", svg)
        self.assertIn(">many</text>", svg)
        self.assertIn("contains", svg)
        self.assertIn("+List&lt;LineItem&gt; items", svg)

    def test_svg_aggregation_hollow_and_association_arrow(self):
        svg = parse_class("classDiagram\nTeam o-- Player\nA --> B\n"
                          "C ..> D\nE -- F\n").to_svg()
        ET.fromstring(svg)
        self.assertIn('marker-diamond" data-kind="aggregation" '
                      'points=', svg)
        self.assertIn('marker-arrow" data-kind="association"', svg)
        self.assertIn('marker-arrow" data-kind="dependency"', svg)
        # 实线连接无标记：solid_link 不产生 marker
        self.assertNotIn('data-kind="solid_link" points', svg)

    def test_svg_escapes_injection(self):
        dg = parse_class('classDiagram\nA --> B : <script>alert(1)</script>\n'
                         'A : +String x\n')
        svg = dg.to_svg()
        ET.fromstring(svg)
        self.assertNotIn("<script>", svg)
        self.assertIn("&lt;script&gt;", svg)

    def test_markdown_embeds_mermaid(self):
        md = parse_class(FULL).to_markdown()
        self.assertTrue(md.startswith("# 类图"))
        self.assertIn("```mermaid\nclassDiagram", md)


class TestValidate(unittest.TestCase):
    def test_inheritance_cycle_reports_path(self):
        dg = parse_class("classDiagram\nA <|-- B\nB <|-- C\nC <|-- A\n"
                         "A : +int x\nB : +int y\nC : +int z\n")
        msgs = [i["message"] for i in dg.validate()]
        self.assertTrue(any("继承成环" in m and "->" in m for m in msgs), msgs)
        two = parse_class("classDiagram\nA <|-- B\nB <|-- A\n"
                          "A : +int x\nB : +int y\n")
        self.assertTrue(any("继承成环" in i["message"]
                            for i in two.validate()))
        ok = parse_class("classDiagram\nA <|-- B\nA <|-- C\n"
                         "A : +int x\nB : +int y\nC : +int z\n")
        self.assertEqual(ok.validate(), [])

    def test_self_inheritance_isolated_empty_duplicate(self):
        dg = parse_class("classDiagram\nA <|-- A\nA : +int x\nA : +int x\n"
                         "class Lonely {\n    +int y\n}\nclass Empty\n"
                         "Empty --> A\n")
        msgs = [i["message"] for i in dg.validate()]
        self.assertTrue(any("自继承" in m for m in msgs), msgs)
        self.assertTrue(any("Lonely" in m and "孤立" in m for m in msgs), msgs)
        self.assertTrue(any("Empty" in m and "空类" in m for m in msgs), msgs)
        self.assertTrue(any("成员 x 重复" in m for m in msgs), msgs)
        # 自继承不重复报成环
        self.assertFalse(any("继承成环" in m for m in msgs), msgs)

    def test_duplicate_method_overload_not_duplicate(self):
        dg = parse_class("classDiagram\nclass A {\n    +f(int x)\n"
                         "    +f(String x)\n    +f(int x)\n}\nA --> B\n"
                         "B : +int y\n")
        msgs = [i["message"] for i in dg.validate()]
        self.assertEqual(sum("重复" in m for m in msgs), 1, msgs)


class TestCli(unittest.TestCase):
    def test_cli_full_flow(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "in.mmd"
            src.write_text(FULL, encoding="utf-8")
            rc = cli_main(["import-mermaid", str(src),
                           "--json", str(td / "out.json"),
                           "--svg", str(td / "out.svg"),
                           "--mermaid", str(td / "out.mmd"),
                           "--md", str(td / "out.md")])
            self.assertEqual(rc, 0)
            data = json.loads((td / "out.json").read_text(encoding="utf-8"))
            self.assertEqual(data["kind"], "class")
            ET.fromstring((td / "out.svg").read_text(encoding="utf-8"))
            self.assertIn("classDiagram",
                          (td / "out.mmd").read_text(encoding="utf-8"))
            self.assertIn("```mermaid", (td / "out.md").read_text(encoding="utf-8"))
            # JSON 回读再导出
            rc = cli_main(["export", str(td / "out.json"),
                           "--svg", str(td / "again.svg"),
                           "--mermaid", str(td / "again.mmd")])
            self.assertEqual(rc, 0)
            self.assertEqual((td / "again.mmd").read_text(encoding="utf-8"),
                             (td / "out.mmd").read_text(encoding="utf-8"))
            self.assertEqual(cli_main(["info", str(td / "out.json")]), 0)
            self.assertEqual(cli_main(["info", str(src)]), 0)

    def test_cli_rejects_dot_direction_routing_layout(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "in.mmd"
            src.write_text(FULL, encoding="utf-8")
            self.assertEqual(cli_main(["import-mermaid", str(src),
                                       "--dot", str(Path(td) / "x.dot")]), 2)
            self.assertEqual(cli_main(["import-mermaid", str(src),
                                       "--direction", "LR"]), 2)
            self.assertEqual(cli_main(["import-mermaid", str(src),
                                       "--routing", "elbow"]), 2)
            self.assertEqual(cli_main(["export", str(src),
                                       "--layout", "LR"]), 2)

    def test_cli_validate_and_illegal_input_exit_codes(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            cycle = td / "cycle.mmd"
            cycle.write_text("classDiagram\nA <|-- B\nB <|-- A\n"
                             "A : +int x\nB : +int y\n", encoding="utf-8")
            self.assertEqual(cli_main(["validate", str(cycle)]), 1)
            bad = td / "bad.mmd"
            bad.write_text("classDiagram\nA --x B\n", encoding="utf-8")
            self.assertEqual(cli_main(["validate", str(bad)]), 2)
            self.assertEqual(cli_main(["import-mermaid", str(bad)]), 2)
            good = td / "good.mmd"
            good.write_text("classDiagram\nA <|-- B\nA : +int x\nB : +int y\n",
                            encoding="utf-8")
            self.assertEqual(cli_main(["validate", str(good)]), 0)


if __name__ == "__main__":
    unittest.main()
