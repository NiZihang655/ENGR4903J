# ENGR4903J 微电网多日仿真与实体沙盘控制系统

[中文使用指南](#中文使用指南) · [English Quick Start](#english-quick-start) · [最终验收与现场演示手册](docs/06_最终验收与演示手册.md)

本项目构建了一套从**多日场景可视化编辑**、**MATLAB/Simulink (Simscape Electrical) 连续多日物理仿真**，到 **LabVIEW 多维曲线展示**与**实体沙盘灯光硬件回放（`commands.txt`）**的完整闭环系统：

1. **纯英文极简可视化工作台（`Simulink Workbench`）**：支持 `1..N` 天动态增减、暴雨灾后恢复模板或自定义场景、按日独立修改负荷/风光预测（`Shared` 虚线 vs 当日实线对比，自动检测未加载的 `Pending` 修改），以及免背字段名的整点物理事件增删改。
2. **日内拓扑切换与重调度**。在工作台运行 1 至 N 天的剧本时，每天连续运行一次 Simulink 电气模型。设备接入、退出或主网联络线切换时，控制器读取实测 SOC，按当前在线设备重建通信图。剩余时域规划使用已知预测和日末目标确定下一事件所需的电量，在线节点通过 CoDEMS 迭代求出本段功率。23:00 有储能在线时再用实测 SOC 校正一次。每个运行目录的 `D*/event_HH.json` 保存实际进入求解的通信权重、SOC、分段出力和计划平衡残差。[原日前开环基线与对比图](docs/native-open-loop-hourly-access.md)
3. **同源结果展示与沙盘 TXT 装载**：`LabVIEW Results` 图表（支持 `All` 全程与 `D1..DN` 单日切换）与实体沙盘 `commands.txt` 严格消费同一份已验证的 Simulink 分钟级测量结果；支持 `60 / 120 / 240 / 600` 秒回放时长**免重算秒级重导出**与播放防误覆盖保护。
4. **历史演示包**：启动时可解压旧版五天结果。当前默认模板请使用 Run 5 Days 生成匹配的结果。

恢复剧本中，每台 DESD 首次接入时的 SOC 固定为 50%。同一台电池退出后再次接入或跨日继续运行，沿用上次实测电量。

单日可在 Simulink Workbench 把天数设为 1，录入整点接入和退出事件后点击 **Run**。每次事件使用同一电气模型中的 SOC 积分器读数。尚未接入的电池在隔离期间保持到场电量。控制器用当前在线节点的完全通信图执行共识更新，未接入设备的已知到场计划只作为剩余时域的预测输入。每台储能在当天最后一个在线小时按分钟修正实测 SOC 偏差，发电机在可用调节余量内提供反向功率补偿。分钟修正量记录于 `measured.csv` 的 `DayTrimW_*` 列。日末目标与实测端点保存在各日的 `consensus.json` 中。[事件控制器](matlab/configure_event_dispatch.m) · [调度方程](matlab/event_dispatch.m)

事件调度从零点同时向负荷、风光、机组和储能下发当天的首段功率计划。Gen1 和通信中心均在线且主网联络线断开时，Gen1 每分钟读取上一次采样的通信中心端电压，调节本地 500 V 参考值，目标是将馈线末端维持在 480 V。每次在线调整最多 5 V，累计抬升上限为 22 V。合闸或通信中心退出时，参考值补偿归零。装有孤岛调压支路的当日原生输出包含 `DayIslandBoostV`，可与负荷端电压 `DayVoltageV_CommCenter` 对照。[孤岛调压实现](matlab/add_stage03_regulator.m)

最新五天事件调度的测量数据、120 秒沙盘回放和英文结果图见[五天终版结果](demo/five_day_event_dispatch/README.md)。

---

## 中文使用指南

### 1. 环境准备与首次配置

系统运行需要 **Windows**、**64 位 Python 3.11**、**LabVIEW 2026**，以及已激活许可证的 **MATLAB R2026a / R2026b**（需包含 Simulink、Stateflow、Simscape、Simscape Electrical 与 MATLAB Engine for Python）。

首次在新电脑部署时，在项目根目录打开 PowerShell 执行：

```powershell
py -3.11 -m pip install -r requirements.txt
Copy-Item config/environment.example.json config/environment.json
```

若 `config/environment.json` 已存在，请保留现有文件并核对以下本机路径配置：

| 配置字段 | 说明与示例 |
|---|---|
| `matlab_root` | MATLAB 安装根目录，例如 `D:/Matlab/R2026a`（留空时自动从系统 `PATH` 查找） |
| `labview_exe` | `LabVIEW.exe` 完整路径，例如 `C:/Program Files/National Instruments/LabVIEW 2026/LabVIEW.exe` |
| `tcp_host` / `tcp_port` | 与 LabVIEW VI 保持一致，固定为 `127.0.0.3` 与 `18022` |

运行 `py -3.11 tools/cli.py doctor` 可一键自检 Python、MATLAB 与 LabVIEW 路径。首次使用 MATLAB 前请先单独打开一次完成登录激活。

---

### 2. 启动系统与界面导览

1. 在项目根目录双击 **`start.cmd`**，**保留弹出的黑色服务窗口不要关闭**。
2. 等待黑框输出 `READY` 后，系统会自动打开 **LabVIEW `Controller.vi`** 与独立的 **`Simulink Workbench`** 窗口（首次启动会自动从 `demo/five_day_native.zip` 解压预置的五天正式结果）。
3. 在 `Controller.vi` 左上角点击**白色向右运行箭头**，确认右上角 **`Current Task Playback (TXT)` 开关处于关闭状态**（软件仿真期间保持关闭，连接实体沙盘准备发送 UDP 时再打开）。

![Simulink Workbench 五天默认恢复模板界面](docs/images/workbench-5day.png)

**`Simulink Workbench` 各区域功能一览：**

- **顶栏（场景与全局参数）**：
  - `Scenario`：切换 `5-Day Recovery`（五天暴雨灾后恢复默认模板）或 `Custom`（新建空白自定义多日场景）。
  - `Days` `[-]` / `[+]`：动态增减模拟天数（缩短天数若会移除某日专属预测或事件，会先弹窗列出明细供确认）。
  - `Playback (s)`：选择沙盘总回放秒数（`60`、`120`、`240`、`600` 秒，默认 `120` 秒）。
- **日期页签栏（`D1` … `DN`）**：点击切换当前日期，左右两栏同步刷新；已加载专属预测的日期显示 `D3 (Custom)`，在编辑器中保存但尚未加载时橙色高亮显示 `D3 (Pending)`。
- **左栏（`<Day> Forecast` 预测对比与编辑）**：切换 `Device`（`Hospital`、`CommCenter`、`ResArea1`、`ResArea2`、`PV1`、`PV2`、`WT1`），橙色虚线 `Shared` 表示共用基础预测，青色实线表示当日已加载预测；勾选 `Edit Shared` 可编辑共用预测。
- **右栏（`<Day> Events` 当日整点物理事件）**：按时间顺序列出当天事件（含极简英文摘要与底层五元组），通过 `Add`、`Edit`、`Delete` 弹窗点选修改，无需手写字段名。
- **底部栏（`Timeline`、执行与结果切换）**：自动汇总跨日事件时间线；提供 `Check`、`Run N Days`、`Stage TXT`、`5-Day Demo` 四个主操作按钮，以及 `Results` 下的 `All` / `D1` … `DN` 视图切换按钮。

> **防误关重开工作台**：若不小心关掉了 `Simulink Workbench` 窗口，无需关闭 LabVIEW——直接在 `Controller.vi → Day Simulation` 页面的 **`Action`** 输入框输入 **`gui`** 并勾选 **`Submit`**（或再次双击 `start.cmd`），工作台会立即重新弹出。

![LabVIEW Day Simulation 面板引导与快捷指令入口](docs/images/day-control-panel-en.png)

---

### 3. 两种完整实操回路

#### 回路一：10 秒快速演示回路（免等 MATLAB，直接展示五天灾后恢复与沙盘装载）

适用于现场答辩或快速联调，直接读取已验证的五天原生 Simulink 结果（当前任务 `91a78d425c1f4acf9a9f818246c2b907`，覆盖断网全黑 → 医院孤岛 → 分区扩供 → 主网重联共 7,201 个分钟测点）：

1. 启动 `start.cmd`，在工作台加载默认五日恢复模板并保留其原始事件和预测。启动器会从仓库安装配套量测和冻结输入。
2. 点击底部 **`5-Day Demo`**，再点击旁边的 **`Stage TXT`**。
3. 核对工作台底部状态栏显示 `TXT Ready  120 s  2520 cmds`，同时 `Controller.vi` 左上角 `script Status` 变为 当前任务的就绪状态。也可直接下载[已生成的 120 秒 commands.txt](demo/native_hourly_recovery/commands.txt)。
4. 点击工作台底部 `Results` 行的 **`All`** 或 **`D1` … `D5`**，再切换到 `Controller.vi` 顶部的 **`Results`** 页面，即可查看全程或单日的四路储能 SOC、里程碑汇总表、13 节点功率、医院三曲线（基础需求 / 有效输入 / 实测供电）与开关状态。
5. **免重算切换回放速度**：若想改为 60 秒快放，只需将顶栏 `Playback (s)` 改为 **`60`** 后再点一次 **`Stage TXT`**，不到 1 秒即可从同一份测量结果重新生成并装载 `60 s` 指令，无需重跑 MATLAB。
6. 现场沙盘网络与设备核对无误后，打开 `Controller.vi` 右上角 **`Current Task Playback (TXT)`** 开始硬件回放，结束后关闭开关。

![LabVIEW Results 页面展示五天原生 Simulink 四路储能 SOC 与汇总表](docs/images/results-5day-simulink.png)

---

#### 回路二：自定义多日预测与事件并运行原生 Simulink 闭环

> **耗时参考**：首次仿真含模型副本构建与智能体调度收敛开销；实测 **2 天约 2.7～3.5 分钟**，**5 天约 8.4 分钟**，**6 天约 11.7 分钟**。现场交互演示自定义重跑建议优先选用 **2 天场景**。

1. **创建或调整天数**：在 `Scenario` 选择 **`Custom`**（默认新建 2 天空白场景），或在现有场景点 `+` / `-` 调整天数（例如扩至 6 天测试 `D6`）。
2. **用鼠标编辑某天（如 `D3`）的预测曲线**：
   - 点击日期页签 **`D3`**，左栏 `Device` 选择目标设备（如 **`Hospital`**）。
   - 点击 **`Edit Forecast`**，等待 MATLAB **Signal Editor** 弹出。
   - 在 Signal Editor 左侧展开 `scenario`，双击目标设备右侧的**眼睛图标**显示曲线，选用上方 **Select** 工具上下拖动整点数据点（或在右侧数值表修改，保持覆盖 `00:00–23:00` 的非负有限值），按 **`Ctrl+S`（Save）** 保存。

   ![在 MATLAB Signal Editor 中展开设备并拖动修改预测曲线](docs/images/signal-editor.jpg)

   - 切回 `Simulink Workbench`，页签会自动变为橙色 **`D3 (Pending)`**（此时若误点运行会被自动拦截提醒）；点击左栏 **`Load`** 加载修改，即可在左图直观对比橙色虚线 `Shared` 与青色实线 `D3` 的差异，页签更新为 **`D3 (Custom)`**（点 `Reset` 可随时恢复继承共用预测）。

   ![Simulink Workbench 加载 D3 专属预测后的虚实双曲线对比与当日事件列表](docs/images/workbench-d3-custom.png)

3. **增删改当日整点物理事件**：
   - 在右栏点击 **`Add`**（或选中已有行点 **`Edit`** / **`Delete`**）。
   - 在弹窗中依次选择 `Time`（`00:00`–`23:00`）、`Type`（如 `Load Access`、`Grid Available`、`Grid Tie`、`Renewable Scale`、`Gen Available`、`Battery Connect`、`Arrival SOC (%)`、`Battery Power (W)`、`Note`）、`Device` 与 `Value`（`On` / `Off` 或具体数值），点击 **`Save`**。下方 `Timeline` 会实时更新。
4. **预检并启动原生 Simulink 计算**：
   - 点击 **Check** 校验场景字段、事件与预测引用。实际收敛状态由运行中的原生共识模型给出。
   - 检查通过后点击 **`Run N Days`**：状态栏实时显示运行秒数与 `Job ID`。
5. **查看实测响应与播放 TXT**：
   - 仿真完成瞬间，系统会自动刷新 `LabVIEW Results` 并将新生成的 `commands.txt` 安全装载到 `runtime/current_commands.txt`（播放开关关闭时）。
   - 点击工作台底部 `All` 或任意 `Dk` 按钮并在 `Controller.vi → Results` 查看实测响应曲线，核对无误后即可用于沙盘播放。

---

### 4. LabVIEW `Action` 快捷指令与旧入口兼容

除使用 `Simulink Workbench` 鼠标点选外，`Controller.vi → Day Simulation` 中的 **`Action`** 输入框支持以下无符号纯单词指令及向后兼容入口：

| 类别 | `Action` 指令 | 作用说明 |
|---|---|---|
| **多日工作台快捷指令** | `gui` | 打开或将 `Simulink Workbench` 切至前台 |
| | `template` / `new 2` | 加载五天恢复模板 / 新建 2 天自定义场景 |
| | `d3` 或 `day 3` | 切换到第 3 天（支持 `d1`…`dn`） |
| | `check` | 检查当前多日场景可行性 |
| | `demo` | 选中五天正式原生结果并推送至 `Results` |
| **原有单日原生流程** | `validate` / `prepare` / `run` / `results` | 单日（24h）事件表校验、模型参数检查、单日原生仿真、重读已完成单日结果 |
| | `edit_profile` / `load_profile` / `default_profile` | 单日全局预测的 Signal Editor 打开、加载与恢复默认 |
| **旧版 Python 试算（非电气模型）** | `storyline` / `load_five_day_events` / `run_five_days` / `stage_five_day` / `run_recovery` / `run_expansion` | 旧版逐小时理想母线能量平衡试算（保留用于历史对比，在 `Results` 表首行显式标注 `Python Hourly Estimate`，与原生 Simulink 严格区分） |

离线批处理命令行工具同样保留：`py -3.11 tools/multiday.py <draft.json> new|edit|load|inherit|resize|freeze`。

---

### 5. 目录结构、沙盘映射规则与物理模型说明

#### 核心目录与产物位置

| 路径 | 内容说明 |
|---|---|
| `start.cmd` / `tools/launch.py` | 唯一推荐启动入口：校验端口与播放绑定、启动桥接服务、同启 LabVIEW 与 `Simulink Workbench` |
| `python/multiday_gui.py` | 纯英文可视化多日工作台源码 |
| `matlab/multiday_reference/` | 随仓库分发的只读单日参考模型副本与测量探针构建脚本 |
| `demo/five_day_native.zip` | 预置五天正式原生结果包（首次启动自动解压至 `runs/stage03_regulated_03`） |
| `runs/<job_id>/` | 每次多日任务的冻结输入（`scenario.json`、`hours.json`、`profiles/*.mat`）及永久归档的 `commands.txt`、`commands_manifest.json`、`playback_timeline.json` |
| `runs/<job_id>_native/` | 同一任务的原生 Simulink 输出（`simulation_output.mat`、`measured.csv`、`applied_hours.mat`、`run.json`） |
| `runtime/current_commands.txt` | **LabVIEW 播放器唯一激活读取文件**（安全装载时由当前任务的 `commands.txt` 原子覆盖） |
| `logs/bridge.log` | 后台 TCP 桥接服务与 MATLAB 引擎调用日志 |

#### 沙盘 21 台硬件设备映射口径

每次导出将 `1440×N + 1` 个分钟级 Simulink 样本按整点 `[h:00, h+1:00)` 聚合为 `24×N` 个小时帧，每帧输出 21 条设备指令：

- **15 条馈线灯带（设备 `101..115`）**：
  - 连接储能（`DESD`）的灯带在有功传输超过 `1 W` 死区时按本地电池实测 SOC 变色：**`> 30%` 绿色**、**`20%–30%` 黄色**、**`< 20%` 红色**；
  - 不直接连接电池的普通线路在有效传输时显示**绿色**（主网 `115` 号灯带按 `实测联络电流 GridCurrent × 500 V` 映射，其余支路无独立支路功率表，采用端点注入代理并在 `commands_manifest.json` 中逐条注明）；
  - 未来 1～2 小时内计划恢复接入且当前熄灭的区段，显示**低亮度慢速蓝色短灯段预告**（仅视觉预告，实际底座仍保持断开）；断开或功率 `≤ 1 W` 时熄灭。
- **4 块储能 OLED 屏（设备 `51..54`）**：显示整点起始实测 `SOC (%)` 与真实端电压 `V`（隔离断开时写 `0` 熄屏）。
- **1 台风机电机（设备 `81`）**：`WT1` 实测出力 `> 1 W` 时发送 `PWM 255`，否则发送 `0`。
- **1 台继电器底座控制器（设备 `91`）**：取整点后 `+1 min` 至 `+59 min` 稳定实测开关 `DaySwitch_*` 与主网联络状态编码位掩码，控制医院、通信站、住宅区及储能底座指示灯。

#### 多日物理模型说明与已知边界

- **孤岛构网假设**：区域停电孤岛运行期间，模型副本在 `Gen1` 端口启用 `500 V` 下垂调压（`0.25 Ω`）、`0–8 A` 限流与 `5 F` 直流母线缓冲。每日储能功率由 Simulink 原生共识求解。
- **已知数据特征**：工程原始 `CommCenter` 负荷预测较高，五天模板在 `D2` 断网前并网期有 27 个小时端电压处于 `435.40–450 V`（已透明记录于 `commands_manifest.json` 的 `physical_check_exceptions`，不影响运行与沙盘回放）。

---

### 6. 常见问题与离线回归测试

| 现象 | 排查与解决方法 |
|---|---|
| 双击 `start.cmd` 未出现 `READY` | 运行 `py -3.11 tools/cli.py doctor` 核对路径，查看 `logs/bridge.log`；若旧版桥接占用端口，运行 `py -3.11 tools/stop_bridge.py` 后重开 |
| 误关了 `Simulink Workbench` | 在 LabVIEW `Day Simulation` 的 `Action` 输入 `gui` 点 `Submit`，或重新双击 `start.cmd` |
| 点 `Run N Days` 提示 `Pending forecast` | Signal Editor 保存修改后尚未加载；点击左栏 `Load`（放弃修改则点 `Reset`）后再运行 |
| 刚打开软件时 `Controller.vi` 显示无当前任务 | 正常安全保护机制：每次新会话默认清空 `current_commands.txt` 防误播；运行当前模板后装载同源 TXT |
| 迁移到另一台电脑后播放路径不匹配 | 在新电脑直接双击该目录的 `start.cmd`；当 `Controller.vi` 处于空闲未运行态时，启动器会自动校验并重绑定本地 `runtime/current_commands.txt` |

在项目根目录执行以下命令可运行离线自动化回归测试套件（当前共 **116 项测试**）：

```powershell
py -3.11 tools/run_checks.py
```

---

## English Quick Start

1. **Prerequisites**: 64-bit Python 3.11, LabVIEW 2026, and licensed MATLAB R2026a/R2026b (Simulink, Stateflow, Simscape, Simscape Electrical, MATLAB Engine for Python) on Windows. Run `py -3.11 -m pip install -r requirements.txt`, copy `config/environment.example.json` to `config/environment.json`, set `matlab_root` and `labview_exe` (`127.0.0.3:18022`), and verify with `py -3.11 tools/cli.py doctor`.
2. **Launch**: Double-click `start.cmd` (keep the console open). Both LabVIEW `Controller.vi` and **`Simulink Workbench`** open automatically, and the bundled 5-day formal dataset (`demo/five_day_native.zip`) is unpacked on first launch if missing. Click the LabVIEW Run arrow and keep **Current Task Playback (TXT)** off during software runs. If the workbench is closed, enter `gui` in LabVIEW **Day Simulation → Action** and click **Submit**.
3. **Current five-day run**: Load the recovery template, click Check, then Run 5 Days. Use All or D1–D5 to view the results. Stage TXT re-exports the measurements at the selected playback duration. For the bundled five-day run, load the default five-day recovery template, select 5-Day Demo, then Stage TXT. The launcher installs its measurements and frozen inputs locally.
4. **Custom Multi-Day Simulink Run**: Set `Scenario` to `Custom` or adjust `Days` (`-` / `+`). Select a day tab (`D1`–`DN`) and `Device`, click **`Edit Forecast`** to adjust and save curves in MATLAB Signal Editor, then click **`Load`** when the tab highlights `(Pending)`. Use **`Add` / `Edit` / `Delete`** to manage hourly events, click **`Check`**, and click **`Run N Days`**. Upon completion, native Simulink measurements automatically update LabVIEW **Results** and stage `runtime/current_commands.txt` (when playback is off).
5. **Tests**: Run `py -3.11 tools/run_checks.py` to execute the 116 offline unit and contract checks.
