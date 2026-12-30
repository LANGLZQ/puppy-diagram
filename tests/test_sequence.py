import io, json, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from diagramcore.sequence import (ARROWS, SequenceDiagram, SequenceError,
                                  is_sequence_text, parse_sequence)
from diagramcore.cli import main as cli_main

FULL = """sequenceDiagram
    %% 登录时序
    autonumber
    actor U as 用户
    participant W as Web 服务
    U->>+W: 登录请求
    W->>W: 校验参数
    alt 校验通过
        W-->>-U: 登录成功
    else 校验失败
        W--xU: 拒绝
    end
    loop 每分钟
        Note over U,W: 心跳检查
        U-)W: ping
    end
"""


class TestParse(unittest.TestCase):
    def test_alias_and_order_undeclared(self):
        sd = parse_sequence(
            "sequenceDiagram\nparticipant B as 乙服务\nA->>B: hi\nC-->>A: yo\n"
            "participant A as 甲\n")
        self.assertEqual(list(sd.participants), ["B", "A", "C"])  # 首次出现顺序
        self.assertEqual(sd.participants["B"].label, "乙服务")
        self.assertEqual(sd.participants["A"].label, "甲")  # 后声明补别名不挪位
        self.assertEqual(sd.participants["C"].label, "C")

    def test_actor_kind(self):
        sd = parse_sequence("sequenceDiagram\nactor U as 用户\nparticipant S\nU->>S: x\n")
        self.assertEqual(sd.participants["U"].kind, "actor")
        self.assertEqual(sd.participants["S"].kind, "participant")

    def test_all_eight_arrows(self):
        lines = ["sequenceDiagram"] + [f"A{a}B: m{i}" for i, a in enumerate(ARROWS)]
        sd = parse_sequence("\n".join(lines))
        self.assertEqual([e["arrow"] for e in sd.messages], list(ARROWS))
        out = sd.to_mermaid()
        for a in ARROWS:
            self.assertIn(f"A{a}B", out)

    def test_self_message_and_activation_signs(self):
        sd = parse_sequence(
            "sequenceDiagram\nA->>+B: req\nB->>B: 自处理\nB-->>-A: resp\n"
            "activate A\nA->>B: again\ndeactivate A\n")
        self.assertEqual(sd.messages[1]["src"], sd.messages[1]["dst"])
        self.assertEqual(sd.messages[0]["activate"], "+")
        self.assertEqual(sd.messages[2]["activate"], "-")
        kinds = [e["type"] for e in sd.events]
        self.assertIn("activate", kinds)
        self.assertIn("deactivate", kinds)
        self.assertEqual(sd.validate(), [])

    def test_notes_three_positions(self):
        sd = parse_sequence(
            "sequenceDiagram\nA->>B: x\nNote left of A: 左\nNote right of B: 右\n"
            "Note over A: 上单\nNote over A,B: 上双: 含冒号\n")
        notes = [e for e in sd.events if e["type"] == "note"]
        self.assertEqual([n["position"] for n in notes],
                         ["left of", "right of", "over", "over"])
        self.assertEqual(notes[3]["participants"], ["A", "B"])
        self.assertEqual(notes[3]["text"], "上双: 含冒号")

    def test_nested_blocks_all_kinds(self):
        sd = parse_sequence(
            "sequenceDiagram\nA->>B: x\n"
            "par 并行\n A->>B: 1\nand 另一路\n B->>A: 2\nend\n"
            "critical 关键\n A->>B: 3\noption 备选\n B->>A: 4\nend\n"
            "opt 可选\n loop 循环\n  break 中断条件\n   A->>B: 5\n  end\n end\nend\n"
            "alt 条件\n A->>B: 6\nelse 否则\n B->>A: 7\nend\n")
        starts = [e["kind"] for e in sd.events if e["type"] == "block_start"]
        divs = [e["kind"] for e in sd.events if e["type"] == "block_divider"]
        self.assertEqual(starts, ["par", "critical", "opt", "loop", "break", "alt"])
        self.assertEqual(divs, ["and", "option", "else"])
        self.assertEqual(parse_sequence(sd.to_mermaid()).to_mermaid(),
                         sd.to_mermaid())

    def test_autonumber_and_comments(self):
        sd = parse_sequence(FULL)
        self.assertIn("%% 登录时序", sd.to_mermaid())
        svg = sd.to_svg()
        self.assertIn("1. 登录请求", svg)
        self.assertIn("2. 校验参数", svg)
        sd2 = parse_sequence("sequenceDiagram\nautonumber 10 5\nA->>B: x\nB-->>A: y\n")
        self.assertIn("10. x", sd2.to_svg())
        self.assertIn("15. y", sd2.to_svg())
        self.assertIn("autonumber 10 5", sd2.to_mermaid())

    def test_blank_lines_and_trailing_comment(self):
        sd = parse_sequence(
            "\nsequenceDiagram\n\nA->>B: hi %% 行尾注\n\nB-->>A: ok\n")
        self.assertEqual(len(sd.messages), 2)
        self.assertIn("%% 行尾注", sd.to_mermaid())

    def test_errors_carry_line_numbers(self):
        cases = [
            ("flowchart TD\nA-->B\n", 1),                       # 头不对
            ("sequenceDiagram\nA->>B: x\nbogus statement here\n", 3),  # 未知语句
            ("sequenceDiagram\nloop x\nA->>B: y\n", 2),          # 缺 end 指块首行
            ("sequenceDiagram\nelse 孤儿\n", 2),                 # else 无 alt
            ("sequenceDiagram\nloop x\nelse y\nend\n", 3),       # else 在 loop 内
            ("sequenceDiagram\nand 孤儿\n", 2),                  # and 无 par
            ("sequenceDiagram\noption 孤儿\n", 2),               # option 无 critical
            ("sequenceDiagram\nend\n", 2),                       # end 无块
            ("sequenceDiagram\ndeactivate A\n", 2),              # 未激活就 deactivate
            ("sequenceDiagram\nA-->>-B: x\n", 2),                # - 但源未激活
            ("sequenceDiagram\nNote left of A,B: x\n", 2),       # left of 双人
        ]
        for src, line in cases:
            with self.assertRaises(SequenceError, msg=src) as cm:
                parse_sequence(src)
            self.assertEqual(cm.exception.line_no, line, src)
            self.assertIn(f"第{line}行", str(cm.exception))

    def test_is_sequence_text(self):
        self.assertTrue(is_sequence_text("%% c\n\nsequenceDiagram\nA->>B: x"))
        self.assertFalse(is_sequence_text("flowchart TD\nA-->B"))


