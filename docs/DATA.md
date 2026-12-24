# 数据说明 · 从素材到成片

[项目路由](ROUTES.md) · [工作流程](WORKFLOW.md) · [回到首页](../README.md)

用 `director.cmd skill data 关键词` 查表，只读说明，不枚举私人项目。下表里的 `P` 是项目 ID，`V` 是成片版本，`R` 是一次执行的 run_id。路径以仓库根目录为基准；`@/` 表示 `projects/P/`，`V/` 表示该项目的 `versions/V/`。除第一行的通用配置外，下表的运行数据均应留在本机。

| 路径 | 内容与主键 | 写入者 | 使用边界 |
|---|---|---|---|
| library/font-facets.json | 每款字体 ID 对应多项笔形、情绪、用途、搭配建议；查询时结合原有角色、字重及文案实测 | 维护者 → fonts --json | 编辑倾向不是许可、热度或硬限制；标签缺失时不封锁字体 |
| .local/mv-plans/T.json | MV 歌词原文和时码、可剪素材路径及摘要、整曲结构、音频瞬态、排版和字体测量 | skill mv plan | 只留本机。任务号不携带建档授权，歌词、素材或编排引擎变化重做计划 |
| visual_engine 与 position.typography | 公共排版指纹来自普通项目 visual_engine 或 mv.visual_engine；普通片 visual_phase.offset 表示该层本段起点已经过的帧数 | render → report / skill locate | 按设计版快照与实际字框、重量、时间核对，不要求历史版有新字段。v1 整曲层保留 mv_phase，普通片无须 MV 模块 |
| kit.art_direction、mv.palette.reference 与 mv.art_review | 核准来源及快照和视频摘要、文种与层级统计；整曲记录采用、护边、呼语和排版复核项 | skill plan / skill mv plan → skill mv audit | 仅本机；不带入旧版逐句文案、位置和时码。普通片看 staging.art_applied，整曲看实际图层 finish，技术验证不代替审美 |
| templates/ 与 library/ | 通用片型、风格、动效、配方 | 维护者 | 可公开；不携带客户素材、活动、密钥或已确认授权 |
| .local/shot-pools/measurements/ | 内容 SHA-256、媒体类别、采样模式、分析实现、工具版本指纹 | inventory | 只存技术结果，不存文件路径、授权、角色和失败测量。丢失可重算 |
| .local/unified/ | objects 内容记录、libraries 目录快照、matches 同源配乐证据、fx 透明包装、exports/项目/版本/批次 | unified | 本地私有。manifest.json 记录 MP4、来源、音频状态及草稿，mapping.json 关联源镜头与片段。素材库和草稿引用不会授予权限，缓存文件可能被多个工程引用。 |
| .local/unified/visual/ | 内容指纹、原生帧窗口、抽样版本 → 五点视觉特征 | pool similar | 只作相似线索；同拍组在素材库另行确认。与精确文件指纹不同 |
| .local/unified/exports/P/V/批次/ | manifest.json、可选 mapping.json、staged/、目标路径与文件摘要；导入时另存 home-before.json | unified --draft；明确导入时加 --install | 可反查字幕、原片及音轨。home_indexed 仅表示索引核验。备份含其他草稿信息，只留本机。目标有改动时不覆盖，新包核对摘要，旧包只按现存证据 |
| V/project.json 中的去重依据 | segments 的 shot_role、shot_family；audio_parts 的 sha、source_start、start、frames、mix | pool build 或建项 | 画面与成片按项目帧，音频来源偏移按 48 kHz 样点。缺失偏移不作零，同拍组不替代来源指纹 |
| .local/shot-pools/indexes/ | 同库同商品按源摘要绑定角色、完整段和禁用区间，时间为源秒 [入,出) | pool scan / mark | 私人索引；改名后重扫，换内容不继承。重新分配前核对。已建工程仍需本库验证 |
| .local/shot-pools/patterns/ 与 plans/ | 前者为角色与时长骨架；后者为绑定候选快照的多版分配号，联合选优时附 sequence_review | pool pattern / plan | prior 是历史计划，against 是指定成片。selected 为各版候选下标，从零开始。计划不代表授权、出片或发布 |
| .local/shot-pools/lessons/ | 本库经验卡：范围、方法、证据、边界 | pool lesson / recall | 仅本机只作数据。不得把原文、脚本、用户素材、测试输出或真实路径加入通用发布包 |
| work/flow-cache/ | 源摘要、范围、算法版本绑定的音频特征；另按谱源、轨道、反复顺序缓存同步 ID | flow align | 本地私有；同步 ID 不含使用许可。项目保存段内事件，改外观不重跑分析 |
| references/ID/index.json | 参考片索引与分组 | index | 同目录反推与创作.md 辅助分析；不代表获得入片授权 |
| .local/skill/tickets/T.json | 任务选项、工程成员、输入指纹、智能排字的 layout_key | skill plan / resume | 内容绑定的任务票据，不保存试剪授权 |
| .local/batches/P/ | inventory.json、decision.json、selection.json、state.json 及运行记录 | batch / skill answer | 含本机路径和选镜依据，不作公共素材 |
| .local/pitches/P/编号/pitch.json | 策划、证据和时间窗 | pitch | 教学按实录核对，变更后重新规划 |
| @/project.json | 当前可编辑工作稿 | 建档、修改或重连 | 不用于还原已经交付的旧版 |
| @/sources.lock.json | 素材 ID → 文件 SHA-256 | bind | 路径不是身份。内容变更须复核；不能为消除报错直接替换锁 |
| @/cache/ | 按内容键保存的视频段、音频和校验记录 | render | 支持复用及验收。缺失会影响旧版校验，不能随便清理 |
| V/project.json 与 V/sources.lock.json | 渲染时的工作稿与锁快照 | render | 版本回查及修订基准，别手工改写 |
| V/timeline.json | sections、sources、markers、global_offset、fps | editclock.py | 所看片段到全片和源片的时钟映射 |
| V/smoothness.json | 解码帧数、受检镜头、补帧方式与疑似卡顿位置 | smoothness.py | 只对应本版成片；静帧和刻意闪切需人工区分。旧版可能没有此文件 |
| V/movie.mp4 与 V/captions.srt | 成片及可选外置字幕 | render | 有字幕提示才有 SRT，不默认烧入底片 |
| V/result.json | version、parent、variant、only、run_id、sha256、sidecars、audio_cache、指定字体层的 segments[].typography | render | 记录完成结果；有文件不等于验收或人审通过 |
| .local/skill/changes/编号/ | request.json、completed.json、comparison.json 等 | skill change / preview-change | 修订与比较绑定具体父版，不能对任意版本重放 |
| @/review/events.json | 审片事件与意见 | review | 只记录明确反馈，技术核验不能代签 |
| @/review/comparisons/ | 新旧差异片与时钟信息 | review diff | 片内秒数先用 clip_ref 转回对应版本 |
| @/history/ | 修改、重连前的工作稿备份 | revise / relink | 不是成片目录；先核实父版本与锁再恢复 |
| usage/P/R.json 与 R.jsonl | 单次资源摘要与事件流 | meter.py | 通过 result.run_id 关联，不用文件修改时间猜测 |
| usage/P/用量.csv | 已知计量导出 | usage | 同一执行不重复计费；成本与 Token 未知时是 null |
| @/exports/版本-时间/ | 已核验输出与 delivery.json | delivery export | 交付记录 self_contained=false，不是可独立复剪的素材备份 |

