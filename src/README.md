# 剪辑执行器

剪映交付分两步：[草稿包导出](jy_export.py)与[本机首页索引](jy_home.py)。只要求交付视频时无需导入草稿。

从根目录的 [director.cmd](../director.cmd) 进入，由 [director.py](director.py) 分派任务。

1. **准备素材**：[inventory.py](inventory.py) 清点素材，[planning.py](planning.py) 整理任务与选镜依据。
2. **合成画面**：[pipeline.py](pipeline.py) 校验时间轴并管理片段缓存，[motion.py](motion.py) 逐帧绘制。
3. **按秒修改**：[editclock.py](editclock.py) 对应成片时间和源素材位置，[revision.py](revision.py) 从指定父版生成修订。
4. **核对成片**：[smoothness.py](smoothness.py) 检查变速、停顿和异常切镜，[delivery.py](delivery.py) 检查交付文件，[receipt.py](receipt.py) 汇总版本和用量信息。

多版混剪由 [pool](../components/pool_cli.py) 分配源区间，标题、路径和演奏包装由 [flow](../components/flow_cli.py) 建档。两者都复用同一渲染入口。检查卡顿时看指定版本的 `smoothness.json`，不要把静止画面自动判为坏帧。

查某次试剪时，先确认项目 ID 和用户实际看到的版本号。文件位置见[数据说明](../docs/DATA.md)。

**可选剪映交付**：[unified.py](unified.py) 登记视频和音频指纹、核对分轨和版本；[unified_fx.py](unified_fx.py) 拆出原生文字和透明包装；[jy_export.py](jy_export.py) 写入新草稿并提供只读复查；[jy_home.py](jy_home.py) 识别本机草稿目录，负责首页索引的备份、写入、回读和按批次恢复。普通 MP4 渲染不走草稿导出。跨版去重与组合评分见 [sequence_guard.py](../components/sequence_guard.py)。
