# 更新日志

## 未发布优化 - 2026-12-30（小优化，不升版本号）
- 新增 Mermaid 类图 classDiagram 支持（此前短板：只支持 flowchart+sequenceDiagram+erDiagram）：新模块 diagramcore/classdiagram.py，纯标准库自写解析/渲染；竞品由 muse 联网搜索（goingstellar.ro、magzdown.com、miaoyan.app、catalog.almost-anything.io、mermaid-drawing.com、mermaidviewer.net），详见 RESEARCH.md 本轮节
- 解析：class 声明/成员块、冒号式 `Name : member` 逐行加成员、可见性 +公开/-私有/#保护/~包、有括号=方法 `name(args) 返回类型`/无括号=属性 `类型 名字`（可带 `= 默认值`）、尾 `$` 静态/尾 `*` 抽象、泛型 `List~T~`（类名也可带 ~T~）、annotation 三种写法（块内 `<<interface>>`、`class Shape <<interface>>`、`<<interface>> Shape`，冲突报错）、八种关系双向写法（<|-- 继承/*-- 组合/o-- 聚合/--> 关联/-- 实线/..> 依赖/<|.. 实现/.. 虚线及反向）、两端基数引号、关系标签、direction TB/BT/LR/RL、%% 注释、关系中首次出现自动建类后声明补成员不挪顺序；未知语句/非法箭头/块未闭合/namespace·note·classDef 等不支持语句报错带行号，不静默吞
- 导出：规范化 Mermaid 回写（往返保类顺序/成员/可见性/静态抽象/泛型/关系/基数/标签/注释/annotation）、SVG（类框三段类名+annotation/属性区/方法区，静态下划线、抽象斜体、空心三角/实心·空心菱形/箭头标记、虚实线、基数文字在两端、标签、文本转义防注入、XML 合法）、JSON（kind=class，可回读再导出）、Markdown 内嵌 Mermaid
- CLI：import-mermaid 自动识别 classDiagram（--svg/--mermaid/--json/--md 任选，--dot/--direction/--routing 对类图报错退出非 0，与时序/ER 一致，direction 是图内语句）；export/info/validate 同样识别类图 JSON 与文本，非法输入退出码 2 并报行号；validate 查孤立类/无成员空类/重复成员（重载不同参数不算重复）/继承环（报环路径）/自继承；info 统计类数/成员数（属性·方法）/关系数/annotation 数
- 新增 tests/test_class.py 23 个测试（八种关系双向/基数标签/块式+冒号式成员/可见性静态抽象泛型/annotation/direction 注释往返/12 例报错行号/SVG 关键元素与转义/JSON 往返/validate 继承环·孤立·重复/CLI 全流程）；全量测试 79 -> 102 个
- 自我使用：临时目录真跑含接口实现/组合/聚合/继承/泛型/基数的商城类图 CLI 全流程（导入→JSON/SVG/Mermaid/Markdown→回写再导入往返一致→JSON 回读再导出一致→info/validate 通过→非法箭头与 --dot 报错退出码 2），SVG XML 合法

