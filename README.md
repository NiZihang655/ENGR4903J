# V5 本机集成主终端

从 v4 的 SOC 单日仿真版本补全为包含本机计算与原生沙盘控制页面的工作流目录。原 v4 和原 ControllerUI_New_Final.vi 未被覆盖。

**唯一日常入口：双击本目录 `start.cmd`，在打开的 `Controller.vi` 点击左上角运行箭头。** 启动器会先检查本版本后端；此时不会自动播放，也不会向实体设备发指令。

在 **Day Simulation** 页编辑初始 SOC 与事件表，依次提交 `validate`、`run`。完成后五张图会显示该任务结果，同一任务的 TXT 自动交给主窗口 **Global System → Current Task Playback (TXT)**。电脑演示到结果页即可，播放开关会发送设备指令，留到现场确认后使用。

- [完整操作与范围说明](docs/集成主终端说明.md)
- [功能验收矩阵](docs/功能验收矩阵.md)
- [本次变更记录](docs/本次集成改动.md)
- [集成验证记录](docs/integration/acceptance.json)

本次新增真实任务：`9654070f402b47db8524834f7dd64a66`，四路 SOC 均为 80%，有效一天，203 条命令，累计等待 60 秒。结果在 `runs/9654070f402b47db8524834f7dd64a66/`。

`runtime/current_commands.txt` 是主终端固定读取的当前任务副本；每次打开一个已停止的新 UI 会清空旧副本，提交新的 run 或匹配的 results 后恢复。任务原始结果仍保留在 runs 中。

Raspberry Pi/CHIL 后端尚未提供，按用户确认暂不实现。旧 CHIL 页面保留并标注缺失；旧时间线/拓扑设置页与 Day Simulation 的事件表尚未双向联动。实体设备、整段原生 TXT 播放均未完成现场验收。不能把本机通过等同于硬件已通过。

原预检功能与固定 60/600 秒播放资料继续保留；`出发前检查.cmd` 与 docs/现场手册.md 仅用于那份冻结任务的检查，不是当前任务主入口。

文件命名与归档说明见 [LabVIEW文件结构](docs/LabVIEW文件结构.md)。主入口已固定为 Controller.vi，历史副本放在 labview/unused。
