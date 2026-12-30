# 小狗流程图 puppy-diagram v1.0.0

无广告、无会员、无捆绑。纯标准库 + tkinter，中文界面。

## 功能
- 节点连线编辑：13 种形状库点击添加（矩形/圆角/菱形/椭圆/圆形/体育场形/圆柱/平行四边形/六边形/子程序/梯形/双圆/旗形）、拖动移动（网格吸附）、双击改文字、连线模式点两节点连线（可加标签）、删除需确认、复制节点、填充色板、搜索定位
- 撤销/重做（Ctrl+Z/Y）、滚轮缩放、右键拖动画布平移、适应视图、方向键微移、Ctrl+D 复制
- 自动布局：分层布局（重心法减少连线交叉、各层居中、长标签自动扩宽换行，TD/LR/BT/RL 四方向，有环不死循环）
- 分组/泳道：Mermaid subgraph 导入导出、SVG/GUI 分组虚线框、DOT cluster
- 内置模板：登录/审批（带分组）/电商下单/CI-CD/缺陷修复，一键起步再改
- 图校验：孤立节点、判断分支不足、环路、不可达、重复边、自环、空文字
- 导出 SVG（直线/正交折线走线、连线裁剪到形状边框、自环弧线、标签白底、多行文字、文本转义防注入）、Graphviz DOT、Markdown（内嵌 Mermaid）
- Mermaid 导入导出：flowchart 子集（四方向、13 形状、10 种边含双向/圆头/叉头/隐形、|标签|、-- 标签 -->、链式、A --> B & C 多目标、subgraph、classDef/class/style 填色、@{shape} 新语法、分号多语句）
- Mermaid 时序图 sequenceDiagram（CLI，import-mermaid 自动识别）：participant/actor 别名与首次出现顺序、box 分组参与者（`box [颜色] 标签 … end`，命名色/rgb/rgba/#hex；只能顶层、内只能声明 participant/actor、成员须首次声明）、rect 高亮区（`rect [颜色] [标签] … end`，可与块互嵌、rect 套 rect）、8 种箭头（->>/-->>/->/-->/ -x/--x/-)/--)）、自消息、activate/deactivate 与箭头后 +/-、Note left/right/over（含 over A,B）、loop/alt/else/opt/par/and/critical/option/break 嵌套块、autonumber（含起始/步长）、%% 注释保留；未知语句/缺 end/分隔词无匹配块/box 内放消息报错带行号。导出规范化 Mermaid 往返（box/rect 不丢）、SVG（参与者框/actor 小人、box 框住成员列带标签、rect 半透明背景带标签、生命线、激活条、虚实线与叉/开放箭头、编号、Note 框、块框+分隔线、文本转义）、JSON（可回读再导出，含 boxes）、Markdown；info 统计 box/rect 数
- Mermaid ER 图 erDiagram（CLI，import-mermaid 自动识别）：关系行两端 crow's foot 基数（|o/o| 零或一、|| 恰一、}o/o{ 零或多、}|/|{ 一或多）、`--` identifying 实线/`..` non-identifying 虚线、属性块（type 可含 varchar(255)/string[]，PK/FK/UK 多键逗号分隔、"注释"）、实体别名 `ENTITY["显示名"]`、direction TB/BT/LR/RL、%% 注释保留、标签含空格需引号/空标签 ""；未知语句/非法基数/属性块未闭合/非法键报错带行号。导出规范化 Mermaid 往返、SVG（实体框+属性行含键标记、虚实线、两端基数标注、标签、文本转义）、JSON（kind=er，可回读再导出）、Markdown；validate 查无主键/孤立实体（FK 指向哪张表语法判定不了，明示未查）
- Mermaid 类图 classDiagram（CLI，import-mermaid 自动识别）：class 声明/成员块、冒号式 `Name : member` 逐行加成员、成员可见性（+公开/-私有/#保护/~包）、有括号=方法 `name(args) 返回类型`/无括号=属性 `类型 名字`（可带 `= 默认值`）、尾 `$` 静态/尾 `*` 抽象、泛型 `List~T~` 显示为 List<T>（类名也可带 ~T~）、annotation（块内 `<<interface>>`、`class Shape <<interface>>`、`<<interface>> Shape` 均可）、八种关系双向写法（<|-- 继承/*-- 组合/o-- 聚合/--> 关联/-- 实线/..> 依赖/<|.. 实现/.. 虚线，及 --|>、--*、--o、<--、<..、..|> 反向）、两端基数引号 `Order "1" *-- "many" LineItem : contains`、direction TB/BT/LR/RL、%% 注释保留、类在关系中首次出现自动建类后声明补成员不挪顺序；未知语句/非法箭头/块未闭合报错带行号。导出规范化 Mermaid 往返、SVG（类框三段：类名+annotation/属性区/方法区，静态下划线、抽象斜体、继承/实现空心三角、组合实心菱形、聚合空心菱形、关联/依赖箭头、虚实线区分、基数与标签、文本转义）、JSON（kind=class，可回读再导出）、Markdown；validate 查孤立类/空类/重复成员/继承环（报环路径）/自继承，info 统计类/成员/关系/annotation 数
- JSON 保存/打开（v2 含分组与走线，兼容 v1 旧文件）

