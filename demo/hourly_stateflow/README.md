# 五日微电网恢复仿真

[五日结果图](five_day_results.pdf) · [通信方案对比](comparison.pdf) · [仿真数据](results.zip) · [沙盘指令](commands.txt) · [启动步骤](../../README.md)

**5-Day Demo** 使用[默认恢复场景](../../config/recovery_daily_soc_events.json)。每个仿真日开始时，13 个智能体按已知接入时刻求解一次 24 小时计划。电气模型按小时切换支路，每分钟记录一次量测。储能首次接入时 SOC 为 50%，再次接入时沿用上次的实测状态。

## 供电恢复

五天计划负荷电量为 **581.09 kWh**，电气模型中四类负荷实际获得 **570.70 kWh**，相差 **10.39 kWh**。统计使用 7,200 个一分钟区间的起点功率，另保留第 7,201 个采样点用于检查期末状态。

| 日期 | 主要事件 | 负荷供电量 (kWh) | 在线储能日末 SOC 最大偏差（百分点） |
|---|---|---:|---:|
| D1 | 主网和本地电源共同供电 | 208.83 | 0.013 |
| D2 | 区域停电 | 0.00 | 无在线储能 |
| D3 | 09:00 医院恢复供电 | 7.23 | 0.033 |
| D4 | 通信中心和两个居民区依次接入 | 148.24 | 0.149 |
| D5 | 07:00 主网可用，09:00 联络线合闸 | 206.40 | 0.158 |

![各类负荷的供电恢复与接入时刻](01_service_restoration.png)

[分负荷统计](five_day_statistics.csv) · [SOC 与电压曲线](02_storage_and_voltage.png) · [各设备接入前后的量测](arrival_check.csv)

## 调度与切换

[每日统计](daily.csv)和[逐时计划](hourly.csv)包含两组结果。两组使用相同的预测与事件，`Daily` 按日固定通信权重，`Hourly` 按小时调整。工作台演示使用 `Hourly`。D4 的有效通信节点数从 3 依次增至 6、8、11。两组五日供电量相差 0.0119 kWh。

在 D4 10:00，PV1 和居民一区接入。Gen1 的计划出力为 2.759 kW，额定上限为 4 kW。09:59、10:00、10:01 的端口读数分别为 2.939、4.312、2.966 kW。以 450–550 V 为参考范围，D4 06:00 医院端为 570.98 V，10:00 通信中心端为 447.75 V。一分钟采样无法确定实际峰值与越限持续时间。

[切换曲线](02_switching.png) · [越限及反向功率](events.csv) · [设备限值](limits.csv) · [通信对照图](01_comparison.png) · [定向通信探针](probe.csv) · [逐时权重的计算方法](../../docs/hourly-stateflow-communication.md)

## 文件说明

| 文件 | 用途 |
|---|---|
| [results.zip](results.zip) | 五日输入、预测快照、实测序列、调度记录与回放。启动器解压时将任务路径指向本机 |
| [reference_data.zip](reference_data.zip) | 按日固定通信权重的对照结果 |
| [commands_manifest.json](commands_manifest.json) | 任务编号、仿真输出与 TXT 的 SHA-256，以及各灯带的显示依据 |
| [playback_timeline.json](playback_timeline.json) | 每个仿真小时对应的播放时间、设备状态和指令行号 |
| [strip_summary.csv](strip_summary.csv) 和 [strip_frame_audit.csv](strip_frame_audit.csv) | 15 条灯带的汇总及 1,800 条逐帧记录，见[灯带状态图](03_feeder_states.png) |

演示任务编号为 `b5771b1e0bc6e0e0e1bb1c3c2cd8f507`。数据包省略每日生成的 SLX 副本和编译缓存。需要检查模型内部调度函数时，请用默认场景重新运行 **Run 5 Days**。

灯带记录来自对导出文件的检查。12 月 1 日的实体回放使用较早的文件，12 月 11 日这份 TXT 尚无完整的现场回放录像。
