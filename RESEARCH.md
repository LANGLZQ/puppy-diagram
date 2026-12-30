# 调研：小狗流程图

方法：网络 + GitHub 方向搜索（browser.search 多查），只学思路、自己写代码，不复制任何项目代码/图标/素材。许可证合规：未复用第三方代码。

## 搜了谁、每家抽什么、落地了什么

| 对象 | 抽的优点（思路） | 落地 |
|---|---|---|
| draw.io / diagrams.net（Apache-2.0，形状库+拖拽连线+多格式导出，文件存本地） | 左侧形状库、拖形状、连线跟随、双击改字、导出 SVG、本地文件不绑账号 | 形状库点击添加、拖动、双击改名、连线模式、SVG 导出、JSON 本地保存 |
| Mermaid（MIT，diagram as code，GitHub 原生渲染 flowchart） | 文本即图：`A[矩形]-->B{菱形}`、方向 TD/LR、边标签 `\|是\|`、形状括号语法 | Mermaid flowchart 子集导入导出（形状/方向/四种边/标签/链式） |
| Excalidraw（MIT，手绘风白板，JSON 场景格式，SVG/PNG 导出） | 轻量画布、开放 JSON 格式、本地优先 | JSON 作为可编辑源格式、画布直观编辑（不做手绘风/协同） |
| PlantUML / D2 / Graphviz（文本绘图、自动布局） | 自动布局省去手动摆位 | 分层自动布局（拓扑分层） |

## 没做什么及理由
- 图层/多页/UML/BPMN/云图标库/Visio 导入：draw.io 的长尾，v1 先把流程图主线做真
- 实时协同、云存储：需服务端，与本地优先定位不符
- Mermaid 全语法（子图/样式/时序/ER 等）：只做 flowchart 子集并诚实标注，跳过不支持行不崩溃
- PNG/PDF 导出：标准库无光栅渲染，SVG 已覆盖贴文档主场景

## 2026-12-23 优化轮调研（助手二，browser.search 8 轮）

搜索轮次：①中文榜单「2026 流程图工具推荐 draw.io/Excalidraw/Mermaid/Lucidchart 横评」(CSDN)；②英文榜单 best flowchart software 2026 (Serplark/dev.to/Listopedia/cysoro，含 Lucidchart/Miro/Visio/FigJam/Whimsical/Creately/SmartDraw/EdrawMax 价格与定位)；③GitHub 开源榜 (excalidraw/excalidraw ~137k★ MIT、tldraw ~51k★、jgraph/drawio Apache-2.0、Drawnix、AFFiNE、yEd)；④Mermaid flowchart 语法速查 (themarkdowner/flowgraph.studio/mermaidviewer：subgraph、`<-->`/`--o`/`--x`/`~~~`、梯形/双圆/不对称形、`@{shape:}` 新形状、classDef/`:::`、`A --> B & C`)；⑤国产 ProcessOn/亿图 (泳道/模板社区/AI 生成/多格式导入导出/历史版本)；⑥diagram-as-code 对比 PlantUML/Graphviz DOT/D2/Structurizr/Kroki (DOT 互通、容器分组、布局引擎可选)；⑦draw.io 快捷键/编辑器文档 (Ctrl+Z/Y 撤销重做、复制粘贴/duplicate、网格吸附、缩放平移、查找替换、图层)；⑧分层布局算法 (ELK/dagre/yEd/Graphviz dot 的 Sugiyama：破环→分层→重心法减少交叉→坐标分配、居中对齐、正交走线)。

