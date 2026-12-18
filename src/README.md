# 剪辑执行器

从根目录的 [director.cmd](../director.cmd) 进入，由 [director.py](director.py) 分派任务。

1. **准备素材**：[inventory.py](inventory.py) 清点素材，[planning.py](planning.py) 整理任务与选镜依据。
2. **合成画面**：[pipeline.py](pipeline.py) 校验时间轴并管理片段缓存，[motion.py](motion.py) 逐帧绘制。
3. **按秒修改**：[editclock.py](editclock.py) 对应成片时间和源素材位置，[revision.py](revision.py) 从指定父版生成修订。
4. **核对成片**：[delivery.py](delivery.py) 检查交付文件，[receipt.py](receipt.py) 汇总版本和用量信息。

查某次试剪时，先确认项目 ID 和用户实际看到的版本号。文件位置见[数据说明](../docs/DATA.md)。
