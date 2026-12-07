# 五天灾后恢复模拟中的日内接入

本版保留原生分布式 CoDEMS 每天一次的 24 小时开环求解，让同一份逐小时设备状态同时决定调度约束和电气开关。**本次确实修改了仿真副本中 Stateflow 调度函数的代码**：机组与储能的功率投影上下限增加了可用状态系数。五天模拟、结果对比和沙盘报文均来自原生开环运行。两张英文图只沿用早期报告的配色与排版。

## 为什么按小时表示接入

在旧版 [`9314d02`](https://github.com/NiZihang655/ENGR4903J/commit/9314d02beeb34d9f029b10fe6d03943700386068) 的工作台入口，冻结输入时会把当天最后一小时的连接状态复制给全天，MATLAB 再取当天第一条记录来确定参与设备。以 D4 住宅二区为例，它在 15:00 恢复，到午夜前持续在线，因此旧版从 00:00 起就将该区负荷计入功率平衡。

当前版从同一张事件表得到住宅二区的 24 个开关值：00:00 到 14:59 为 0，15:00 起为 1。日初求解时，前 15 个时段计入的该区需求为零；运行电气模型时，该区支路也在 15:00 才接通。预测和事件均在日初已知，日内无需重新求解。[固定剧本](../config/recovery_daily_soc_events.json) · [工作台冻结输入的入口](../python/bridge.py)

## 从剧本到调度、开关与 TXT

| 层次 | 实现 |
|---|---|
| 输入与通信 | 每天从 `hours.json` 读取 24 条记录，形成 13 个设备 × 24 小时的可用状态矩阵。当天任一小时可用的代理从日初参与该日计划，通信参与集合按日确定。整天停电时沿用原入口的空集合处理，电气开关仍按事件表断开。 |
| 负荷与可再生能源 | 按小时屏蔽离线负荷的预测需求。光伏和风电使用各自的逐小时预测倍率与接入状态，倍率为零的时段隔离。 |
| 发电机与储能 | 对日内存在通断变化的设备，修改当天模型副本里的 `schedule()` 功率限幅。首次到场储能用剧本的到场 SOC 初始化，到接入时刻才允许充放电。已到场设备跨日使用前一日末的实测 SOC。 |
| 电气网络 | 两端隔离开关读取相同的设备可用状态。主网联络开关按“主网可用且允许合闸”逐小时设定。Gen1 在线且联络线断开时，孤岛调压支路才投入。 |
| 沙盘回放 | 每小时从稳定后的实测开关确定设备接入指示，由分钟功率和电流生成流向与灯效。主网位取冻结的联络命令，并用开路期间的实测电流校验。接入预告灯与实际供电指示分别编码。 |

设设备在小时 `j` 的可用标记为 `a(j)`，本版使用的功率约束为

```text
P_min(ID) × a(j) ≤ P(j) ≤ P_max(ID) × a(j)
```

当 `a(j) = 0` 时，两端都为零，优化器也无法提前调用设备。当 `a(j) = 1` 时，原额定上下限生效。改动落在每日生成的模型副本，仓库原始 `simulator_uncertainty.slx` 保留原样。对本次五份已保存的日模型逐一核对两台机组和四台储能的 `schedule()`，共 30 份函数文本。按剧本补上对应的两个边界系数后，原始函数与副本逐字一致，涵盖梯度、共识消息更新以及收敛判据。[MATLAB 实现](../matlab/run_daily_consensus.m) · [实跑核查脚本](../tools/verify_native_hourly_replay.py)

## 同一剧本的两版实跑结果

两版使用相同的事件表和逐日预测文件。五天均收敛，仿真各覆盖 432,000 秒，每版有 7,201 个分钟采样点。红色虚线为按日固定接入，青色实线为逐小时接入。

![Staged reconnection and delivered load energy](images/native_open_loop/01_reconnection_and_loads.png)

当前版在 D3 09:00 恢复医院，D4 06:00、10:00、15:00 分别恢复通信站、住宅一区和住宅二区。D5 07:00 主网可用，09:00 联络线合闸。D4 四类负荷的实测供电量减少 56.86 kWh，主要差异出现在各区域按剧本等待复电的时段。[图 1 PDF](images/native_open_loop/01_reconnection_and_loads.pdf) · [图 1 SVG](images/native_open_loop/01_reconnection_and_loads.svg)

![Generation, storage and online voltage](images/native_open_loop/02_generation_storage_and_voltage.png)

| 仿真测量指标 | 旧版按日固定 | 当前版逐小时接入 |
|---|---:|---:|
| D4 四类负荷供电量（kWh） | 205.09 | 148.23 |
| 五天四类负荷供电量（kWh） | 632.58 | 570.69 |
| 五天四台储能累计放电量（kWh） | 31.21 | 35.01 |
| Gen1 分钟采样峰值（kW） | 3.47 | 4.32 |
| 通信站最低在线电压（V） | 455.41 | 451.41 |

供电量由四类负荷的实测有功功率按分钟累计。储能放电量只累计每台电池的正向实测功率；统计通信站电压时仅取已接入小时内第 05–59 分钟。D4 10:00，Gen1 有一个分钟采样点超过 4 kW 额定值。它是电气模型的实测输出，超额持续时间需要更高采样率才能确定。[图 2 PDF](images/native_open_loop/02_generation_storage_and_voltage.pdf) · [图 2 SVG](images/native_open_loop/02_generation_storage_and_voltage.svg)

## 复核与回放

本次运行编号为 `native_hourly_9da582bd99`。核查范围包括各日共识状态、120 小时内全部 13 个设备的稳定开关量，以及主网开路期间的电流。已验证的回放共有 **120 帧、2,520 条指令、120 秒**。这些数值来自软件验证；实体沙盘的执行效果需要在现场观察。[回放 TXT](../demo/native_hourly_recovery/commands.txt) · [回放清单与 SHA-256](../demo/native_hourly_recovery/commands_manifest.json)

在工作台选择 **5-Day Recovery → Run 5 Days** 可生成新的逐小时接入结果。已有与当前剧本和预测完全匹配的本地实跑时，**5-Day Demo** 可复用该结果。复现旧基线使用上文链接的历史提交。

以下命令从仓库根目录执行。`JOB` 为当前版冻结输入的目录名，`PREVIOUS_NATIVE_DIR` 和 `CURRENT_NATIVE_DIR` 为两次完整原生仿真的输出目录，均需包含日模型、收敛记录和 `measured.csv`。第一条命令验证并导出该任务的回放文件，第二条生成两张英文图的 PNG、PDF、SVG。

```text
python tools/verify_native_hourly_replay.py runs/JOB
python tools/plot_native_open_loop.py PREVIOUS_NATIVE_DIR CURRENT_NATIVE_DIR --output figures
```