class TestExport(unittest.TestCase):
    def test_mermaid_roundtrip_full(self):
        sd = parse_sequence(FULL)
        sd2 = parse_sequence(sd.to_mermaid())
        self.assertEqual(sd2.to_mermaid(), sd.to_mermaid())
        self.assertEqual(list(sd2.participants), ["U", "W"])
        self.assertEqual(sd2.participants["U"].kind, "actor")
        self.assertEqual([e["arrow"] for e in sd2.messages],
                         [e["arrow"] for e in sd.messages])

    def test_json_roundtrip(self):
        sd = parse_sequence(FULL)
        data = json.loads(json.dumps(sd.to_dict(), ensure_ascii=False))
        sd2 = SequenceDiagram.from_dict(data)
        self.assertEqual(sd2.to_mermaid(), sd.to_mermaid())
        self.assertEqual(sd2.to_svg(), sd.to_svg())
        with self.assertRaises(ValueError):
            SequenceDiagram.from_dict({"kind": "flowchart"})
        bad = sd.to_dict()
        bad["events"] = [{"type": "message", "src": "ZZ", "dst": "U",
                          "arrow": "->>", "label": ""}]
        with self.assertRaises(ValueError):
            SequenceDiagram.from_dict(bad)

    def test_svg_elements_and_escaping(self):
        sd = parse_sequence(
            "sequenceDiagram\nactor U as 用户<script>\nparticipant S\n"
            "U->>S: 请求 <b>&\"x\"</b>\nS-->>U: 回复\nS-xU: 失败\nU-)S: 异步\n"
            "U->S: 无箭头\nNote over U,S: 备注<i>\n"
            "alt 条件\n U->>S: 分支\nelse 否则\n S-->>U: 其他\nend\n")
        svg = sd.to_svg()
        self.assertIn('data-kind="actor"', svg)
        self.assertIn('data-kind="participant"', svg)
        self.assertEqual(svg.count('class="lifeline"'), 2)
        self.assertIn('data-arrow="--&gt;&gt;"', svg)  # 属性值转义后
        self.assertIn("stroke-dasharray", svg)          # 虚线回复
        self.assertIn('marker-end="url(#seq-cross)"', svg)   # 叉
        self.assertIn('marker-end="url(#seq-open)"', svg)    # 开放箭头
        self.assertIn('class="note"', svg)
        self.assertIn('class="block" data-kind="alt"', svg)
        self.assertIn("alt [条件]", svg)
        self.assertIn("else [否则]", svg)
        self.assertIn('class="block-divider"', svg)
        self.assertNotIn("<script>", svg)
        self.assertNotIn("<b>", svg)
        self.assertIn("&lt;script&gt;", svg)
        self.assertIn("&amp;", svg)

    def test_svg_activation_bar_and_self_loop(self):
        sd = parse_sequence(FULL)
        svg = sd.to_svg()
        self.assertIn('class="activation" data-participant="W"', svg)
        self.assertIn('class="block" data-kind="loop"', svg)
        self.assertIn("loop [每分钟]", svg)


