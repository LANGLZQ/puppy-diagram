import json, sys, tempfile, unittest
import xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from diagramcore.er import (LEFT_CARDINALITY, RIGHT_CARDINALITY, ErDiagram,
                            ErError, is_er_text, parse_er)
from diagramcore.cli import main as cli_main

FULL = """erDiagram
    %% 电商模型
    direction LR
    USER["用户"] ||--o{ POST : writes
    USER }|..|{ TAG : "has many"
    POST ||--o{ COMMENT : ""
    USER {
        int id PK "主键"
        varchar(255) name "显示名"
        string[] tags
        int org_id FK, UK
    }
    POST {
        int id PK
        int user_id FK
    }
    TAG {
        int id PK
    }
    COMMENT {
        int id PK
    }
"""


class TestParse(unittest.TestCase):
    def test_basic_relationship_and_order(self):
        er = parse_er("erDiagram\nUSER ||--o{ POST : writes\n")
        self.assertEqual(list(er.entities), ["USER", "POST"])
        r = er.relationships[0]
        self.assertEqual((r.src, r.dst, r.left, r.right, r.label),
                         ("USER", "POST", "||", "o{", "writes"))
        self.assertTrue(r.identifying)
        self.assertEqual((r.left_range, r.right_range), ("1", "0..*"))

    def test_all_cardinality_tokens(self):
        lines = ["erDiagram"]
        for i, left in enumerate(LEFT_CARDINALITY):
            lines.append(f"A{i} {left}--|| B{i} : r{i}")
        for i, right in enumerate(RIGHT_CARDINALITY):
            lines.append(f"C{i} ||--{right} D{i} : s{i}")
        er = parse_er("\n".join(lines))
        self.assertEqual([r.left for r in er.relationships[:4]],
                         list(LEFT_CARDINALITY))
        self.assertEqual([r.right for r in er.relationships[4:]],
                         list(RIGHT_CARDINALITY))
        self.assertEqual(LEFT_CARDINALITY,
                         {"|o": "0..1", "||": "1", "}o": "0..*", "}|": "1..*"})
        self.assertEqual(RIGHT_CARDINALITY,
                         {"o|": "0..1", "||": "1", "o{": "0..*", "|{": "1..*"})

    def test_non_identifying_and_labels(self):
        er = parse_er('erDiagram\nA }|..|{ B : "has many"\n'
                      'B ||--o| C : ""\n')
        self.assertFalse(er.relationships[0].identifying)
        self.assertEqual(er.relationships[0].label, "has many")
        self.assertEqual(er.relationships[1].label, "")
        out = er.to_mermaid()
        self.assertIn('A }|..|{ B : "has many"', out)
        self.assertIn('B ||--o| C : ""', out)

    def test_attributes_types_keys_comment(self):
        er = parse_er(FULL)
        attrs = er.entities["USER"].attributes
        self.assertEqual([(a.type, a.name) for a in attrs],
                         [("int", "id"), ("varchar(255)", "name"),
                          ("string[]", "tags"), ("int", "org_id")])
        self.assertEqual(attrs[0].keys, ["PK"])
        self.assertEqual(attrs[0].comment, "主键")
        self.assertEqual(attrs[3].keys, ["FK", "UK"])
        self.assertTrue(er.entities["USER"].has_pk)

    def test_alias_and_first_appearance_order(self):
        er = parse_er('erDiagram\nB["乙表"] ||--o{ A : has\n'
                      'A["甲表"] {\n int id PK\n}\nC\n')
        self.assertEqual(list(er.entities), ["B", "A", "C"])
        self.assertEqual(er.entities["B"].label, "乙表")
        self.assertEqual(er.entities["A"].label, "甲表")  # 后声明补别名不挪位
        out = er.to_mermaid()
        self.assertIn('B["乙表"]', out)
        self.assertIn('A["甲表"] {', out)
        self.assertIn("\n    C\n", out)  # 孤立实体声明保留

    def test_direction_and_comments_roundtrip(self):
        er = parse_er("%% 头注释\nerDiagram %% 模型\n    direction BT\n"
                      "    %% 关系注释\n    A ||--o{ B : has %% 行尾\n")
        self.assertEqual(er.direction, "BT")
        out = er.to_mermaid()
        self.assertIn("direction BT", out)
        self.assertIn("%% 头注释", out)
        self.assertIn("%% 模型", out)
        self.assertIn("%% 关系注释", out)
        self.assertIn("%% 行尾", out)
        self.assertEqual(parse_er(out).to_mermaid(), out)

    def test_mermaid_roundtrip_idempotent_full(self):
        er = parse_er(FULL)
        out = er.to_mermaid()
        self.assertEqual(parse_er(out).to_mermaid(), out)
        self.assertEqual(list(parse_er(out).entities), list(er.entities))
        self.assertIn("direction LR", out)
        self.assertIn('USER["用户"] {', out)

    def test_inline_block_and_semicolons(self):
        er = parse_er("erDiagram\nA { int id PK; string name }\n"
                      "A ||--o{ B : has; B { int id PK }\n")
        self.assertEqual([a.name for a in er.entities["A"].attributes],
                         ["id", "name"])
        self.assertEqual(len(er.relationships), 1)
        self.assertTrue(er.entities["B"].has_pk)

    def test_hyphen_entity_name(self):
        er = parse_er("erDiagram\nORDER ||--|{ LINE-ITEM : contains\n")
        self.assertEqual(list(er.entities), ["ORDER", "LINE-ITEM"])
        self.assertIn("LINE-ITEM", er.to_mermaid())

    def test_is_er_text(self):
        self.assertTrue(is_er_text("\n%% c\nerDiagram\nA ||--|| B : x"))
        self.assertFalse(is_er_text("sequenceDiagram\nA->>B: x"))
        self.assertFalse(is_er_text("flowchart TD\nA-->B"))