## 未发布优化 - 2026-12-29（小优化，不升版本号）
- 时序图补 box 分组参与者 + rect 高亮区（此前短板，核实确认未实现）：竞品由 muse 联网搜索转交（Mermaid 时序图 mdedit.ai/mermaid/sequence-diagram、projects.halit.org、aeromarkdown.app、markko.app、flowgraph.studio；PlantUML simplify-software.org、alphadoc.plantuml.com、nexodesign.net、pdf.plantuml.net），详见 RESEARCH.md 本轮节；纯标准库自写，不抄竞品代码
- box：`box [颜色] 标签 … end`，颜色支持命名色/rgb()/rgba()/#hex（分量越界报错带行号），标签可缺省；嵌套规则明示——box 只能写在顶层（不能套 box/rect/loop 等块）、box 内只能声明 participant/actor（放消息/Note/块/autonumber 报错指行）、成员须在 box 内首次声明（已声明/已出现的参与者不能再入组）；未闭合 end 报错指 box 首行
- rect：`rect [颜色] [标签] … end`（裸 rect/只有标签/命名色/rgb/rgba/#hex 均可），可与 loop/alt 等块互相嵌套、rect 可套 rect；未闭合报错指 rect 首行
- 往返不丢：规范化 Mermaid 回写保 box 标签/颜色/成员顺序与 rect 颜色/标签/嵌套；JSON 新增 boxes 字段（旧 JSON 无此字段仍可读，回读校验成员存在/不重复/顺序连续/颜色合法，rect 颜色同样校验）；SVG box 框住成员参与者列（半透明填充+标签，空组虚线框）、rect 横贯列宽半透明背景（rgb/命名色/#hex 透明度 0.35，rgba 用自带透明度）+标签，文本转义、XML 合法；validate 查空 box/空 rect；CLI info 统计 box 分组数、rect 高亮区数并列成员
- 新增 tests/test_sequence.py 8 个测试（box 解析顺序/颜色变体/空组、rect 嵌套、JSON 往返与旧格式兼容及非法 JSON、SVG 元素与转义、15 例报错行号、空 rect 校验、CLI 全流程+info）；全量测试 71 -> 79 个
- 自我使用：临时目录真跑含双 box+rect 的时序图 CLI（导入→SVG/Mermaid/JSON→info/validate→非法 box 内消息报错退出码 2），回写往返一致、SVG XML 合法

## 未发布优化 - 2026-12-28（小优化，不升版本号）
- 新增 Mermaid ER 图 erDiagram 支持（此前短板：只支持 flowchart+sequenceDiagram）：新模块 diagramcore/er.py，纯标准库自写解析/渲染；竞品由 muse 联网搜索（Mermaid 官方 erDiagram 文档 mermaid.js.org、miaoyan.app、magzdown.com、getmd.ma、schemadrawer.com），详见 RESEARCH.md
- 解析：关系行 `USER ||--o{ POST : writes`、两端 crow's foot 基数（|o/o| 零或一、|| 恰一、}o/o{ 零或多、}|/|{ 一或多，外侧最大值内侧最小值左右镜像）、`--` identifying 实线/`..` non-identifying 虚线、属性块 `ENTITY { type name PK/FK/UK "comment" }`（type 可含 ()/[] 如 varchar(255)/string[]、多键 PK, FK 逗号分隔）、实体别名 `ENTITY["显示名"]`、direction TB/BT/LR/RL、%% 注释、标签含空格需引号与空标签 ""、LINE-ITEM 式连字符实体名；未知语句/非法基数/属性块未闭合/非法键报错带行号，不静默吞
- 导出：规范化 Mermaid 回写（往返保实体顺序/别名/属性/基数/虚实/标签/注释）、SVG（实体框+属性行含键标记、关系线虚实区分、两端基数文字标注如 `o{ 0..*`、标签、文本转义防注入、XML 合法）、JSON（kind=er，可回读再导出）、Markdown 内嵌 Mermaid
- CLI：import-mermaid 自动识别 erDiagram（--svg/--mermaid/--json/--md 任选，--dot/--direction/--routing 对 ER 图报错退出非 0，与时序图一致）；export/info/validate 同样识别 ER 的 JSON 与文本，非法输入退出码 2 并报行号；validate 查无主键实体/孤立实体/重复属性/重复关系，FK 指向哪张表 erDiagram 语法判定不了，明示 info 未做此项检查不假装
- 新增 tests/test_er.py 25 个测试（基数全集/虚实线/属性键与注释/别名顺序/方向注释往返/报错行号/SVG 关键元素与转义/JSON 往返/validate/CLI 全流程）；全量测试 46 -> 71 个
- 自我使用：临时目录真跑含属性/别名/虚实线/多对多的 ER 图 CLI 全流程（导入→JSON/SVG/Mermaid/Markdown→JSON 回读再导出→info/validate→非法输入报错），往返一致、SVG XML 合法

