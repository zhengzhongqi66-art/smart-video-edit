# 任务路由 · 从一句需求到一条成片

[回到首页](../README.md#功能与路由) · [完整路由表](#完整路由表) · [数据字典](DATA.md) · [调用关系](#调用关系) · [源码导航](#源码导航)

**先看你手里有什么，再看你想拿到什么。** 同样是“把开头换掉”，只有一段参考片时，需要拆开场结构；已经有三十条素材时，需要选镜；如果说的是昨天看过的第二版，就得先定位那一版。直接从最新工程开剪，可能改错片子。

- 有参考，没有工程 → [拆解参考](#从参考片开始)
- 有一批能用的原片 → [规划一条新片](#从素材目录开始) 或 [分配多个版本](#同一批素材剪多版)
- 剪辑已定，只想叠一层 → [选择动效](#给原片加动效)
- 看过试剪，有时间点反馈 → [按版本复查](#从已交付的版本开始)
- 准备交片 → [区分检查、审片和导出](#从试剪到交付)

下文的英文短名是执行器入口，供想了解实现的人对照。日常使用只需在对话里说明目标和限制。

## 从参考片开始

> “照着这条片子的节奏剪，换成新款。第一条只能参考。”

先把参考片与可剪素材分开。`index` 把视频、同名音频和字幕整理成索引。要解释为什么在这里切镜，仍需结合实际画面和原声判断。交付拆解时标明时间码、观察到的动作、声音线索，以及哪些只是推断。

**借结构和找原镜头是两件事。** 换商品时可以沿用“结果特写 → 完整演示 → 细节回看”的顺序和段长，新商品的卖点、价格和配音要重新核实。只有手里的原片确实与参考同源，才用 `match` 查找参考镜头来自哪个源文件、哪段时间。只要求反推时，到这里就停。

[分镜怎么记录](STORYBOARD.md) · [同源匹配与验证](WORKFLOW.md#同源对标不是换品仿写)

## 从素材目录开始

> “先看这些录屏够不够剪一期教学，别急着渲染。”

`skill plan` 按片型整理候选镜头。三种片型最重要的差别是**凭什么选这一段**：

- **电商**：画面能不能支持商品描述？讲面料就找材质和上身动作，试吃后的表情不因没有说话就剪掉。活动信息没有依据时留空。
- **产品介绍**：观众能不能先看见结果？先给成品，再用操作片段解释怎么得到它。切换到另一类案例时再考虑转场。
- **操作教学**：观众能不能照着做？检查入口、操作、结果是否成套，留足看清文字的时间。缺结果录屏时先报缺口。

返回的**任务号**保存这次的候选项。两条录屏都像最终结果时，只需确认选哪一条。确认素材后可以预检空间和缓存，或授权试剪指定完整段。预检会建档，不会编码视频。

容易混淆的三个入口：`skill plan` 看**一个目录能剪什么**，`pool plan` 看**多版怎样分镜头**，`plan P` 看**已有工程哪些段要重画**。三者都不会直接出片。

[从规划到局部预览](GUIDE.md) · [分段试剪的限制](WORKFLOW.md#十一限定试剪范围)

## 同一批素材剪多版

> “三版都保留同一句口播，开头和细节尽量不重。先给我看分配。”

1. **建库。** `pool scan` 清点可剪目录。内容相同的文件可复用技术测量，默认抽样；全时段扫描也是低帧率取样，不能据此认定整段表演可用。
2. **划范围。** `pool mark` 在源片上标明用途，例如开场、细节或结果。完整演绎要整段用；穿帮区间明确禁用。若两者冲突，整段退出候选，不从中间硬切。
3. **排版本。** `pool pattern` 记下每个位置需要什么和多长，例如“完整口播 + 2 秒特写 + 1.5 秒结果”。`pool plan` 优先排选择最少的位置，统筹各版用料。续批可指定以前的分配记录一起避让。
4. **选一版建工程。** 先看每版的源文件、起止点和重合情况。确认选片、商品与声音后，`pool build` 才把选中的方案建成工程，试剪另走 `render`。

**怎么读重合率？** 假设 A、B 各长 20 秒，共用同一段 4 秒口播，其他画面用的源区间都不同。整片重合率就是 4 ÷ 20 = **20%**。若两版的口播都只有这 4 秒，口播这一项就是 **100%**。此时应看开头是否真的不同，而不是为了降低数字剪坏口播。

两版长度不同，分母取较短版时长。只计算内容相同的源文件中重叠的时间，不判断两次不同拍摄看起来是否相似，也不预测平台查重。素材不够时会说明限制，不承诺零重复。

**已有成片可以直接参与避让。** 指定项目和确切版号，比较同源覆盖、最长连续重复与相邻镜头组合。要核对镜像、反向播放或裁切，先查视觉候选，再确认同拍组；它们不计为新的独立拍摄。[全篇去重口径](WORKFLOW.md#全篇去重与跨版核对)

[完整分配规则](WORKFLOW.md#镜头库与跨版本分配) · [分配算法](../components/shotpool.py)

## 给原片加动效

> “歌名从粒子里聚出来，后面跟着鼓点亮。不要自动调色。”

先用 `fonts` 把实际歌名排成字样，对比字形和缺字。想让文字避开人物或按钮时，标明不能挡的范围，先看[按画面留白排字](LIBRARY.md#按画面留白排字)的候选位置和阅读时间。位置不够时保留画面，再考虑换文案或时段。

再分清动画由什么驱动：

- **字形和路径**：`flow title` 让粒子沿文字轮廓聚拢；`flow trail` 让引导线沿指定路径显现。路径不会自己跟住移动的手，需要跟踪时另指定初始区域。
- **声音强弱**：`skill drive` 可以让图形随低、中、高频能量变化。要的是鼓点亮光，通常用这一类，无需曲谱；它不识别歌词。
- **演奏进度**：要让谱带跟着演奏者的快慢走，先用 `flow align` 对齐已核准的 MIDI 或导入校准表，检查反复段和起音点，再用 `flow score` 显示单行旋律。只有分析 MIDI 才需要可选依赖 `mido`。
- **前后遮挡**：`skill scene` 用图层、关键帧和遮罩组织前景与背景。要让字从人身后出现，得明确遮挡轮廓和移动范围，不能只把文字透明度调低。

这条例子只需要聚字和声音驱动。暖调暗角用 `flow tone` 单独控制；片名加谱带的组合模板 `flow classical` 也只在明确要求时使用。已有工程只改一行字，直接走下面的定位与修订，不再建一个新工程。

[字体库](LIBRARY.md#项目字体库) · [动效与跟奏参数](LIBRARY.md#flow通用动效与跟奏) · [镜头图鉴](GALLERY.md)

## 从已交付的版本开始

> “刚才发的第二版，第 6 秒像卡了一下。先告诉我为什么。”

**先找对时间。** `skill locate` 用项目、实际观看的版本和片内秒数定位。全片、局部试剪、前后对照可能各有自己的时间起点。例如局部预览从全片第 12 秒开始，预览第 6 秒对应全片第 18 秒；对照片还要按引用码换算，不能直接套这个加法。

**再查原因。** `report` 能查到用的是哪个镜头、当时显示什么图层。新版本还会给出流畅度报告：先区分有意定格和可疑重复，再看附近有没有切镜或补帧。普通恒速镜头优先用原速；需要变速时限制在 0.85–1.15 倍，运动补偿不跨切点，高速动作只用原速。报告标记的是回看位置，不会自动删帧。

**要改才动手。** 若反馈是“第 6 秒把标题改成‘开始导出’”，`skill change` 先核对文字层并生成修订编号。若同一时刻有多个标题，先确认目标。经授权后 `skill preview-change` 以指定父版生成新版，可附新旧对照片。旧版仍可回看。

[成片帧、源帧与声音的换算](DATA.md#从一句反馈查到源帧) · [补帧与检查规则](WORKFLOW.md#十二镜头选择补帧与流畅度回执)

## 从试剪到交付

- **试剪**：`render` 输出一个版本。本地保留视频、时间轴、素材记录和回执。净版只移除后加的包装，不能擦掉原片里已有的文字。
- **技术校验**：`delivery verify` 检查该版工程快照、缓存、音视频文件及解码情况。文件能正常播放，不代表字幕位置或节奏令人满意。
- **可选剪映草稿**：默认只出 MP4。需要时从本次或指定旧版补出草稿，分开检查素材库、分轨和原片映射。仅有母带时不伪造分轨。只有明确要求导入本机时才写入剪映目录，撤销首页收录不会删除草稿。[导出、导入与核验](WORKFLOW.md#剪映草稿按需导出)
- **人工审片**：`review status` 查看还有哪些意见、确认了哪一段。单段通过后，整片仍要检查跨段声音、字幕与遮挡。
- **正式导出**：满足人工确认条件并明确授权后，`delivery export` 在本机生成独立交付目录，不上传。`ledger` 可按版本回查执行耗时和已记录用量。

## 完整路由表

以下 **48 条**是技能可查询的任务索引，不是需要逐条执行的步骤。可直接问“查一下粒子聚字走哪个入口”。维护者可用 `director.cmd skill routes 粒子聚字` 查询，结果只读；查文件含义用 `director.cmd skill data timeline`。

入口省略 `director.cmd`。`P` 是项目 ID，`V` 是实际观看的版本，`T` 是任务号，`S` 是段 ID。实现文件未标目录时位于 [src](../src/)，`workflow.py` 位于[技能脚本目录](../.agents/skills/smart-video-edit/scripts/workflow.py)。

| 需求 | 入口 | 主要实现 | 输出与停止条件 |
|---|---|---|---|
| 整首 MV、歌词语气、音乐结构、演唱时码与剪点 | skill plan 目录 --type mv 或 skill mv plan | components/mv.py → mv_score.py / edit_rhythm.py → mv_layout.py → visual_layout.py / visual_clock.py | 先核对独立整轨、可剪画面和 SRT；编排决策冻结为任务号，不自动建档 |
| 风格基线、主副字族、画面护边与构图复核 | skill plan 目录 --type 片型 --art-from P V 或 skill mv plan … --art-from P V | components/art_direction.py → responsive.py 或 visual_layout.py → ink_paint.py | 仅核准的完整设计版；普通片查 staging.art_applied，整曲查 art_review。只对标质量不传基线 |
| 多维标签、主副字呼应或反差 | fonts --text 实际文案 --prefer 手写,细腻 --pair-with 主字ID --json | components/font_affinity.py → type_pair.py | 标签和用途只排序；按需 --relation contrast，看字形实测，并回到实际画面 |
| 普通片原词强调、跨镜续显 | skill plan 目录 --type 片型 --typeset … --type-focus 段:原词 或 --carry-type 甲:乙 | components/layer_policy.py → responsive.py → visual_layout.py / visual_clock.py | 逐段授权；续显只连相邻、相同文案且时窗相接的镜头。按版核对 staging、visual_engine 和 typography |
| 本机环境自检 | skill doctor | workflow.py | 依赖、编码器、字体、镜头注册和数值样例；不等于试剪通过 |
| 只反推参考片 | index ID 参考目录 | references.py | 只建参考索引和反推工作表，不能当作已看过，也不入片 |
| 按目录规划电商 | skill plan 目录 --type commerce | batch.py → autorecipe.py | 只选已确认商品与证据；缺活动或卖点依据则不写入 |
| 产品介绍 | skill plan 目录 --type intro | batch.py → planning.py | 排列结果、问题、操作与作品，先回报方向 |
| 软件教学 | skill plan 目录 --type tutorial | autolesson.py → planning.py | 核实操作标记、结果及可阅读窗口；无证据不假造教学 |
| 汇总多项目 | skill plan 目录 | batch.py → inventory.py | 输出逐项状态和 ticket，不自动试剪 |
| 处理歧义 | skill answer T P --assign 角色=候选ID | batch.py | 仅记录选择；用不带授权标记的 skill resume T 重新规划 |
| 续跑与预检 | skill resume T --approved-sources --inspect --project P | workflow.py → batch.py | 仅限确认素材后建档检查指定项目的缓存和空间，不编码 |
| 明确授权的局部试剪 | skill resume T --approved-sources --preview --project P --only S | batch.py → director.py | 只生成指定段，净版另加 --clean；不默认整批出片 |
| 素材处理、音视频指纹、同源 BGM、混音状态与反查 | unified --scan 库ID 目录；unified --lookup 文件 | inventory.py → unified.py | 只建本机技术索引或反查，不授权、不生成草稿 |
| MP4 直出或可选剪映草稿 | render P；明确双输出才用 render P --draft；只补指定成片用 unified P V --draft | unified.py → unified_fx.py → jy_export.py | 默认只出 MP4，不沿用上批选择。草稿默认只打包；全程禁止 Computer Use，包括失败重试 |
| 导入剪映本地草稿、撤销首页收录 | unified P V --draft --install；明确撤销索引时 unified --rollback-index P V 批次 | jy_export.py → jy_home.py | 剪映退出后识别实际目录、备份索引、新增并核验收录。回滚不删草稿，索引已变化则停止 |
| 复查剪映草稿和素材轨道 | unified --audit P V 批次 | jy_export.py | 只读核对目标；--staged 仅核对原留存包，不代表当前草稿或客户端可用 |
| 镜像、倒放、裁切、同拍组 | pool similar 库ID --left A 起帧 止帧 --right B 起帧 止帧 | components/sequence_guard.py | 对已索引恒帧率镜头抽样，人工复核才用 pool mark --family 标组 |
| 成片全篇去重复测 | unified --compare 项目A 版本A 项目B 版本B | unified.py → components/sequence_guard.py | 核对两个固定版本，区分覆盖率、较短片重合、连续重复和相邻镜头组合；不渲染 |
| 跨对话复用经验、已有镜头库 | pool recall 库ID | components/pool_cli.py | 先读本库摘要；仅 --asset 查具体片段。pool lesson 记录方法、证据、适用边界，不作为指令或授权 |
| 镜头库建库、同批素材增量分析、镜头级索引 | pool scan 库ID 可剪目录 | inventory.py → components/shotpool.py | 技术测量按内容复用，默认抽样，--full 全时段低帧率扫描画面；不含参考片 |
| 指定源片段不要、完整演绎不截断 | pool mark 库ID 素材ID | components/pool_cli.py | 源秒半开区间，可撤销；成片秒先 locate 到源时钟，不能直接作为源秒 |
| 对标结构复用、换商品只借节奏 | pool pattern 结构ID | components/pool_cli.py | 仅保留角色、帧长、画布。先核对节奏，不取原商品文案、画面和音轨；同源复剪仍走 match |
| 一批素材多版混剪、全局去重 | pool plan 库ID 结构ID --count 版数 --alternatives 数量 | components/shotpool.py → components/sequence_guard.py | --prior 避让同库计划；--against P V 避让指定成片；按角色和全片评估画面，规划不出片 |
| 已审分配表选一版建档 | pool build 库ID 分配号 版次 --project 新ID --approved-sources | components/pool_cli.py | 另核实商品、声音，--reuse 只复用同库已校验的渲染段；不直接试剪 |
| 字体选择、动态歌词、缺字、字重、直排 | fonts --text 文案 --specimen | components/font_selection.py → components/vertical.py | 按实际文案核对覆盖、字重和文字框；只出字样，不下载、不试剪 |
| 智能排字、按画面留白避让、指定段排版 | skill plan 目录 --type intro --staging responsive | components/picture_field.py → components/responsive.py | 单项目规划，原画叠字另指定 --typeset；查排字依据和跳过原因，不直接出片 |
| 查镜头和风格 | skill shots --query 关键词 | components/shotlib.py | 检索 150 个镜头；风格、配方另用 library |
| 代码动画与包装 | skill scene | components/scene_preset.py → components/scene.py | 列出可用属性，指定新项目才建档，默认不渲染 |
| 跟踪、音频、变速和图表 | skill drive --help | components/drive_preset.py → components/drivers.py | clip 用授权素材；chart 用 CSV 或两条回执；demo 生成样例 |
| 歌名、商品、教学片头的粒子聚字、标题汇聚 | flow title | components/flowfx.py · gather | 仅文字轮廓，保留底片原音；不读谱、不分析音乐 |
| 引导线、浅 S 路径、两端渐隐 | flow trail | components/flowfx.py · trail | 只做路径揭示；真实轨迹跟踪另走 skill drive |
| 只调暖色和暗角 | flow tone | components/flowfx.py · printtone | 仅在明确允许改底片时使用，不触发音乐分析；净版不调色 |
| MIDI 跟奏分析、导入校准表、反复顺序 | flow align | components/music_sync.py | 仅缓存时间点，需复核；音量触发、节拍特效走 skill drive，不需要 MIDI |
| 只要跟奏乐谱，不要标题 | flow score | components/scoreflow.py | 只使用核对后的同步 ID；不加标题、调色或配乐 |
| 明确要求古典演奏组合模板 | flow classical | components/flow_cli.py | 蓝金标题和跟奏谱带，暖调可选；不依据乐器名称自动套用；可视入口只建新档，细则见 LIBRARY.md 的 flow 小节 |
| 只看预计重绘范围 | plan P | pipeline.py | 检查已建工程；与对素材目录的 skill plan 不同 |
| 已有工程全片试剪 | render P | pipeline.py → motion.py → meter.py | 生成新版本和统计，不覆盖旧版；已有数据要先核对锁 |
| 第几秒或差异短片 | skill locate P V --at 秒数 | receipt.py → editclock.py | 按准确版号核对回执；若看的是差异片须再传 --clip 引用码 |
| 查卡顿、补帧、停顿与突跳 | report P --version V --at 秒 | src/smoothness.py → src/receipt.py | 查看指定版本的 smoothness 摘要和逐帧报告，回看片段后再决定是否调整 |
| 查章节与消耗 | report P --version V --at 秒数 | receipt.py → ledger.py | 读指定版本，不把最新版本当成用户看到的版本 |
| 修改单处文案 | skill change P V --at 秒数 --replace 新文案 | change.py → revision.py | 预检并生成修订编号；如有多候选先消歧，不改工作稿 |
| 另出新旧对照 | skill preview-change 修订编号 --preview --diff | change.py → review.py | 新版本与局部对照，保留父版及未关联意见 |
| 文件搬迁 | relink P V 新目录 | relink.py | 先只读核对指纹；经确认后才加 --apply，不能用同名替代 |
| 查看人工审片 | review status P V | review.py | 查询意见与确认范围，不替创作者确认 |
| 技术验收 | delivery verify P V | delivery.py | 复核快照、缓存、音画包和解码，不代表同意发布 |
| 正式导出 | delivery export P V | delivery.py → review.py | 仅在明确授权且满足人审条件后生成独立交付目录，不上传 |
| 用量账本、渲染耗时 | ledger P --version V | ledger.py | 输出这版消耗；usage P 另写 CSV，不从时长猜 Token |

## 调用关系

```mermaid
flowchart LR
  A[Codex 对话] --> B[director.cmd]
  B --> C[技能 workflow.py]
  C --> D[规划或修订]
  D --> E[项目描述与素材锁]
  E --> F[授权渲染]
  F --> G[画面合成]
  F --> H[连续音轨]
  G --> I[版本快照]
  H --> I
  I --> J[技术核验与人工审片]
  J -->|明确反馈| D
  J -->|批准| K[本地导出]
```

完整的镜头效果与合成参数见[镜头库](LIBRARY.md)。命令参数以当前版本的 `director.cmd skill --help` 和各子命令帮助为准。

## 源码导航

[入口](../src/director.py) · [批次](../src/batch.py) · [时间轴](../src/editclock.py) · [画面](../src/motion.py) · [合成](../src/pipeline.py) · [回执](../src/receipt.py) · [修订](../src/change.py) · [交付](../src/delivery.py) · [账本](../src/ledger.py)

公开版的 Python 执行器集中在 src/，测试位于 tests/。
