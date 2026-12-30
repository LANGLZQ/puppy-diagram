import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from diagramcore.core import Diagram, parse_mermaid, demo_diagram, SHAPES

class TestDiagram(unittest.TestCase):
    def test_add_node_edge(self):
        dg = Diagram(); a = dg.add_node("开始", "stadium"); b = dg.add_node("处理")
        dg.add_edge(a.id, b.id, "下一步")
        self.assertEqual(len(dg.nodes), 2); self.assertEqual(dg.edges[0].label, "下一步")
    def test_bad_shape(self):
        with self.assertRaises(ValueError): Diagram().add_node("x", "nope")
    def test_remove_node_removes_edges(self):
        dg = demo_diagram(); dg.remove_node("B")
        self.assertTrue(all(e.src != "B" and e.dst != "B" for e in dg.edges))
    def test_layout_layers(self):
        dg = demo_diagram(); layers = dg.layout()
        self.assertEqual(layers[0], ["A"])
        self.assertLess(dg.nodes["A"].y, dg.nodes["B"].y)
        self.assertLess(dg.nodes["B"].y, dg.nodes["C"].y)
    def test_layout_lr_and_cycle(self):
        dg = parse_mermaid("flowchart LR\nA-->B\nB-->A\n")
        layers = dg.layout()  # 有环不死循环
        self.assertTrue(layers)
        dg2 = demo_diagram(); dg2.layout("LR")
        self.assertLess(dg2.nodes["A"].x, dg2.nodes["B"].x)
    def test_mermaid_parse_shapes_labels(self):
        dg = parse_mermaid("flowchart TD\nA([开始]) --> B{判断?}\nB -->|是| C[(数据库)]\nB -->|否| D(重试)\n")
        self.assertEqual(dg.nodes["A"].shape, "stadium")
        self.assertEqual(dg.nodes["B"].shape, "diamond")
        self.assertEqual(dg.nodes["C"].shape, "cylinder")
        self.assertEqual(dg.nodes["D"].shape, "rounded")
        self.assertEqual({e.label for e in dg.edges}, {"", "是", "否"})
    def test_mermaid_chain_and_styles(self):
        dg = parse_mermaid("flowchart TD\nA --> B --> C\nA -.-> D\nA ==> E\nA --- F\nA -- 标签 --> G\n")
        styles = {(e.src, e.dst): e.style for e in dg.edges}
        self.assertEqual(styles[("B", "C")], "arrow")
        self.assertEqual(styles[("A", "D")], "dotted")
        self.assertEqual(styles[("A", "E")], "thick")
        self.assertEqual(styles[("A", "F")], "line")
        self.assertEqual([e.label for e in dg.edges if e.dst == "G"], ["标签"])
    def test_mermaid_roundtrip(self):
        dg = demo_diagram(); text = dg.to_mermaid()
        dg2 = parse_mermaid(text)
        self.assertEqual(set(dg2.nodes), set(dg.nodes))
        self.assertEqual(len(dg2.edges), len(dg.edges))
        self.assertEqual(dg2.nodes["C"].shape, "diamond")
    def test_svg_export(self):
        svg = demo_diagram().to_svg()
        self.assertIn("<svg", svg); self.assertIn("开始", svg)
        self.assertIn("marker", svg); self.assertIn("<polygon", svg)  # 菱形
    def test_svg_escapes(self):
        dg = Diagram(); dg.add_node("<script>alert(1)</script>")
        self.assertNotIn("<script>alert", dg.to_svg())
    def test_json_roundtrip(self):
        dg = demo_diagram()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.json"; dg.save(p); dg2 = Diagram.load(p)
        self.assertEqual(len(dg2.nodes), len(dg.nodes))
        self.assertEqual(dg2.nodes["A"].label, "开始")
    def test_all_shapes_svg(self):
        dg = Diagram()
        for i, s in enumerate(SHAPES): dg.add_node(s, s, x=i * 170, y=0)
        self.assertIn("<svg", dg.to_svg())

if __name__ == "__main__":
    unittest.main()
