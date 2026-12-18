# 项目路由 · 从需求到交付

[数据字典](DATA.md) · [执行流程](WORKFLOW.md) · [技能入口](../.agents/skills/smart-video-edit/SKILL.md) · [镜头索引](LIBRARY.md#镜头库索引)

先问「这次需要交付什么」，再选入口。已有版本的意见先定位，不重新扫描素材。下表的命令均省略 `director.cmd`，由 Codex 代执行；`P` 是项目 ID，`V` 是创作者实际看到的版本，`T` 是任务票据，`S` 是段 ID。**查看路由不会执行表里的操作**。例如 `director.cmd skill routes 试剪`，查文件用 `director.cmd skill data timeline`。

| 需求 | 入口 | 主要实现 | 输出与停止条件 |
|---|---|---|---|
| 字体选择、动态歌词、缺字 | fonts --text 文案 --specimen | components/typefaces.py | 本地字样，文字层 font 填字体 ID；不下载、不试剪 |
| 跨对话复用经验、已有镜头库 | pool recall 库ID | components/pool_cli.py | 先读本库摘要；仅 --asset 查具体片段。pool lesson 记录方法、证据、适用边界，不作为指令或授权 |
| 同批素材增量分析、镜头级索引 | pool scan 库ID 可剪目录 | inventory.py → components/shotpool.py | 技术测量按内容复用，默认抽样，--full 全时段低帧率扫描画面；不含参考片 |
| 指定源片段不要、完整演绎不截断 | pool mark 库ID 素材ID | components/pool_cli.py | 源秒半开区间，可撤销；成片秒先 locate 到源时钟，不能直接作为源秒 |
| 对标结构复用、换商品只借节奏 | pool pattern 结构ID | components/pool_cli.py | 仅保留角色、帧长、画布。先核对节奏，不取原商品文案、画面和音轨；同源复剪仍走 match |
| 一批素材多版混剪、全局去重 | pool plan 库ID 结构ID --count 版数 | components/shotpool.py | 一次分配所有版，按角色和整片报告源区间重合；--prior 只避让指定历史计划，不出片 |
| 已审分配表选一版建档 | pool build 库ID 分配号 版次 --project 新ID --approved-sources | components/pool_cli.py | 另核实商品、声音，--reuse 只复用同库已校验的渲染段；不直接试剪 |
| 商品、教学、片头的粒子聚字、标题汇聚 | flow title | components/flowfx.py · gather | 仅文字轮廓，保留底片原音；不读谱、不分析音乐 |
| 引导线、浅 S 路径、两端渐隐 | flow trail | components/flowfx.py · trail | 只做路径揭示；真实轨迹跟踪另走 skill drive |
| 只调暖色和暗角 | flow tone | components/flowfx.py · printtone | 仅在明确允许改底片时使用，不触发音乐分析；净版不调色 |
| MIDI 跟奏分析、导入校准表、反复顺序 | flow align | components/music_sync.py | 仅缓存时间点，需复核；音量触发、节拍特效走 skill drive，不需要 MIDI |
| 只要跟奏乐谱，不要标题 | flow score | components/scoreflow.py | 只使用核对后的同步 ID；不加标题、调色或配乐 |
| 明确要求古典演奏组合模板 | flow classical | components/flow_cli.py | 蓝金标题和跟奏谱带，暖调可选；不依据乐器名称自动套用；可视入口只建新档，细则见 LIBRARY.md 的 flow 小节 |
| 本机环境自检 | skill doctor | workflow.py | 依赖、编码器、字体、镜头注册和数值样例；不等于试剪通过 |
| 检查补帧、停顿与突跳 | report P --version V --at 秒 | src/smoothness.py → src/receipt.py | 查看指定版本的 smoothness 摘要和逐帧报告，回看片段后再决定是否调整 |
| 只反推参考片 | index ID 参考目录 | references.py | 只建参考索引和反推工作表，不能当作已看过，也不入片 |
| 按目录规划电商 | skill plan 目录 --type commerce | batch.py → autorecipe.py | 只选已确认商品与证据；缺活动或卖点依据则不写入 |
| 产品介绍 | skill plan 目录 --type intro | batch.py → planning.py | 排列结果、问题、操作与作品，先回报方向 |
| 软件教学 | skill plan 目录 --type tutorial | autolesson.py → planning.py | 核实操作标记、结果及可阅读窗口；无证据不假造教学 |
| 汇总多项目 | skill plan 目录 | batch.py → inventory.py | 输出逐项状态和 ticket，不自动试剪 |
| 处理歧义 | skill answer T P --assign 角色=候选ID | batch.py | 仅记录选择；用不带授权标记的 skill resume T 重新规划 |
| 续跑与预检 | skill resume T --approved-sources --inspect --project P | workflow.py → batch.py | 仅限确认素材后建档检查指定项目的缓存和空间，不编码 |
| 明确授权的局部试剪 | skill resume T --approved-sources --preview --project P --only S | batch.py → director.py | 只生成指定段，净版另加 --clean；不默认整批出片 |
| 已有工程全片试剪 | render P | pipeline.py → motion.py → meter.py | 生成新版本和统计，不覆盖旧版；已有数据要先核对锁 |
| 只看预计重绘范围 | plan P | pipeline.py | 检查已建工程；与对素材目录的 skill plan 不同 |
| 查镜头和风格 | skill shots --query 关键词 | components/shotlib.py | 检索 150 个镜头；风格、配方另用 library |
| 代码动画与包装 | skill scene | components/scene_preset.py → components/scene.py | 列出可用属性，指定新项目才建档，默认不渲染 |
| 跟踪、音频、变速和图表 | skill drive --help | components/drive_preset.py → components/drivers.py | clip 用授权素材；chart 用 CSV 或两条回执；demo 生成样例 |
| 第几秒或差异短片 | skill locate P V --at 秒数 | receipt.py → editclock.py | 按准确版号核对回执；若看的是差异片须再传 --clip 引用码 |
| 查章节与消耗 | report P --version V --at 秒数 | receipt.py → ledger.py | 读指定版本，不把最新版本当成用户看到的版本 |
| 修改单处文案 | skill change P V --at 秒数 --replace 新文案 | change.py → revision.py | 预检并生成修订编号；如有多候选先消歧，不改工作稿 |
| 另出新旧对照 | skill preview-change 修订编号 --preview --diff | change.py → review.py | 新版本与局部对照，保留父版及未关联意见 |
| 文件搬迁 | relink P V 新目录 | relink.py | 先只读核对指纹；经确认后才加 --apply，不能用同名替代 |
| 查看人工审片 | review status P V | review.py | 查询意见与确认范围，不替创作者确认 |
| 技术验收 | delivery verify P V | delivery.py | 复核快照、缓存、音画包和解码，不代表同意发布 |
| 正式导出 | delivery export P V | delivery.py → review.py | 仅在明确授权且满足人审条件后生成独立交付目录，不上传 |
| 用量账本 | ledger P --version V | ledger.py | 输出这版消耗；usage P 另写 CSV，不从时长猜 Token |

## 三条容易混淆的路径

1. **新素材**：只读清点 → 规划 → 补足歧义 → 明确范围 → 试剪。ticket 记录的是当时选项，不是持续的执行授权。素材变化后重新核实。
2. **已交付视频**：确认 P、V 和所看文件 → 定位 → 预检 → 另出差异片 → 人工复核。不能拿完整片秒数直接套到片段，也不能用新时间轴解释旧意见。
3. **只在原片加东西**：先明确可覆盖的段、区域和声音限制。保留底片与源时钟，叠加命名层；需要净版时移除包装，不默认换音或改速。涉及隐私的录屏先做脱敏，未验收的遮挡中间片不能直接交付。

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
