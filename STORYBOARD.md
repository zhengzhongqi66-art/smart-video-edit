# 故事板编译 · Codex 内部约定

用户只在对话里提需求。Codex 把已有证据写入忽略目录下的本机故事板，先明确交付位置。编译器不理解画面、不识别声音、不下载、不调用模型、不自动出片。仅脚本或提示词时，写稿人是 Codex，程序只整理与校验。

| mode | 行为 |
|---|---|
| reverse | 只返回 reference 的时间、原话、事实与推断。只有路径也只列路径，只有 SRT 就标字幕，不能当作已听音、已看到动作 |
| script / prompt | 返回正文和开场的草案，不读成片素材、不建工程。每镜填写 line 或 action，提示词模式填 prompt。新参考转提示词须记录 understanding 为 confirmed、skip_requested 或 approved_template，分别表示已确认理解、用户明确跳过、已确认模板 |
| cut | 校验后仅新建项目，不覆盖、不绑定、不启动渲染。只有明确要求剪片才继续 |

内部调用：`director.cmd storyboard demo .local/plan.json --check` 只核对。去掉 `--check` 才能新建项目。涉及多个开场时，分别指定新项目 ID 和 `--opening A` 等。再按 [工作流](WORKFLOW.md) 执行 bind、plan、render，试剪只交约定范围。新建错了就停用该 ID；不删除旧片或素材。编程入口 `compile_story(board, base=故事板所在目录, opening=None)` 返回字典，非 cut 的 project 为 null。

## 同一份计划，三种类型

以下为结构示意，不是已看过的真实内容或授权记录。素材路径相对故事板文件，输出工程引用本机源文件，不拷贝素材。

```json
{
  "mode":"cut", "type":"tutorial", "title":"操作演示",
  "assets":{"a":{"path":"demo.mp4","role":"source","confirmed":true}},
  "body":[{
    "id":"step","src":"a","range":[0,8],"label":"运行与验证",
    "reason":"保留点击与结果","evidence":"user",
    "markers":[{"label":"点击","source_s":1.2,"window":[1,1.4]},{"label":"结果","source_s":6.5}],
    "pauses":[{"kind":"reading","range":[0,1]},{"kind":"wait","range":[2,6],"confirmed":true}],
    "effects":[{"kind":"focus","box":[260,210,300,120],"range":[1,2]}],
    "sound":[{"track":"original","src":"a","start":0}]
  }]
}
```

- intro、tutorial 默认横版 30 fps；commerce 默认竖版 25 fps。可给 canvas、accent。源秒区间左闭右开，剪点对齐项目整帧（可按毫秒四舍五入）。图片的 range 指静帧展示时钟。镜头 ID 全局唯一，切分后自动续 _2、_3。
- 证据 evidence 可为 user、session_video、session_audio、srt、metadata，不从文件名补结论。alternatives 记录 src、range、status（backup / excluded）与 reason；未授权自动降为排除，不会替换主选。素材可设 allow 区间、exclude 禁用区间数组、sha256 或 packaging_issue。引用参考、未授权、包装存疑、跨禁用段均拦截。
- pauses 中 product、work、reading、emotion、unknown 以及未经确认的 wait 都完整保护。仅已确认的镜内无效等待 wait 可跳过，skipped 标明跳时。protect:true 整镜禁删、禁包装。effects 按源秒 range 定位，不跨剪点；avoid 可给整镜避让框。markers 按 source_s 定位，window 是预标可接受源秒区间，不是实际视觉核验。镜头给 srt 路径、srt_offset（源时钟减字幕时钟，秒，默认 0）就转为锚点；captions:true 才另出外挂字幕，不烧字。源内句子被截或跨切分请先核对重分。
- sound 对应镜头未剪时钟，at 为镜头内半开帧区间，默认全镜。start 为声音文件入点秒，同素材默认随画面，独立音频默认 0。按删去的时间同步跳过；有锁原音、配音或音效的区间不能跳过。锁原声用 original、locked:true、增益 0，不与其他声音叠。没有 sound 就无音轨。需连续总混音时另按原工程 audio 方式处理。
- project.initial_assembly 保存首编时的选镜、源区间、跳时、标记与待人审说明。复剪后以各版 timeline.json 为准，不把初稿时间当成当前回执。

## 电商：结构可借，事实重新核

反推单例如：
```json
{"mode":"reverse","reference":{"product":"old","srt":"take.srt","audio":"take.wav","audio_offset":0,
 "events":[{"id":"q","range":[0,1],"source":"user","fact":"用户给出台词","quote":"19元两袋","inference":"可能用于开场"}],
 "key_quotes":["q"],"gaps":["动作与声音未核"]}}
```

reference 可另给 video；audio_offset 是外音时钟减参考时钟，未提供就不假设已对齐。SRT 按顺序编号 cue1 等。提供的事实 fact、推断 inference、原话 quote 与源区间分列；程序不会从 SRT 新增画面结论。

- 创作与剪辑填当前 `product:{"id":"new","facts":{"offer":{"product":"new","value":"29元三袋","confirmed":true,"source":"用户确认的本期活动"}}}`。每个可用资产（含音轨）重新标 product 为当前 ID；每镜 claims 只列用到的事实名，如 ["offer"]。不继承旧品事实。关键原话以 quotes 引用 ID 且 line 保留原文；如确实获准换词，顶层填 `quote_changes:{"q":{"replacement":"29元三袋","approved":true,"reason":"用户明确换口播"}}`；明确删除用空 replacement。冲突时定位原句，不改锁音。参考事件可用 claims 对象标明原话所指事实名与值，跨品复用须逐项匹配。
- 可填 `openings:{"A":[…],"B":[…],"C":[…]}`，每组与 body 使用相同镜头结构。各条列时长、核心原话及素材 ID，复用正文。跨项目核对 body_key，正文配置、对应源内容、产品、画幅及编译结果变化会影响摘要。不是自动选优或自动采用。
- 常见价量字面量冲突、未绑定依据会拦截；正则不是语义审核。需人工核对旧主播承诺、活动有效性、功效与产地、画面内字、动作连续性、音画对齐、真实包装和授权；关闭新增包装不等于消除源片烧字。合成单测不能代替 A02–A04、A10 等真实创作验收。