## 未发布优化 - 2026-12-27（小优化，不升版本号）
- 新增 Mermaid 时序图 sequenceDiagram 支持（此前短板：只支持 flowchart 子集）：新模块 diagramcore/sequence.py，纯标准库自写解析/渲染
- 解析：participant/actor 别名与首次出现顺序（未声明按首次出现、后声明补别名不挪位）、8 种箭头（->> -->> -> --> -x --x -) --)）、自消息、activate/deactivate 与箭头后 +/-、Note left of/right of/over（含 over A,B）、loop/alt/else/opt/par/and/critical/option/break 嵌套块、autonumber（含起始/步长）、%% 注释与空行；未知语句/缺 end/else·and·option 无匹配块/deactivate 未激活等报错带行号，不静默吞
- 导出：规范化 Mermaid 回写（往返保参与者顺序/箭头/块结构/注释与 Note 文字）、SVG（参与者框与 actor 小人区分、生命线、激活条、消息虚实线与叉/开放箭头区分、标签、autonumber 编号、Note 框、块框标签与分隔线、文本转义防注入）、JSON（kind=sequence，可回读再导出）、Markdown 内嵌 Mermaid
- CLI：import-mermaid 自动识别 sequenceDiagram（--svg/--mermaid/--json/--md 任选，--dot/--direction/--routing 对时序图报错退出非 0）；export/info/validate 同样识别时序图 JSON 与文本，非法输入退出码 2 并报行号
- 新增 tests/test_sequence.py 17 个测试（别名顺序/8 箭头/自消息/激活/Note/嵌套块/autonumber/报错行号/SVG 关键元素与转义/Mermaid 与 JSON 往返/CLI 全流程）；全量测试 29 -> 46 个
- 自我使用：临时目录真跑含 alt/loop/note/autonumber 的登录时序图 CLI 全流程（导入→JSON/SVG/Mermaid/Markdown→JSON 回读再导出→info/validate→非法输入报错），往返一致、SVG XML 合法

## 未发布优化 - 2026-12-23（助手二，不升版本号）
- 调研：广搜 draw.io/Excalidraw/Mermaid/PlantUML/Lucidchart/Miro/Graphviz/tldraw/ProcessOn/Visio/FigJam/Whimsical/yEd/D2/ELK 等，详见 RESEARCH.md
- 修复 Mermaid 丢边：subgraph 分组、`<-->` 双向、`A --> B & C` 多目标此前会被跳过/误解析
- Mermaid 扩围：BT/RL 方向、梯形/双圆/旗形、`@{shape}`、classDef/class/style 填色、圆头/叉头/隐形/虚线无箭头/粗线无箭头边、分号与行尾注释
- 编辑：撤销/重做、复制节点、搜索、填充色板、网格吸附、缩放平移/适应视图、快捷键、对齐/等距分布（核心 API）
- 布局：重心法减少连线交叉、各层居中、长标签自动扩宽与多行换行
- 导出：SVG 正交折线走线+连线裁剪+自环弧线+标签白底、Graphviz DOT、Markdown 内嵌 Mermaid；JSON v2（分组/走线，兼容 v1）
- 新增 5 个内置模板（登录/审批/订单/CI-CD/缺陷修复）与图校验（孤儿/判断分支/环/不可达/重复边/自环），CLI 新增 template/validate 子命令与友好报错
- 测试 12 -> 29 个全过；CLI 全流程真跑、GUI Xvfb 冒烟通过

## v1.0.0 - 2026-12-22
- 首版：节点连线编辑 + 10 种形状库 + 拖动/改名/连线模式/删除确认
- 分层自动布局（TD/LR，环安全）
- SVG 导出、Mermaid flowchart 子集导入导出、JSON 保存
- CLI（demo/import-mermaid/export/info）+ tkinter GUI
- 无广告、无会员；纯标准库
