# 本机仿真任务

多日仿真使用同一个任务编号关联两个目录。

| 路径 | 内容 |
|---|---|
| `<job_id>/` | 场景、逐小时事件、预测快照和任务状态。导出后还包括 `commands.txt`、`commands_manifest.json` 和 `playback_timeline.json` |
| `<job_id>_native/` | `measured.csv`、`simulation_output.mat`、各日调度和输入副本 |

重新导出回放时需要这两部分。清理旧任务前，先检查 `runtime/multiday/result.json`、`runtime/current_task.json` 和 `runs/latest_commands.json` 指向的任务。自定义场景的预测快照还可能保存在 `runtime/forecast_editor/`。

[start.cmd](../start.cmd) 从[五日演示包](../demo/hourly_stateflow/results.zip)安装缺失的演示目录。自定义任务需要自行备份。