class TestCli(unittest.TestCase):
    def test_cli_sequence_full_flow(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "in.mmd").write_text(FULL, encoding="utf-8")
            rc = cli_main(["import-mermaid", str(td / "in.mmd"),
                           "--json", str(td / "out.json"),
                           "--svg", str(td / "out.svg"),
                           "--mermaid", str(td / "out.mmd")])
            self.assertEqual(rc, 0)
            self.assertIn("sequenceDiagram",
                          (td / "out.mmd").read_text(encoding="utf-8"))
            self.assertIn("<svg", (td / "out.svg").read_text(encoding="utf-8"))
            # JSON 回读再导出
            rc = cli_main(["export", str(td / "out.json"),
                           "--svg", str(td / "out2.svg"),
                           "--mermaid", str(td / "out2.mmd")])
            self.assertEqual(rc, 0)
            self.assertEqual((td / "out2.mmd").read_text(encoding="utf-8"),
                             (td / "out.mmd").read_text(encoding="utf-8"))
            self.assertEqual(cli_main(["info", str(td / "out.json")]), 0)
            self.assertEqual(cli_main(["validate", str(td / "in.mmd")]), 0)

    def test_cli_illegal_input_nonzero(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "bad.mmd").write_text(
                "sequenceDiagram\nloop x\nA->>B: y\n", encoding="utf-8")
            self.assertNotEqual(
                cli_main(["import-mermaid", str(td / "bad.mmd"),
                          "--svg", str(td / "x.svg")]), 0)
            (td / "ok.mmd").write_text(FULL, encoding="utf-8")
            self.assertNotEqual(  # 时序图不支持 DOT
                cli_main(["import-mermaid", str(td / "ok.mmd"),
                          "--dot", str(td / "x.dot")]), 0)
            self.assertNotEqual(  # 时序图没有 direction
                cli_main(["import-mermaid", str(td / "ok.mmd"),
                          "--direction", "LR"]), 0)

    def test_cli_flowchart_still_works(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "f.mmd").write_text("flowchart TD\nA[甲] --> B[乙]\n",
                                      encoding="utf-8")
            self.assertEqual(cli_main(["import-mermaid", str(td / "f.mmd"),
                                       "--svg", str(td / "f.svg")]), 0)
            self.assertIn("甲", (td / "f.svg").read_text(encoding="utf-8"))


BOXRECT = """sequenceDiagram
    actor U as 用户
    box Aqua 前端组
        participant W as Web
        participant C as 缓存
    end
    box rgb(33,66,99) 后端组
        participant S as 服务
        actor D as 数据库
    end
    U->>W: 请求
    rect rgb(191, 223, 255) 关键路径
        W->>S: 调用
        W->>C: 查缓存
        alt 命中
            S-->>W: 数据
        else 未命中
            rect rgba(255, 200, 200, 0.5) 慢查询
                S->>D: 查询
            end
        end
    end
    W-->>U: 响应
"""