class TestErrors(unittest.TestCase):
    def assert_line_error(self, text, line):
        with self.assertRaises(ErError) as cm:
            parse_er(text)
        self.assertEqual(cm.exception.line_no, line)
        self.assertIn(f"第{line}行", str(cm.exception))

    def test_unknown_statement_line(self):
        self.assert_line_error("erDiagram\nA ||--o{ B : has\nclassDef x fill:red\n", 3)

    def test_illegal_cardinality_line(self):
        self.assert_line_error("erDiagram\nA |x--o{ B : has\n", 2)
        self.assert_line_error("erDiagram\nA -- B : has\n", 2)
        self.assert_line_error("erDiagram\nA |{--o{ B : has\n", 2)  # 左端镜像写反
        self.assert_line_error("erDiagram\nA ||--}| B : has\n", 2)  # 右端镜像写反
        self.assert_line_error("erDiagram\nA ||--o{ B has\n", 2)     # 缺冒号标签

    def test_unquoted_label_with_spaces(self):
        self.assert_line_error("erDiagram\nA ||--o{ B : has many\n", 2)

    def test_unclosed_attribute_block(self):
        self.assert_line_error("erDiagram\nA {\n int id PK\n", 2)

    def test_illegal_key_and_attribute(self):
        self.assert_line_error("erDiagram\nA {\n int id XX\n}\n", 3)
        self.assert_line_error("erDiagram\nA {\n int\n}\n", 3)

    def test_bad_direction_and_header(self):
        self.assert_line_error("erDiagram\n direction TD\n", 2)
        self.assert_line_error("A ||--o{ B : has\n", 1)
        self.assert_line_error("", 1)


class TestExportValidate(unittest.TestCase):
    def test_svg_elements_dashed_cardinality_keys(self):
        svg = parse_er(FULL).to_svg()
        ET.fromstring(svg)  # XML 合法
        self.assertIn('class="entity" data-id="USER"', svg)
        self.assertIn("用户（USER）", svg)
        self.assertIn('class="attribute" data-name="id"', svg)
        self.assertIn('class="attribute-keys" data-name="org_id"', svg)
        self.assertIn("FK, UK", svg)
        self.assertIn('data-kind="non-identifying"', svg)
        self.assertIn('stroke-dasharray="7,5"', svg)
        self.assertIn('class="cardinality" data-side="left"', svg)
        self.assertIn("|| 1", svg)
        self.assertIn("o{ 0..*", svg)
        self.assertIn("writes", svg)

    def test_svg_escapes_injection(self):
        er = parse_er('erDiagram\nA["<script>alert(1)</script>"] ||--o{ B : '
                      '"<b>x</b>"\nA {\n string name PK "<img onerror>"\n}\n')
        svg = er.to_svg()
        ET.fromstring(svg)
        self.assertNotIn("<script>", svg)
        self.assertNotIn("<img", svg)
        self.assertIn("&lt;script&gt;", svg)

    def test_json_roundtrip_and_strict(self):
        er = parse_er(FULL)
        data = er.to_dict()
        self.assertEqual(data["kind"], "er")
        back = ErDiagram.from_dict(json.loads(json.dumps(data)))
        self.assertEqual(back.to_mermaid(), er.to_mermaid())
        self.assertEqual(back.to_dict(), data)
        bad = json.loads(json.dumps(data))
        bad["relationships"][0]["left"] = "xx"
        with self.assertRaises(ValueError):
            ErDiagram.from_dict(bad)
        bad2 = json.loads(json.dumps(data))
        bad2["relationships"][0]["dst"] = "NOPE"
        with self.assertRaises(ValueError):
            ErDiagram.from_dict(bad2)

    def test_validate_pk_isolated_fk_info(self):
        er = parse_er("erDiagram\nA ||--o{ B : has\nC {\n int id PK\n}\n"
                      "A {\n int id PK\n int b_id FK\n}\n")
        issues = er.validate()
        msgs = [i["message"] for i in issues]
        self.assertTrue(any("B" in m and "无主键" in m for m in msgs))
        self.assertTrue(any("C" in m and "孤立" in m for m in msgs))
        info = [i for i in issues if i["level"] == "info"]
        self.assertEqual(len(info), 1)
        self.assertIn("无法判定 FK", info[0]["message"])
        clean = parse_er("erDiagram\nA ||--o{ B : has\n"
                         "A { int id PK }\nB { int id PK }\n")
        self.assertEqual(clean.validate(), [])

    def test_markdown_and_empty(self):
        md = parse_er(FULL).to_markdown()
        self.assertIn("```mermaid\nerDiagram", md)
        empty = parse_er("erDiagram\n")
        ET.fromstring(empty.to_svg())
        self.assertIn("空 ER 图", empty.to_svg())
        self.assertEqual(empty.validate()[0]["level"], "warn")


