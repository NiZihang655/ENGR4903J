# ENGR4903J · 灾后微电网仿真与沙盘回放

SJTU Global College · ADAC Lab

*Intelligent Hardware-in-Loop Energy Management System for Disaster Relief*

五日场景从暴雨和区域停电开始。主网断开后，Gen1 和储能 DESD3 先为医院供电。通信中心和居民区随后接入，第五天恢复并网。

在 Python **Simulink Workbench** 中编辑预测和接入时间，原生 Stateflow CoDEMS 每天求解一次 24 小时调度。Simulink 在独立的日模型中计算电气响应，次日沿用前一天实测的储能荷电状态（SOC）。LabVIEW 显示结果，并可将同一次仿真导出的指令回放到实体沙盘。沙盘不参与调度反馈。

[五日结果与数据](demo/hourly_stateflow/README.md) · [逐时通信](docs/hourly-stateflow-communication.md) · [沙盘操作](docs/现场手册.md) · [English quick start](#english-quick-start)

![五日恢复场景的预测曲线、事件表与时间线](docs/images/workbench-5day.png)

## 查看五日演示

只看结果可直接打开[恢复曲线](demo/hourly_stateflow/five_day_results.pdf)和[通信方案对照](demo/hourly_stateflow/comparison.pdf)，无需安装软件。默认回放把 120 小时压缩为 120 秒。

| 仿真时刻 | 回放位置 | 观察内容 |
|---|---:|---|
| D2 00:00 | 24 s | 主网退出，四类负荷全部停电 |
| D3 09:00 | 57 s | 医院由 Gen1 和 DESD3 供电，主网联络线仍断开 |
| D4 06:00、10:00、15:00 | 78、82、87 s | 通信中心、居民一区、居民二区依次接入 |
| D5 09:00 | 105 s | 主网联络线合闸 |

## 安装与启动

完整工作台使用 Windows 本地磁盘、64 位 Python 3.11、LabVIEW 2026 和 MATLAB R2026a。MATLAB 需要 Simulink、Stateflow、Simscape、Simscape Electrical 及随安装提供的 MATLAB Engine for Python。

在仓库根目录打开 PowerShell。

```powershell
py -3.11 -m pip install -r requirements.txt
if (-not (Test-Path config/environment.json)) {
    Copy-Item config/environment.example.json config/environment.json
}
py -3.11 tools/cli.py doctor
```

若自检找不到程序，在 [配置模板](config/environment.example.json) 的本机副本 `config/environment.json` 中填写 `matlab_root` 和 `labview_exe`。本机 TCP 地址须与 VI 一致，使用 `127.0.0.3:18022`。

1. 双击 [start.cmd](start.cmd)。启动器会安装缺失的五日演示数据，打开 Workbench 和 [Controller.vi](labview/Controller.vi)。
2. 在 Controller 中单击运行箭头，保持 **Current Task Playback (TXT)** 关闭。
3. 在 Workbench 选择 **5-Day Recovery**。保留默认预测和事件，点击 **5-Day Demo** 读取已有结果。若界面没有该按钮，在 LabVIEW 的 **Day Simulation → Action** 输入 `demo`，点击 **Submit**。
4. 用 **All** 或 **D1–D5** 切换查看范围，在 **Results** 查看负荷功率、开关状态和四路 SOC。只看曲线可以在此结束。

## 修改场景

- **预测**　选择日期和设备，点击 **Edit Forecast**。在 Signal Editor 中保存后回到工作台点击 **Load**。勾选 **Edit Shared** 会修改共用预测，单日覆盖只影响所选日期。七路输入包括四类负荷、两路光伏和一路风电。
- **事件**　用 **Add / Edit / Delete** 调整整点事件。比如将[默认事件表](config/recovery_daily_soc_events.json)中居民一区的接入时间从 D4 10:00 改到 11:00，再观察医院与居民区的功率曲线。
- **计算**　点击 **Check**，通过后选择 **Run N Days**。修改预测或事件后需要重新仿真。仅调整 **Playback (s)** 时，选择 60、120、240 或 600 秒，再点 **Stage TXT** 即可重新导出。

[单日预测覆盖示例](docs/images/workbench-d3-custom.png) · [Signal Editor](docs/images/signal-editor.jpg) · [LabVIEW 界面](docs/LabVIEW文件结构.md)

## 回放到实体沙盘

按[现场手册](docs/现场手册.md)确认 21 台设备在线。选中结果后点击 **Stage TXT**，核对任务编号与 **TXT Ready**，再打开回放开关。默认文件每帧 21 条指令，共 120 帧、2,520 条。发布成功只表示文件已就绪，现场动作需另行确认。

## 代码与数据

| 入口 | 用途 |
|---|---|
| [场景输入](python/multiday_inputs.py) | 校验事件、保存预测快照，生成逐小时输入 |
| [多日仿真](matlab/run_daily_consensus.m) | 从[单日模型](simulink/README.md)生成每日副本，设置开关、通信权重和跨日 SOC |
| [回放导出](python/native_playback.py) | 按[设备映射](config/sandbox.json)将分钟量测写成 TXT、时间线和校验清单 |
| [演示数据](demo/hourly_stateflow/) | 固定的五日输入、结果、图表与指令 |
| [本机任务](runs/README.md) | 每次运行的输入和输出，按任务编号分目录保存 |

离线测试运行 `py -3.11 tools/run_checks.py`，详细结果见 `logs/regression_final.log`。启动失败时先检查 `logs/bridge.log`。

## English quick start

Open the [five-day plots](demo/hourly_stateflow/five_day_results.pdf) to review the simulation offline. For an interactive session, install the Windows dependencies above, check the local paths with `py -3.11 tools/cli.py doctor`, then run `start.cmd`.

Run **Controller.vi** with playback off. Choose **5-Day Recovery** and **5-Day Demo** in the Workbench. If the button is absent, submit `demo` in the LabVIEW **Action** field. Select **All** or a day to inspect the results. For an edited scenario, use **Check** and **Run N Days**. Use **Stage TXT** to prepare the selected result for hardware playback.
