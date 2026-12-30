import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from diagramcore.core import (Diagram, History, TEMPLATES, demo_diagram,
                              make_template, parse_mermaid)
from diagramcore.cli import main as cli_main

class TestMermaidExtended(unittest.TestCase):
    def test_subgraph_groups_roundtrip(self):
        dg = parse_mermaid('flowchart TD\nsubgraph G["组一"]\nA[甲] --> B[乙]\nend\nB --> C\n')
        self.assertEqual(dg.groups, {"G": "组一"})
        self.assertEqual(dg.nodes["A"].group, "G")
        self.assertEqual(dg.nodes["C"].group, "")
        dg2 = parse_mermaid(dg.to_mermaid())
        self.assertEqual(dg2.groups, {"G": "组一"})
        self.assertEqual(dg2.nodes["B"].group, "G")
        self.assertIn("组一", dg.to_svg())
        self.assertIn("cluster_G", dg.to_dot())

    def test_ampersand_and_bidir_not_dropped(self):
        dg = parse_mermaid("flowchart TD\nA <--> C\nA --> D & E\nX & Y --> Z\n")
        pairs = {(e.src, e.dst, e.style) for e in dg.edges}
        self.assertIn(("A", "C", "bidir"), pairs)
        self.assertIn(("A", "D", "arrow"), pairs)
        self.assertIn(("A", "E", "arrow"), pairs)
        self.assertIn(("X", "Z", "arrow"), pairs)
        self.assertIn(("Y", "Z", "arrow"), pairs)

    def test_new_edge_styles(self):
        dg = parse_mermaid("flowchart TD\nA --o B\nA --x C\nA -.- D\nA === E\nA ~~~ F\nA ----> G\n")
        styles = {e.dst: e.style for e in dg.edges}
        self.assertEqual(styles, {"B": "circle", "C": "cross", "D": "dottedline",
                                  "E": "thickline", "F": "invisible", "G": "arrow"})
        dg2 = parse_mermaid(dg.to_mermaid())
        self.assertEqual({e.dst: e.style for e in dg2.edges}, styles)
        self.assertIn("marker-start", parse_mermaid(
            "flowchart TD\nA <--> B\n").to_svg())

    def test_new_shapes_and_at_syntax(self):
        dg = parse_mermaid('flowchart TD\nA[/梯形\\] --> B(((终止)))\n'
                           'C>旗形] --> D@{shape: cyl, label: "数据库"}\n')
        self.assertEqual(dg.nodes["A"].shape, "trapezoid")
        self.assertEqual(dg.nodes["B"].shape, "doublecircle")
        self.assertEqual(dg.nodes["C"].shape, "flag")
        self.assertEqual((dg.nodes["D"].shape, dg.nodes["D"].label), ("cylinder", "数据库"))
        dg2 = parse_mermaid(dg.to_mermaid())
        self.assertEqual(dg2.nodes["A"].shape, "trapezoid")
        self.assertEqual(dg2.nodes["B"].shape, "doublecircle")

    def test_classdef_and_style_fill(self):
        dg = parse_mermaid("flowchart TD\nclassDef hot fill:#f9c\n"
                           "A[甲]:::hot --> B[乙]\nstyle B fill:#0f0\n")
        self.assertEqual(dg.nodes["A"].fill, "#f9c")
        self.assertEqual(dg.nodes["B"].fill, "#0f0")
        dg2 = parse_mermaid(dg.to_mermaid())
        self.assertEqual(dg2.nodes["A"].fill, "#f9c")

    def test_bt_rl_direction_layout(self):
        dg = parse_mermaid("flowchart BT\nA --> B\n"); dg.layout()
        self.assertGreater(dg.nodes["A"].y, dg.nodes["B"].y)
        dg = parse_mermaid("flowchart RL\nA --> B\n"); dg.layout()
        self.assertGreater(dg.nodes["A"].x, dg.nodes["B"].x)

    def test_semicolons_and_comments(self):
        dg = parse_mermaid("flowchart TD\nA --> B; B --> C %% 注释\n")
        self.assertEqual(len(dg.edges), 2)