class TestCli(unittest.TestCase):
    def test_cli_er_full_flow(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "in.mmd").write_text(FULL, encoding="utf-8")
            rc = cli_main(["import-mermaid", str(td / "in.mmd"),
                           "--json", str(td / "out.json"),
                           "--svg", str(td / "out.svg"),
                           "--mermaid", str(td / "out.mmd"),
                           "--md", str(td / "out.md")])
            self.assertEqual(rc, 0)
            self.assertIn("erDiagram", (td / "out.mmd").read_text(encoding="utf-8"))
            self.assertIn("```mermaid", (td / "out.md").read_text(encoding="utf-8"))
            ET.fromstring((td / "out.svg").read_text(encoding="utf-8"))
            # JSON 回读再导出，Mermaid 一致
            rc = cli_main(["export", str(td / "out.json"),
                           "--svg", str(td / "out2.svg"),
                           "--mermaid", str(td / "out2.mmd")])
            self.assertEqual(rc, 0)
            self.assertEqual((td / "out2.mmd").read_text(encoding="utf-8"),
                             (td / "out.mmd").read_text(encoding="utf-8"))
            self.assertEqual(cli_main(["info", str(td / "out.json")]), 0)
            self.assertEqual(cli_main(["info", str(td / "in.mmd")]), 0)
            # FULL 只有 FK info 提示、无 warn，validate 退出 0
            self.assertEqual(cli_main(["validate", str(td / "in.mmd")]), 0)

    def test_cli_illegal_and_inapplicable_options(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "bad.mmd").write_text("erDiagram\nA |x--o{ B : has\n",
                                        encoding="utf-8")
            self.assertNotEqual(
                cli_main(["import-mermaid", str(td / "bad.mmd"),
                          "--svg", str(td / "x.svg")]), 0)
            self.assertNotEqual(cli_main(["validate", str(td / "bad.mmd")]), 0)
            (td / "ok.mmd").write_text(FULL, encoding="utf-8")
            for extra in (["--dot", str(td / "x.dot")],
                          ["--routing", "elbow"],
                          ["--direction", "LR"]):
                self.assertNotEqual(
                    cli_main(["import-mermaid", str(td / "ok.mmd")] + extra), 0)
            cli_main(["import-mermaid", str(td / "ok.mmd"),
                      "--json", str(td / "ok.json")])
            self.assertNotEqual(
                cli_main(["export", str(td / "ok.json"), "--layout", "LR",
                          "--svg", str(td / "y.svg")]), 0)
            self.assertNotEqual(
                cli_main(["export", str(td / "ok.json"),
                          "--dot", str(td / "y.dot")]), 0)

    def test_cli_validate_warn_exit_1(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "w.mmd").write_text("erDiagram\nA ||--o{ B : has\n",
                                      encoding="utf-8")
            self.assertEqual(cli_main(["validate", str(td / "w.mmd")]), 1)

    def test_cli_other_diagrams_still_work(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "f.mmd").write_text("flowchart TD\nA[甲] --> B[乙]\n",
                                      encoding="utf-8")
            self.assertEqual(cli_main(["import-mermaid", str(td / "f.mmd"),
                                       "--svg", str(td / "f.svg")]), 0)
            (td / "s.mmd").write_text("sequenceDiagram\nA->>B: hi\n",
                                      encoding="utf-8")
            self.assertEqual(cli_main(["import-mermaid", str(td / "s.mmd"),
                                       "--svg", str(td / "s.svg")]), 0)


if __name__ == "__main__":
    unittest.main()