| 对象 | 抽的优点（思路） | 本轮落地 |
|---|---|---|
| draw.io/diagrams.net、Visio、Lucidchart | 撤销/重做、复制、网格吸附、缩放平移、查找、颜色样式、模板、连接线不穿形状 | History 快照撤销重做、复制节点、网格+吸附、滚轮缩放/右键平移/适应视图、搜索定位、填充色板、连线裁剪到形状边框+折线(正交)走线 |
| Excalidraw、tldraw、Miro、FigJam、Whimsical | 无限画布缩放平移、快捷键、开放 JSON、便签式快速上手 | 画布缩放平移+快捷键(Del/Ctrl+D/Z/Y/方向键微移)、JSON 仍为源格式 |
| Mermaid（MIT） | subgraph 分组、`&` 多目标、双向/圆头/叉头/隐形边、梯形/双圆/旗形、`@{shape}`、classDef/style 填色、BT/RL 方向 | 全部补进解析+导出往返（此前 subgraph 被跳过、`<-->`/`&` 会丢边，已实测复现） |
| PlantUML、Graphviz DOT、D2 | 文本互通生态、容器/分组、脚本生成图 | 新增 DOT 导出、Markdown(```mermaid) 导出、分组框 SVG 渲染 |
| ProcessOn、亿图 EdrawMax、Creately、SmartDraw | 模板库一键起步、泳道/分组表达责任边界、校验交付 | 内置 5 个中文模板(登录/审批/订单/CI-CD/缺陷修复)、分组=泳道雏形、图校验报告(孤儿/环/判断分支不足/不可达/自环/重复边) |
| ELK/dagre/yEd/Graphviz dot | Sugiyama 重心法减少连线交叉、层居中、节点按文字自适应尺寸 | layout 增加重心法上下扫掠排序+各层居中+长标签自动扩宽/换行 |
| Lucidchart/ProcessOn 的数据校验与版本 | 交付前检查、历史回溯 | validate() + CLI validate 命令、撤销历史 |

没做及理由：实时协同/云存储/AI 生成（需服务端/模型，与本地优先不符）、PNG/PDF 光栅导出（标准库无渲染器，SVG+DOT+Markdown 已覆盖贴文档）、Visio .vsdx 导入（专有格式复杂）、海量图标库/图层多页（长尾，先把流程图主线做深）。只学思路自写代码，未复制任何项目代码/图标/素材；许可证合规。

## 2026-12-27 优化轮调研（Mermaid 时序图，竞品由 muse 联网搜索提供）

本轮短板：Mermaid 只支持 flowchart 子集，sequenceDiagram 完全不支持。逐家列名与学到的语法要点：

| 对象 | 学到的要点 | 本轮落地 |
|---|---|---|
| Mermaid 官方时序图文档（mermaid.js.org） | sequenceDiagram 首行；participant/actor + as 别名、未声明参与者按首次出现顺序；消息箭头 ->> 实线箭头（请求）、-->> 虚线箭头（回复）、->/--> 无箭头、-x/--x 叉（失败）、-)/--) 开放箭头（异步）；自消息 A->>A；activate/deactivate 及箭头后 +/-；Note left of/right of/over A / over A,B；loop/alt+else/opt/par+and/critical+option/break 块可嵌套、每块须 end；autonumber 给消息编号 | 全部落地：diagramcore/sequence.py 解析+规范化回写+SVG 渲染+JSON，CLI import-mermaid 自动识别；未知语句/缺 end/分隔词无匹配块报错带行号 |
| mdedit.ai | 在线 Markdown/Mermaid 编辑预览的时序图语法覆盖（参与者别名、块与 Note 的常见写法） | 对照校验解析覆盖面：别名、Note 三种位置、嵌套块均有测试 |
| projects.halit.org | Mermaid 时序图示例集合（激活、autonumber、alt/loop 组合写法） | 对照自检用例：登录时序图含 alt/loop/note/autonumber 全流程真跑 |
| aeromarkdown.app | Markdown 编辑器内嵌 Mermaid 时序图渲染（箭头虚实、actor 区分的呈现方式） | SVG 区分实线/虚线、叉/开放箭头、actor 小人与 participant 框 |
| markko.app | Markdown/Mermaid 预览工具的时序图呈现（块框标签、分隔线、Note 框样式） | SVG 块框带 kind[标签] 页签、else/and/option 虚线分隔、Note 黄框 |

只学语法与呈现思路、自己写代码，未复制任何项目代码/图标/素材；许可证合规。没做及理由：box 参与者分组、create/destroy、links 菜单链接（长尾，先把主流语法做真并严格报错）、GUI 编辑时序图（先 CLI 导入导出）、ER/类图等其他图种（后续轮次）。

## 2026-12-28 优化轮调研（Mermaid ER 图，竞品由 muse 联网搜索提供）

本轮短板：Mermaid 只支持 flowchart + sequenceDiagram，erDiagram 完全不支持。逐家列名与学到的语法要点：

| 对象 | 学到的要点 | 本轮落地 |
|---|---|---|
| Mermaid 官方 erDiagram 文档（mermaid.js.org） | erDiagram 首行；关系行 `USER ||--o{ POST : writes`；两端 crow's foot 基数：外侧最大值、内侧最小值，左右镜像（\|o/o\| 零或一、\|\| 恰一、}o/o{ 零或多、}\|/\|{ 一或多）；`--` identifying 实线、`..` non-identifying 虚线；属性块 `ENTITY { type name PK/FK/UK "comment" }`，type 可含 ()/[]（varchar(255)、string[]），多键逗号分隔（PK, FK）；实体别名 `ENTITY["显示名"]`；direction TB/BT/LR/RL；%% 注释；标签含空格需引号、空标签 "" | 全部落地：diagramcore/er.py 解析+规范化回写+SVG 渲染+JSON（kind=er），CLI import-mermaid 自动识别；未知语句/非法基数/属性块未闭合/非法键报错带行号 |
| miaoyan.app | 在线 Markdown/Mermaid 编辑预览的 ER 图语法覆盖（关系行、属性块常见写法） | 对照校验解析覆盖面：基数全集、属性键与注释均有测试 |
| magzdown.com | Markdown/Mermaid 工具的 ER 图示例与呈现（实体框+属性行、关系标签） | SVG 实体框标题+属性行+键标记、关系标签白底 |
| getmd.ma | Markdown 编辑器内嵌 Mermaid ER 图渲染（虚实线区分、基数呈现方式） | SVG identifying 实线 / non-identifying 虚线、两端基数文字标注（|| 1、o{ 0..*） |
| schemadrawer.com | 数据库 schema 绘图工具的实体/属性/主键外键呈现思路 | validate 查无主键实体、孤立实体；FK 只标键无目标表、语法判定不了指向是否存在，明示 info 不假装查过 |

只学语法与呈现思路、自己写代码，未复制任何项目代码/图标/素材；许可证合规。没做及理由：图形化 crow's foot 爪形标记（先用基数文字标注，信息等价且不易误读）、classDef/linkStyle 样式、GUI 编辑 ER 图（先 CLI 导入导出）、类图/状态图等其他图种（后续轮次）。

## 2026-12-29 优化轮调研（时序图 box 分组 + rect 高亮，竞品由 muse 联网搜索转交）

本轮短板：核实 sequence.py 后确认 box 分组参与者、rect 高亮区、create/destroy participant 均未实现，本轮做 box+rect。逐家列名与学到的语法要点（来源为 muse 转交的联网搜索结果）：

| 对象 | 学到的要点 | 本轮落地 |
|---|---|---|
| Mermaid 时序图（mdedit.ai/mermaid/sequence-diagram、projects.halit.org、aeromarkdown.app、markko.app、flowgraph.studio） | participant/actor 别名、autonumber、activate/deactivate 与 +/-、Note left/right/over A,B、loop/alt/else/opt/par/and/critical/break/rect/box 块须 end、box 分组参与者（`box 颜色 标签` 包住 participant 声明）、create participant 中途创建 | box 落地：`box [颜色] 标签 … end`（命名色/rgb/rgba/#hex），顶层限定、内只能声明 participant/actor、成员首次声明，SVG 框住成员列带标签；rect 落地：`rect [颜色] [标签] … end` 半透明背景带标签，可与块互嵌、rect 套 rect；两者 Mermaid/JSON 往返不丢、未闭合报错指首行 |
| PlantUML（simplify-software.org、alphadoc.plantuml.com、nexodesign.net、pdf.plantuml.net） | participant 类型 actor/boundary/control/entity/database/queue、autonumber 起始步长、alt/opt/loop/par/group、note、==分隔==、...延迟... | 对照确认本项目已有 actor/autonumber 起始步长/alt/opt/loop/par/note；group 分组思路与 Mermaid box 对应，本轮以 Mermaid box 语法落地（本项目输入格式是 Mermaid） |

只学语法与呈现思路、自己写代码，未复制任何项目代码/图标/素材；许可证合规。没做及理由：create/destroy participant（Mermaid 中途创建/销毁参与者，涉及生命线起止渲染，留后续轮次）、PlantUML 的 boundary/control/entity/database/queue 参与者类型与 ==分隔==/...延迟...（非 Mermaid 语法，本项目不收）、links 菜单链接（长尾）。已知取舍：box/rect 标签以命名色单词开头会被认作颜色（如 `box Red Team` 解析为颜色 red、标签 Team，与 Mermaid 颜色优先写法一致）；box 成员须首次声明（已出现的参与者不能事后入组，保证回写顺序不挪位）。

## 2026-12-30 优化轮调研（Mermaid 类图，竞品由 muse 联网搜索提供）

本轮短板：Mermaid 只支持 flowchart + sequenceDiagram + erDiagram，classDiagram 类图完全不支持。逐家列名与学到的语法要点（来源为 muse 转交的联网搜索结果）：

| 对象 | 学到的要点 | 本轮落地 |
|---|---|---|
| goingstellar.ro | class 块成员、有括号=方法无括号=属性、可见性 +公开/-私有/#保护/~包、$ 静态下划线、* 抽象斜体、泛型 List~T~ 画作 List<T>、八种关系箭头、基数引号写在所描述端、<<annotation>> 第一行 | 全部落地：diagramcore/classdiagram.py 解析+规范化回写+SVG（静态下划线/抽象斜体/泛型显示 <>）+JSON（kind=class），CLI import-mermaid 自动识别 |
| magzdown.com | 冒号式逐行成员 `ClassName : member`、返回类型在右括号后空格、组合=部分不能独立存在 vs 聚合=可独立 | 冒号式成员与块式等价、后声明补成员不挪顺序；组合实心菱形/聚合空心菱形在 SVG 与 info 中区分标注 |
| miaoyan.app | 类一经命名或出现在关系中即存在、direction LR 布局、A <|-- B 与 B --|> A 同义 | 关系中首次出现自动建类；direction TB/BT/LR/RL；八种关系双向写法等价解析（标记端语义：三角指父类/接口、菱形在整体端） |
| catalog.almost-anything.io | classDiagram 建模对象结构 vs erDiagram 建模表结构 | 与已有 erDiagram 分开成独立模块/JSON kind，validate 针对类语义查继承环/自继承/孤立/空类/重复成员 |
| mermaid-drawing.com、mermaidviewer.net | 类图语法速查、<<interface>>/<<abstract>>/<<enumeration>> 标注 | annotation 支持块内、`class Shape <<interface>>`、`<<interface>> Shape` 三种写法，SVG 类名上方斜体呈现，info 统计 annotation 数 |

八种关系（双向）：<|-- 继承（三角指父类）、*-- 组合（实心菱形在整体端）、o-- 聚合（空心菱形）、--> 关联、-- 实线连接、..> 依赖、..|> 实现（三角+虚线）、.. 虚线连接；反向写法 --|>、--*、--o、<--、<..、<|.. 等同义。

只学语法与呈现思路、自己写代码，未复制任何项目代码/图标/素材；许可证合规。没做及理由：namespace 分组、note for 类注释、classDef/cssClass/link 样式链接（长尾，遇到报错指行不静默吞）、GUI 编辑类图（先 CLI 导入导出，与时序/ER 一致）、SVG 智能避线布局（先网格排布，关系线可能交叉）、状态图等其他图种（后续轮次）。