class TestBoxRect(unittest.TestCase):
    def test_box_parse_order_and_roundtrip(self):
        sd = parse_sequence(BOXRECT)
        self.assertEqual(list(sd.participants), ["U", "W", "C", "S", "D"])
        self.assertEqual([(b["label"], b["color"], b["members"])
                          for b in sd.boxes],
                         [("前端组", "aqua", ["W", "C"]),
                          ("后端组", "rgb(33, 66, 99)", ["S", "D"])])
        self.assertEqual(sd.participants["D"].kind, "actor")  # box 内 actor
        out = sd.to_mermaid()
        self.assertIn("box aqua 前端组\n        participant W as Web", out)
        self.assertIn("box rgb(33, 66, 99) 后端组", out)
        self.assertEqual(parse_sequence(out).to_mermaid(), out)

    def test_box_variants_no_color_hex_empty(self):
        sd = parse_sequence(
            "sequenceDiagram\nbox 只有标签\n participant A\nend\n"
            "box #ffcc00\n participant B\nend\n"
            "box 空组\nend\nA->>B: x\n")
        self.assertEqual([(b["label"], b["color"]) for b in sd.boxes],
                         [("只有标签", ""), ("", "#ffcc00"), ("空组", "")])
        out = sd.to_mermaid()
        self.assertEqual(parse_sequence(out).to_mermaid(), out)
        self.assertTrue(any("没有任何参与者" in i["message"]
                            for i in sd.validate()))

    def test_rect_nesting_and_roundtrip(self):
        sd = parse_sequence(BOXRECT)
        self.assertEqual(sd.rect_count, 2)  # rect 套 alt、alt 内再套 rect
        out = sd.to_mermaid()
        self.assertIn("rect rgb(191, 223, 255) 关键路径", out)
        self.assertIn("rect rgba(255, 200, 200, 0.5) 慢查询", out)
        self.assertEqual(parse_sequence(out).to_mermaid(), out)
        # rect 套 rect、无颜色只有标签、裸 rect
        sd2 = parse_sequence(
            "sequenceDiagram\nA->>B: x\nrect 外层\n rect red 内层\n"
            "  A->>B: y\n end\nend\nrect\n B-->>A: z\nend\n")
        self.assertEqual(sd2.rect_count, 3)
        self.assertEqual(parse_sequence(sd2.to_mermaid()).to_mermaid(),
                         sd2.to_mermaid())

    def test_box_rect_json_roundtrip_and_old_json(self):
        sd = parse_sequence(BOXRECT)
        data = json.loads(json.dumps(sd.to_dict(), ensure_ascii=False))
        sd2 = SequenceDiagram.from_dict(data)
        self.assertEqual(sd2.boxes, sd.boxes)
        self.assertEqual(sd2.to_mermaid(), sd.to_mermaid())
        self.assertEqual(sd2.to_svg(), sd.to_svg())
        old = parse_sequence(FULL).to_dict()
        del old["boxes"]  # 旧版 JSON 无 boxes 字段仍可读
        self.assertEqual(SequenceDiagram.from_dict(old).boxes, [])
        for mutate in (
                lambda d: d["boxes"][0].update(members=["ZZ"]),
                lambda d: d["boxes"][1].update(members=["W", "S"]),
                lambda d: d["boxes"][0].update(color="rgb(999,0,0)"),
                lambda d: d["events"].append(
                    {"type": "block_start", "kind": "rect",
                     "label": "x", "color": "not-a-color"})):
            bad = json.loads(json.dumps(data))
            mutate(bad)
            with self.assertRaises(ValueError):
                SequenceDiagram.from_dict(bad)

    def test_box_rect_svg_and_escaping(self):
        sd = parse_sequence(
            "sequenceDiagram\nbox Aqua 组<script>\n participant A\n"
            " participant B\nend\nrect rgb(191, 223, 255) 高亮<b>\n"
            " A->>B: x\nend\n")
        svg = sd.to_svg()
        self.assertIn('class="box" data-label="组&lt;script&gt;"', svg)
        self.assertIn('class="box-label"', svg)
        self.assertIn('class="rect" data-kind="rect"', svg)
        self.assertIn('fill="rgb(191, 223, 255)" fill-opacity="0.35"', svg)
        self.assertIn('class="rect-label"', svg)
        self.assertIn("高亮&lt;b&gt;", svg)
        self.assertNotIn("<script>", svg)
        import xml.etree.ElementTree as ET
        ET.fromstring(svg)  # XML 合法
        self.assertEqual(parse_sequence(BOXRECT).to_svg().count('class="box"'), 2)
        self.assertEqual(parse_sequence(BOXRECT).to_svg().count('class="rect"'), 2)

    def test_box_rect_errors_carry_line_numbers(self):
        cases = [
            ("sequenceDiagram\nbox 组\n participant A\n", 2),       # box 缺 end
            ("sequenceDiagram\nA->>B: x\nrect red\n A->>B: y\n", 3),  # rect 缺 end
            ("sequenceDiagram\nbox 组\n A->>B: x\nend\n", 3),       # box 内消息
            ("sequenceDiagram\nbox 组\n Note over A: x\nend\n", 3),  # box 内 Note
            ("sequenceDiagram\nbox 组\n loop x\n end\nend\n", 3),   # box 内块
            ("sequenceDiagram\nbox 组\n autonumber\nend\n", 3),     # box 内 autonumber
            ("sequenceDiagram\nloop x\n box 组\n  participant A\n end\nend\n", 3),
            ("sequenceDiagram\nbox 外\n box 内\n end\nend\n", 3),    # box 套 box
            ("sequenceDiagram\nrect red\n box 组\n  participant A\n end\nend\n", 3),
            ("sequenceDiagram\nparticipant A\nbox 组\n participant A\nend\n", 4),
            ("sequenceDiagram\nA->>B: x\nbox 组\n participant B\nend\n", 4),
            ("sequenceDiagram\nbox rgb(999, 0, 0) 组\n participant A\nend\n", 2),
            ("sequenceDiagram\nrect rgb(1, 2) x\n A->>B: y\nend\n", 2),
            ("sequenceDiagram\nrect rgba(1, 2, 3, 2) x\n A->>B: y\nend\n", 2),
            ("sequenceDiagram\nbox #12 组\n participant A\nend\n", 2),
        ]
        for src, line in cases:
            with self.assertRaises(SequenceError, msg=src) as cm:
                parse_sequence(src)
            self.assertEqual(cm.exception.line_no, line, src)

    def test_empty_rect_validate_warn(self):
        sd = parse_sequence(
            "sequenceDiagram\nA->>B: x\nrect red 空高亮\nend\n")
        self.assertTrue(any("没有任何消息" in i["message"]
                            for i in sd.validate()))

    def test_cli_box_rect_flow_and_info(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "in.mmd").write_text(BOXRECT, encoding="utf-8")
            rc = cli_main(["import-mermaid", str(td / "in.mmd"),
                           "--json", str(td / "out.json"),
                           "--svg", str(td / "out.svg"),
                           "--mermaid", str(td / "out.mmd")])
            self.assertEqual(rc, 0)
            out_mmd = (td / "out.mmd").read_text(encoding="utf-8")
            self.assertIn("box aqua 前端组", out_mmd)
            self.assertIn("rect rgb(191, 223, 255) 关键路径", out_mmd)
            self.assertEqual(parse_sequence(out_mmd).to_mermaid(), out_mmd)
            self.assertIn('class="box"',
                          (td / "out.svg").read_text(encoding="utf-8"))
            rc = cli_main(["export", str(td / "out.json"),
                           "--mermaid", str(td / "out2.mmd")])
            self.assertEqual(rc, 0)
            self.assertEqual((td / "out2.mmd").read_text(encoding="utf-8"),
                             out_mmd)
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(cli_main(["info", str(td / "out.json")]), 0)
            info = buf.getvalue()
            self.assertIn("box 分组: 2", info)
            self.assertIn("rect 高亮区: 2", info)
            self.assertIn("成员: W, C", info)


if __name__ == "__main__":
    unittest.main()