## 工作稿的约束

- **工程**：`schema=1` 表示数据格式，不是软件版本。type 为 intro / commerce / tutorial。canvas 是 [宽, 高, fps]，主流程支持 1920×1080 或 1080×1920，24 / 25 / 30 fps。
- **素材**：assets 以短 ID 索引，path 指向本地文件；进入时间轴需要 role=source、confirmed=true 及匹配的指纹。参考、未授权和仅分析的文件不得混入。
- **画面**：segments 按顺序排列，id 唯一，frames 为正整数。layers 从底向上绘制；at 是段内半开帧区间 [开始, 结束)，box 是画布像素 [左, 上, 宽, 高]。media.start 是源片秒数，不是帧数。
- **声音**：整轨 audio 与各段 sound 不能同时使用。只改变画面并不意味着可截断或替换原声。audio_reused 为 null 时不能解读成命中缓存。
- **驱动**：scene.controls 是控制轨，scene.inputs 绑定分析来源与时钟。跟踪 roi 是源像素，dx、dy 是画布偏移。图表 value 是真实值，reveal 是显示进度；二者不能互换。

## 从一句反馈查到源帧

以《循声》为例，24 fps 下用户说“3.25 秒”。成片帧为 floor(3.25 × 24) = 78，帧号从 0 算。变速轨在这一段保持源采样序号 84，因此源片位置是 3.50 秒，而音乐仍按成片时钟走。

1. 用实际播放的项目和版本执行 `skill locate P V --at 3.25`。先查 position.frame、segment、segment_frame 和 sources，再查对应的 scene_at / charts_at。
2. 如果是 --only 局部片，全片帧 = global_offset + 局部片帧。若是对照片，先传 --clip，使用返回的 clip_clock；不要自行二次叠加偏移。
3. source_frames 是重映射采样表。grid_frame 按工程 fps 计，不代表可变帧率文件的压缩包编号。最后一帧的结束时间不能再当作可定位起点。
4. 用 result.version 找到回执，用 run_id 查用量；elapsed_s 是本次执行经过时间，不能再与其内部阶段加总。重用旧版视频不算一次新渲染。

## 迁移与隐私

先备份源媒体、项目目录及所需的 .local、references、usage，再换机器。迁移后用 relink 先预检内容指纹。缓存与快照要一并保留，单独复制 MP4 无法恢复可编辑的时间线。交付文件可能含本机路径、文字和来源，发布前另做脱敏；公开预览不是私人工程备份。
