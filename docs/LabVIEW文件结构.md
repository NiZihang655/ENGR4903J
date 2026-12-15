# LabVIEW 界面与文件

[启动器](../start.cmd) 打开 [Controller.vi](../labview/Controller.vi) 和独立的 Python 工作台。查看工程依赖可打开 [SandboxControl.lvproj](../labview/SandboxControl.lvproj)。

| 窗口 | 用途 |
|---|---|
| [Simulink Workbench](../python/multiday_gui.py) | 编辑多日场景、预测与整点事件，提交仿真，选择结果并装载 TXT |
| [Day Simulation](../labview/Day_Control_Panel.vi) | 在 Controller 中提交文本命令，也保留单日场景操作 |
| [Results](../labview/Results_Viewer.vi) | 显示所选时段的节点功率、负荷、开关状态和四路 SOC |
| [Controller](../labview/Controller.vi) | 从 `runtime/current_commands.txt` 读取当前回放，调用 [SendUDP.vi](../labview/SendUDP.vi) 发包 |

## 工作台与结果选择

在 **Day Simulation** 的 **Action** 栏输入一条指令后点击 **Submit**。

| 指令 | 操作 |
|---|---|
| `gui` | 重新打开工作台 |
| `template` | 用五日恢复模板替换当前草稿 |
| `demo` | 读取与默认场景匹配的五日结果 |
| `check` | 校验当前多日场景 |
| `d3` | 切到 D3 |

**5-Day Demo** 按钮的显示仍取决于本机是否存在 `runs/stage03_regulated_03/verification.json`。新克隆的仓库可直接提交 `demo`。两种入口都由 [multiday_panel.py](../python/multiday_panel.py) 选取[同一个演示任务](../demo/hourly_stateflow/README.md)，并检查输入和量测摘要。

[Day Simulation 面板示例](images/day-control-panel-en.png) · [单日馈线展示事件](分钟馈线展示事件操作说明.md)

## 回放文件

启动器在控制器空闲时校验 TXT 路径并清空上一次发布。选择已保存的演示只切换结果，点击 **Stage TXT** 才装载指令。新仿真完成后会自动尝试装载。如果播放正在进行，关闭开关后再点 **Stage TXT**。

下图用于说明 **All** 与单日视图。图中曲线取自界面测试任务，五日数据见[统计表](../demo/hourly_stateflow/daily.csv)的 `Hourly` 行。

![LabVIEW Results 中的四路 SOC 和结果汇总](images/results-5day-simulink.png)
