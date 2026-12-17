# 执行与复剪手册

[返回项目首页](../README.md) · [安装与自检](SUPPORT.md)

## 项目级 Codex 技能

本仓库提供 [`$smart-video-edit`](../.agents/skills/smart-video-edit/SKILL.md)，按 [Codex 的仓库技能目录约定](https://developers.openai.com/codex/skills/) 随项目保存，不安装到全局。入口 [workflow.py](../.agents/skills/smart-video-edit/scripts/workflow.py) 与根目录执行器共用一份源码、模板、任务记录及用量账本。只复制 SKILL.md 不能运行。请在**此剪辑仓库**内使用；在其他仓库打开的对话不一定能自动发现它。

常规任务优先走技能的“仅规划 → 按需补判断 → 授权试剪 → 按版本定位 → 预检修改 → 另出差异”。用户只说目标，下面的内部接口由 Codex 执行：

```powershell
.\director.cmd skill doctor
.\director.cmd skill plan "本机素材目录" --type intro --recipe tech
.\director.cmd skill answer 任务号 项目ID --assign demo=候选ID
.\director.cmd skill resume 任务号
.\director.cmd skill resume 更新后的任务号 --project 项目ID --only demo --approved-sources --inspect
.\director.cmd skill resume 更新后的任务号 --project 项目ID --only demo --approved-sources --preview
.\director.cmd skill locate 项目ID 版本 --at 3.2
.\director.cmd skill change 项目ID 版本 --find "原标题" --replace "新标题"
.\director.cmd skill preview-change 修订编号 --preview --diff
```

上面两条指定 demo 的命令仅示例检查和试剪一个已规划的演示段。按本次要求执行相应命令，不要整组顺序照抄。净版加 --clean；看全片才省略 --only。多项任务需选定项目，未明确要求整批不使用 --all-projects。[限定试剪范围](WORKFLOW.md#十一限定试剪范围)

只在需要补选时才用 answer。任务号 ticket 绑定输入、模板和选镜；补选后先续跑规划并取新编号。默认不渲染，不存试剪许可。计划结果、编号、私有素材索引与选择均留本机。缺口或部分失败读逐项状态，不能把退出码 2 当作整批丢失。已完成版本以核验后的回执为准，不能把“规划成功”当作出片。

已有试剪只改一处时，不必重新 plan。change 从指定的完整包装版找目标并预检，preview-change 用该编号另存一个可继续修订的版本，不替换现有工作稿。只看差异时交新旧局部片与全片对应时间，不把声音已变的复用镜头漏掉。对短片说“第 2 秒”时，技能按实际播放的新旧侧和帧区间换算，不要求创作者计算。前面加长、后面内容没动时，待改意见会跟着段落移动，可直接接着改。[对照片与跨版意见](WORKFLOW.md#十对照片时间与跨版意见) 复用同一结果时不重复汇报历史消耗。[修改与计量细节](WORKFLOW.md#九技能按反馈预检与另出预览)

先看 [批处理和模板复用](LIBRARY.md)。技能调用 batch 编排，独立调用 batch 仍可用，不逐片生成程序。目录用途明确的电商与介绍、带经核实操作标记的教学、同源还原可分别进入现成流程。需要判断的地方留下本地问题，其余项目继续执行。

例子：

- “按本次商品素材做两个开头，后面共用，给我看净版和包装版。”
- “刚才 14 秒那版，前两秒标题换成这句话。后面的作品和原声不动。”
- “只做参考拆解，先别剪成片。”

## 先分任务，再用同一条管线

| 对话里的意图 | 本机已有流程 | 不得替代 |
| --- | --- | --- |
| 给出指定成片，同一批原始素材要重新剪 | match 扫描去重 → 连续帧对位 → 找跳剪和变速 → 波形独立对位 → 复剪预览 → compare 复测 | 不按文件名排，不用参考音画补洞 |
| 学节奏、换商品或主播 | index + [storyboard](STORYBOARD.md) 保留参考依据与顺序，重选当前商品素材，可替换开头 | 同源匹配失败不代表可以随便混剪 |
| 新片、产品介绍 | studio 清点、按指定证据选镜 → 分镜、布局、音画、保护区间；explain 可直接编译短讲解 | 清晰度不代表匹配卖点，未提供的价格不补 |
| 软件教程 | 先 pitch 策划一个观众能独立完成的任务，拿实录核对入口、动作、状态变化和结果，再按需要用 studio / storyboard / explain | 录屏片段、演示卡片和配置信息不自动成为教程；缺关键实录停在策划 |
| 电商及对标声音 | continuity 查缺口和换源；优先批准的完整混音，或已核实干声 + 连续独立配乐 | 不能用无配乐素材原音顶替有配乐区间。全片相关高不代表音乐完整 |
| 按秒或内容修改 | skill change 找到指定版本内的目标 → preview-change --preview --diff → 定版前 delivery verify | 技术通过不是创作者同意发布 |
| 花了多久、用了多少 | ledger 按执行记录合并时间区间，分开重画、复用、复制与合片 | 无归属的用量与费用保留未知 |
| 比较审片效率 | [trial](TRIAL.md) 先冻结条件、独立预标、经同意再对照 | 不把实验当默认审片，不自动修片 |

## 给 Codex 的执行约定

优先调用现成入口和方案。先查 library，默认先 batch 规划，只有规则无法解决的小部分才交回认知判断或补拍。不要用临时单片脚本取代项目库。

每次交付在对话中给出本地成片和本轮改动，附可核实的消耗。用交付时的版本号接收按秒修改的反馈，不猜最新版本。以下命令由 Codex 在项目根目录内部执行。

```powershell
# 优先走任务入口。下列独立例子使用不同工程 ID，不要求用户执行。
.\director.cmd studio batch "可剪素材目录" --scan
.\director.cmd match rough "本地目标.mp4" "可剪素材目录" --approved-sources
.\director.cmd continuity rough
# 声音结构和来源核实通过后再渲染，不能忽略 blocked。
.\director.cmd render rough
.\director.cmd compare rough 版本号 "本地目标.mp4"
.\director.cmd pitch lesson --type tutorial --goal "观众能独立完成一次操作并复核结果"
# Codex 根据能核实的证据写策划，先在对话回报方向和缺口。完整时才有策划编号。
.\director.cmd pitch lesson --brief .local/concept.json
.\director.cmd explain lesson --brief .local/lesson.json --pitch 策划编号 --preview
.\director.cmd delivery verify lesson 版本号
.\director.cmd ledger lesson
.\director.cmd trial status

# 需要完全自定义的项目才从基础模板开始。
.\director.cmd new commerce morning
# 在 projects/morning/project.json 填入源素材路径、实际段长、文案，确认使用范围后把 confirmed 设为 true。
.\director.cmd bind morning
.\director.cmd plan morning
.\director.cmd render morning
.\director.cmd render morning --clean
.\director.cmd usage morning
```

- 将 `commerce` 换成 `intro` 或 `tutorial` 可选介绍、教学。ID 用英文字母、数字、下划线或短横线。已有项目不能被 new 覆盖。
- 新工程自带 [创作单](../templates/创作单.md)。未授权的素材、旧价格和商用结论不会随模板继承。三个模板默认无声，需原声或旁白时务必另配音轨。
- `director.cmd index ref01 "本地参考目录"` 只生成参考索引与反推表，不自动剪入。只需反推、脚本或提示词时不渲染。
- `director.cmd layers` 查组件；`director.cmd report morning` 返回历史交付数据；带上 `--version 版本号 --at 3.2` 可将 3.2 秒定位到对应段和帧。
- [工作流和字段](WORKFLOW.md) · [上游函数、版本和许可](../components/SOURCES.md) · [本地依赖记录](../requirements.txt)

## 修改和回滚

```powershell
# 将下行中的版本号替换为实际版本文件夹名。
.\director.cmd revise morning VERSION_ID --text "hero=新的开场标题"
.\director.cmd revise morning VERSION_ID --move "hero=-32,0" --delta "open=+12" --inspect
.\director.cmd plan morning --only open
.\director.cmd render morning --only open
```

`revise` 从指定完成版的项目快照和素材锁生成工作稿，并保存修订前的工作稿；不传 `--text` 就恢复到该版计划。只预览某一段不重新合整片。确认后执行不带 `--only` 的 render。新片保存在 `projects/<ID>/versions/<版本>/movie.mp4`，旧片不会被替换。相同素材改名可编辑路径；更换内容必须先确认，再执行 `bind <ID> --replace`。

**Git 只管理通用项目。** 默认不提交任何实际项目、用户素材、成片、参考索引、运行记录、环境路径和本地研发资料。Git 不是媒体备份。迁机时要另备份 projects、media、references、usage、docs 以及专业预设中的本地配置和成片。克隆代码后可建新项目，不能恢复未提交的私人制作记录。