class TestEditing(unittest.TestCase):
    def test_history_undo_redo(self):
        dg = demo_diagram(); h = History(); n0 = len(dg.nodes)
        h.push(dg); dg.add_node("新")
        dg = h.undo(dg); self.assertEqual(len(dg.nodes), n0)
        dg = h.redo(dg); self.assertEqual(len(dg.nodes), n0 + 1)
        self.assertIsNone(History().undo(dg))

    def test_duplicate_search_align_distribute_snap(self):
        dg = Diagram()
        a = dg.add_node("处理订单", x=13, y=27)
        b = dg.duplicate_node(a.id)
        self.assertNotEqual(a.id, b.id); self.assertEqual(b.label, "处理订单")
        self.assertEqual(set(dg.search("订单")), {a.id, b.id})
        c = dg.add_node("x", x=300, y=90)
        dg.align([a.id, b.id, c.id], "top")
        self.assertEqual(len({dg.nodes[i].y for i in (a.id, b.id, c.id)}), 1)
        dg.distribute([a.id, b.id, c.id], "x")
        centers = sorted(dg.nodes[i].x + dg.nodes[i].w / 2 for i in (a.id, b.id, c.id))
        self.assertAlmostEqual(centers[1] - centers[0], centers[2] - centers[1])
        dg.snap_all(20)
        self.assertTrue(all(n.x % 20 == 0 and n.y % 20 == 0 for n in dg.nodes.values()))

    def test_validate_reports_problems(self):
        dg = parse_mermaid("flowchart TD\nA([开始]) --> B{判断?}\nB --> C[完]\nD[孤儿]\nE --> F\nF --> E\n")
        codes = {i["code"] for i in dg.validate()}
        self.assertIn("orphan", codes); self.assertIn("decision", codes)
        self.assertIn("cycle", codes); self.assertIn("unreachable", codes)
        self.assertEqual(demo_diagram().validate(), [])

    def test_layout_centers_layers_and_fits_long_label(self):
        dg = parse_mermaid("flowchart TD\nA[这是一个非常非常长的节点标签文字需要自动扩宽处理] --> B[左]\nA --> C[右]\n")
        dg.layout()
        self.assertGreater(dg.nodes["A"].w, 200)
        mid = (dg.nodes["B"].x + dg.nodes["C"].x + dg.nodes["C"].w) / 2
        self.assertAlmostEqual(dg.nodes["A"].x + dg.nodes["A"].w / 2, mid, delta=2)

    def test_barycenter_reduces_crossing_order(self):
        # 声明顺序故意交叉：A1->B2, A2->B1，重心法应把 B 层重排为 B2,B1
        dg = parse_mermaid("flowchart TD\nR --> A1\nR --> A2\nA1 --> B2\nA2 --> B1\n")
        layers = dg.layout()
        self.assertEqual(layers[-1], ["B2", "B1"])

    def test_svg_elbow_selfloop_wrap(self):
        dg = parse_mermaid("flowchart TD\nA[第一行<br/>第二行] --> B[乙]\nB --> B\n")
        dg.layout()
        svg = dg.to_svg(routing="elbow")
        self.assertIn("<polyline", svg); self.assertIn("<tspan", svg)
        self.assertIn("第一行", svg); self.assertIn("第二行", svg)
        with self.assertRaises(ValueError): dg.to_svg(routing="nope")

    def test_dot_and_markdown_export(self):
        dg = make_template("approval")
        dot = dg.to_dot()
        self.assertIn("digraph", dot); self.assertIn("cluster_STAFF", dot)
        md = dg.to_markdown()
        self.assertIn("```mermaid", md); self.assertIn("subgraph", md)

    def test_templates_all_valid_and_layout(self):
        for name in TEMPLATES:
            dg = make_template(name)
            self.assertGreater(len(dg.nodes), 3, name)
            self.assertFalse([i for i in dg.validate() if i["level"] == "warn"], name)
        with self.assertRaises(ValueError): make_template("nope")

    def test_json_v2_groups_routing_and_v1_compat(self):
        dg = make_template("approval"); dg.edge_routing = "elbow"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.json"; dg.save(p); dg2 = Diagram.load(p)
        self.assertEqual(dg2.groups, dg.groups)
        self.assertEqual(dg2.edge_routing, "elbow")
        old = Diagram.from_dict({"title": "旧", "nodes": [
            {"id": "N3", "label": "甲"}], "edges": []})
        self.assertEqual(old.add_node("乙").id, "N4")  # seq 恢复不撞 id

class TestCli(unittest.TestCase):
    def test_cli_template_validate_export(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self.assertEqual(cli_main(["template", "list"]), 0)
            self.assertEqual(cli_main(["template", "login", "--json", str(d / "a.json"),
                                       "--dot", str(d / "a.dot"), "--md", str(d / "a.md"),
                                       "--svg", str(d / "a.svg"), "--routing", "elbow"]), 0)
            self.assertTrue(all((d / f).exists() for f in
                                ("a.json", "a.dot", "a.md", "a.svg")))
            self.assertEqual(cli_main(["validate", str(d / "a.json")]), 0)
            self.assertEqual(cli_main(["info", str(d / "a.json")]), 0)
            bad = d / "bad.mmd"; bad.write_text("flowchart TD\nA[甲]\nB[孤儿]\n", encoding="utf-8")
            self.assertEqual(cli_main(["validate", str(bad)]), 1)
            self.assertEqual(cli_main(["export", str(d / "missing.json")]), 2)

if __name__ == "__main__":
    unittest.main()