## 用法
```bash
python puppy_diagram.py            # 打开 GUI
python puppy_diagram.py demo       # CLI 演示
python puppy_diagram.py import-mermaid in.mmd --json out.json --svg out.svg --dot out.dot --md out.md --routing elbow
python puppy_diagram.py import-mermaid seq.mmd --json seq.json --svg seq.svg --mermaid seq.out.mmd   # sequenceDiagram 自动识别（时序图不支持 --dot/--direction/--routing）
python puppy_diagram.py export seq.json --svg seq.svg --mermaid seq.mmd   # 时序图 JSON 回读再导出
python puppy_diagram.py import-mermaid er.mmd --json er.json --svg er.svg --mermaid er.out.mmd --md er.md   # erDiagram 自动识别（ER 图不支持 --dot/--direction/--routing）
python puppy_diagram.py export er.json --svg er.svg --mermaid er.mmd   # ER 图 JSON 回读再导出
python puppy_diagram.py validate er.mmd   # ER 图查无主键/孤立实体
python puppy_diagram.py import-mermaid cls.mmd --json cls.json --svg cls.svg --mermaid cls.out.mmd --md cls.md   # classDiagram 自动识别（类图不支持 --dot/--direction/--routing）
python puppy_diagram.py export cls.json --svg cls.svg --mermaid cls.mmd   # 类图 JSON 回读再导出
python puppy_diagram.py validate cls.mmd   # 类图查孤立/空类/重复成员/继承环/自继承
python puppy_diagram.py export out.json --svg out.svg --mermaid out.mmd --layout LR
python puppy_diagram.py template list
python puppy_diagram.py template approval --json out.json --svg out.svg
python puppy_diagram.py validate out.json   # 有警告时退出码 1
python puppy_diagram.py info out.json
python -m unittest discover -s tests -v
python build.py                    # PyInstaller onefile 打包（需 pip install pyinstaller）
```

## 诚实短板
- 不是 draw.io：无图层/多页/协同/云存储/海量图标库；折线走线是正交折线，不做避障智能绕行
- Mermaid 支持 flowchart + sequenceDiagram + erDiagram + classDiagram 四个子集：状态图/甘特图等其他图种、嵌套子图的独立方向、linkStyle/classDef 样式等不支持；类图不支持 namespace/note/classDef/cssClass/link（遇到报错指行）、类名不能带连字符、SVG 网格排布不做智能避线（关系线可能交叉穿框）、成员默认值只作文字保留不求值；时序图不支持 create/destroy 参与者、links/菜单链接、参与者别名中的特殊符号，box/rect 标签以命名色单词开头会被认作颜色（如 `box Red Team` = 颜色 red + 标签 Team）；ER 图 SVG 用基数文字标注（|| 1、o{ 0..*）而非图形化 crow's foot 爪形、网格排布不做智能避线，FK 只标键不写目标表所以校验判定不了 FK 指向是否存在；时序图、ER 图与类图都只有 CLI 导入导出、GUI 里不能编辑
- SVG 是静态图，不内嵌可编辑数据；无 PNG/PDF 导出（可用 DOT 交给 Graphviz 转）
- GUI 未在真实 Windows/macOS 设备验证（仅 Linux Xvfb 无头冒烟）
