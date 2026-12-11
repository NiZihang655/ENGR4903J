# 五天灾后恢复结题版 · 2026-12-11

[五天英文图集](five_day_results.pdf) · [固定与逐小时通信对照图](comparison.pdf) · [原生仿真数据包](results.zip) · [对照数据](reference_data.zip) · [120 秒沙盘 TXT](commands.txt) · [LabVIEW 工程](../../labview/SandboxControl.lvproj)

## 版本和使用方法

仿真代码基于 `a6f2ab2`，使用 MATLAB R2026a、Simulink、Stateflow 和 Simscape Electrical。每天由原生 Agent 共同求解一次 24 小时计划。通道按日注册，CommAdapter 对每个时段的 Lambda 和 DeltaP 向量分量应用对应权重。开关、可用功率边界和有效通信集合使用同一份预先已知的事件表。设备接入时不重新启动协商。四块电池首次到场设为 50%，重连继承实测能量。未使用集中式优化或末端功率修正。

1. 按[根目录说明](../../README.md)配置环境并运行 `start.cmd`。确认当前任务回放关闭，启动 [Controller.vi](../../labview/Controller.vi)。
2. 在工作台选择默认的 **5-Day Recovery** 和 **5-Day Demo**，使用 [Results Viewer](../../labview/Results_Viewer.vi) 查看 All 或 D1–D5。修改预测或事件后请用 Run 5 Days 生成对应结果。
3. 需要准备沙盘文件时选择 **Stage TXT**。默认回放 120 秒，共 120 帧、2,520 条指令。启动器按测量文件摘要安装独立任务，不覆盖旧任务。历史目录中的其他演示不代表本次结题结果。

## 五天仿真

五天均完成 86,400 秒物理仿真并通过调度收敛检查。实际供电量按四类负荷每分钟的功率求和后积分，使用 7,200 个区间，另保留末端采样。计划供需残差按发电、风光、储能净放电之和减去负荷计算。它不包含电网交换、线路损耗和电容动态能量，不能据此判断瞬时电路功率误差。

| 日期 | 实际供电量 (kWh) | 最大计划残差绝对值 (W) | 在线电池最大日末 SOC 偏差 (百分点) |
|---|---:|---:|---:|
| D1 | 208.8301 | 0.004864 | 0.01263 |
| D2 | 0 | 0 | 无在线电池 |
| D3 | 7.2252 | 0.002871 | 0.03252 |
| D4 | 148.2436 | 0.049968 | 0.14901 |
| D5 | 206.4003 | 0.004190 | 0.15814 |

五天实际供电量为 **570.6992 kWh**，计划负荷电量为 581.0910 kWh。D4 的有效通信节点数从 3 变为 6、8、11。与固定通信版相比，供电量增加 0.0119 kWh。两组均为日前调度，本实验没有检验在线重协商的收益。

![Five-day restoration](01_service_restoration.png)
![Storage and voltage](02_storage_and_voltage.png)

## Further Discussion

**D4 10:00 的 Gen1 端口功率越限。** 光伏 1 与住宅一区接入时，Gen1 的小时计划为 2,759.45 W，额定上限为 4,000 W。09:59、10:00、10:01 的端口测量依次为 2,939.42、4,312.32、2,966.00 W。10:00 超出额定值 312.32 W（7.81%）。这是一个超限采样点。60 秒采样间隔不足以确定超限持续时间和真实峰值。固定通信版同一时刻为 4,324.34 W，两版都存在该现象。

**切换电压和反向功率。** 按 500 V ±10% 作为分析参考，D4 06:00 医院端为 570.98 V，10:00 通信中心为 447.75 V。D4 06:00 的 Gen1 端口还记录到 −213.31 W。D5 并网前通信中心在每小时第 05–59 分钟的平均电压为 463.39 V，低于 475 V 参考值。图集中的稳态统计排除了每小时前五分钟，完整越限检查保留所有整点。

**后续验证。** 将开关状态、机组电流、孤岛调压支路电流、电容功率和各负荷端电压同步记录到更短时间尺度，再评估启动与切换过程。现有数据不足以把峰值归因于单个支路，也不能证明重新触发调度能消除峰值。Gen2 与四块电池没有出现超额定功率采样，线路和开关仍需独立的额定电流依据。主网功率按电流乘 500 V 估算。

![Switching transients](02_switching.png)

## 数据索引和复核

- [每日统计](daily.csv)、[逐小时调度](hourly.csv)、[设备限值](limits.csv)、[越限及反向功率记录](events.csv)、[接入前后数据](arrival_check.csv)、[通信探针](probe.csv)。Daily 为按日固定通信的对照，Hourly 为结题版。探针采样的是 Agent 2 到 Agent 1 的 Lambda 贡献，共 492 次。两版五天共 65 对 schedule 函数一致。
- [仿真包](results.zip)包含冻结场景、逐小时事件、预测文件、7,201 点 measured.csv、simulation_output.mat、applied_hours.mat、各日配置、调度记录与回放。安装时重定位任务路径。原始 MAT 用于复查记录，重新运行请从仓库模型和场景构建。运行前的 input_receipt 只描述输入，执行完成状态见 run.json 和各日 consensus.json。
- [导出清单](commands_manifest.json)、[逐帧时间线](playback_timeline.json)、[灯带汇总](strip_summary.csv)、[1,800 条灯带核查记录](strip_frame_audit.csv)。灯带使用配置中的显示代理量，核查覆盖文件编码与映射，不证明硬件极性或现场运行情况。
- [复核调度与矩阵](../../tools/compare_hourly_consensus.py)使用两组完整仿真工作目录，包括各日生成的 SLX。发布包提供测量和调度数据，省略生成的模型副本及编译缓存。[绘图程序](../../tools/plot_hourly_stateflow.py)接收安装后的 native 目录与含 strip_frame_audit.csv 的图表目录。
- 结题任务标识为 `b5771b1e0bc6e0e0e1bb1c3c2cd8f507`。测量文件和仿真 MAT 的 SHA-256 记录在导出清单中。

![Comparison](01_comparison.png)
![Sand-table strips](03_feeder_states.png)
