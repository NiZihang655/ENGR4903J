# ENGR4903J 微电网仿真与沙盘控制 / Microgrid Simulation and Sandbox Controller

[中文说明](#中文说明) · [English documentation](#english-documentation)

## 当前单日版本 / Current single-day update

单日仿真完成后，Python 使用四块电池的分钟 SOC 生成沙盘 TXT。电池相邻且正在传输的灯带在 SOC > 30% 时为绿，20%–30%（含两端）为黄，10%–20%（不含 20%）为红。放电下限为额定容量的 10%，触底后允许回充。无电池端点的传输线为蓝，断开或空闲的线熄灭。故障与限容写入事件记录。应急示例见 [soc_emergency_day.json](config/soc_emergency_day.json)，操作见[灯带与分钟事件](docs/分钟馈线展示事件操作说明.md)。

Day Simulation 仅保留事件与执行控制；初始 SOC 固定为 50%，调度日末目标为 50%。全部五张图和实际日末 SOC、目标、百分点偏差已集中到 Controller 的 Results。事件表统一使用 HH:MM，物理事件为整点 HH:00，馈线展示事件可到分钟；最新 42 行示例的原因已改为英文。

The current SOC algorithm snapshot and forecasts are under `simulink/`. The previous 20% floor release passed 79 model checks and produced 154 commands. The 10% floor release colours active battery feeders from measured minute SOC and records the palette in each new command manifest.

本版实测：[应急场景与 TXT 核对结果](docs/integration/soc_feeders_20261114/emergency.json)。单日应急任务通过 85 项模型检查。DESD2 的 F108 在 08:15 变黄，10:21 变红，回充后在 12:55 变黄、13:52 变绿。该任务共 218 条指令，按返回的 job ID 查找 TXT。原始模型附带的 `simulink/README.md` 中 20% 的说明属于旧模型；当前参数见 `simulink/initAgents_f.m`。

- [本次改动与运行证据](docs/单日模拟与界面发布_20261109.md)
- [项目交接：文件、入口、复现、限制与下一步](docs/项目交接_20261110.md)
- 最新输入：[rainstorm_soc50_latest_20261109.json](config/rainstorm_soc50_latest_20261109.json)

## 中文说明

本项目在 Windows 上配置一天的微电网场景，通过 MATLAB/Simulink 计算功率与储能变化，在 LabVIEW 查看结果，并导出沙盘控制 TXT。当前版本为 `v6_soc_feeders`。

### 工作流与目录

`start.cmd → tools/launch.py → labview/Controller.vi → python/service.py → python/scenario.py → matlab/run_latest_v2_day.m → python/sandbox.py → commands.txt`。

- `config/` 保存设备映射、场景示例和环境配置模板。
- `labview/` 保存主界面、单日输入面板、子 VI、控件和项目文件。
- `python/` 负责 TCP 请求、输入校验、结果整理和 TXT 导出。
- `matlab/`、`simulink/` 保存模型构建、仿真、验证程序、基础模型和预测输入。
- `tools/`、`tests/` 保存启动工具、诊断和回归测试。
- `runs/<job-id>/` 保存每次任务的输入、独立模型、MAT、CSV 和 TXT。`runtime/` 保存当前播放副本，`logs/` 保存运行记录。
- `docs/`、`evidence/` 保存说明、验收与执行证据。

### 环境与安装

需要 Windows、Git、64 位 Python 3.11、LabVIEW 2026，以及授权的 MATLAB R2026a 或 R2026b。模型需要 Simulink、Stateflow、Simscape、Simscape Electrical 和 MATLAB Engine。现有原生运行证据使用 R2026a，R2026b 需要另行验证。

下方 English Setup 提供可直接复制的安装命令。新电脑先安装 `requirements.txt`，将 `config/environment.example.json` 复制为 `config/environment.json`，填写 MATLAB 和 LabVIEW 路径。已有配置应保留并对照模板检查。运行 `py -3.11 tools/cli.py doctor` 检查路径，再在 MATLAB 中完成授权。`doctor` 不验证许可证。

配置中 `matlab_root` 指向 MATLAB 安装根目录，`labview_exe` 指向 LabVIEW.exe。已发布 VI 对应 TCP 地址 `127.0.0.3:18022`。`demo_duration_ms` 控制一天压缩成的播放时长，`matlab_startup_timeout_seconds` 控制 Engine 启动等待。JSON 路径使用正斜杠或双反斜杠。本机配置和凭据应留在本地。

### 操作步骤

#### 使用 Signal Editor 调整预测输入

在 Day Simulation 的 Action 输入框填入 `edit_profile` 并点击 Submit，打开 MATLAB Signal Editor。展开 `scenario`，双击设备行的眼睛图标显示曲线。选择“选择”工具后拖动数据点，点击保存。回到 LabVIEW，输入 `load_profile` 并点击 Submit，状态显示 `profile_loaded` 后，使用 `validate`、`run` 和 `results`。

支持 PV1、PV2、WT1、Hospital、CommCenter、ResArea1 和 ResArea2。新建曲线的横轴以小时为单位，早期编辑文件以秒为单位。加载时对每个整点使用最近一个之前的值，按阶梯保持生成 24 个小时输入。输入须覆盖 00:00–23:00，时间严格递增，功率为有限非负数。事件倍率继续作用于所加载的预测，电气隔离仍由事件表控制。

输入 `default_profile` 并提交可以切回仓库默认预测。加载后的预测持续用于后续 LabVIEW 单日请求，直到切回默认或加载其他修改。每个任务将所选预测副本保存为 `forecast_input.mat`，其 SHA-256 纳入场景身份，结果查询要求相同的事件和预测。编辑文件及预测快照位于本机 `runtime/forecast_editor/`，复制或迁移已完成任务时请保留任务的原始数据。当前操作使用 Action 和 Submit，编辑曲线在弹出的 Signal Editor 中显示。

1. 双击 `start.cmd`，它使用 `py -3.11` 对应的 Python。虚拟环境用户可使用该环境的 Python 执行 `tools/launch.py`。
2. 出现 `READY v6_soc_feeders` 后，在打开的主 VI 点击 Run 箭头，打开 Day Simulation。
3. Day Simulation 不再提供 Initial 输入，四个储能初始 SOC 固定为 50%，调度日末目标为 50%。运行后在 Results 查看实际日末值及目标偏差。
4. 事件表按 `HH:MM | object_type | object_id | property | value` 填写。物理事件只接受整点 `00:00`–`23:00`（兼容旧整数小时），组件支持 `enabled` 和 `power_scale`，电气及通信连接支持 `closed`。
5. 馈线展示事件使用 `HH:MM | display_feeder | F106 | fault | {"value":true,"reason":"Fault indication"}`。支持的状态及恢复规则见[分钟馈线说明](docs/分钟馈线展示事件操作说明.md)。
6. 先提交 `validate`，成功后提交 `run`，等待 `completed`。`prepare` 只检查模型参数，`results` 使用完全相同的输入读取保存结果。
7. 按返回的 job ID 打开 `runs/<job-id>/commands.txt` 和 `commands_manifest.json`。播放副本位于 `runtime/current_commands.txt`，若发布被播放保护延后，可停止播放后再次获取 `results`。

命令行也可通过 `py -3.11 tools/cli.py submit <场景JSON> --operation run` 使用相同后台流程。当前 50% SOC 剧本见 [rainstorm_soc50_latest_20261109.json](config/rainstorm_soc50_latest_20261109.json)；[历史输入](evidence/full_day_20261107/input_tables.json)采用旧 SOC 合同，不能直接当作当前默认输入。

### 输出、测试与限制

任务目录包含 `compiled.json`、`simulation_output.mat`、`run_result.json`、带时间戳的功率/SOC/电压 CSV、`commands.txt`、`commands_manifest.json` 和展示追踪记录。`Output/` 保存任务预测数据。Git 对 `runs/` 只保留 TXT、命令清单、验证报告、初始 SOC 验证和结果图，需要再次加载结果时应另行保留完整任务目录。

运行 `py -3.11 tools/run_checks.py` 执行离线测试，记录位于 `logs/regression_final.log`。当前原生结果检查为 `tools/verify_results_panel.py`，需已完成新单日任务的 LabVIEW 会话；`verify_soc_native.py` 是它的兼容入口。已有单日物理计算、图表、TXT 导出和局部回环证据，完整硬件验收仍待完成。

五天连续物理仿真、跨日 SOC、Raspberry Pi/CHIL 集成尚待完成。分钟馈线事件属于展示层，物理事件使用小时分辨率。馈线流向与主网功率来自可视化估计。发布保护仍存在检查与替换之间的并发窗口，新电脑端到端启动和额外驱动依赖需要验证。

### 常见问题与协作

启动失败先检查本地配置、`doctor` 和 `logs/bridge.log`。MATLAB 错误检查 Engine、许可证和工具箱。VI 缺依赖时保留完整 `labview/` 目录并打开 `SandboxControl.lvproj`。端口冲突检查 18022 的监听进程。预测缺失检查 `simulink/Output/forecasted_data_1h.mat`。结果缺失检查任务日志和输入是否与保存任务一致。

开发前 fetch 并查看更新，在约定同步时对干净 main 使用 `pull --ff-only`。使用个人分支、相关检查和集中提交。修改 VI、SLX、MAT 前协调版本。详见 [CONTRIBUTING.md](CONTRIBUTING.md)、[CHANGELOG.md](CHANGELOG.md) 与[功能验收矩阵](docs/功能验收矩阵.md)。

## English documentation

# ENGR4903J Microgrid Simulation and Sandbox Controller

This Windows project lets the SJTU team configure a one-day microgrid scenario, run a MATLAB/Simulink model, inspect power and storage results in LabVIEW, and export commands for the physical sandbox. The current repository version is `v6_soc_feeders`. The local simulation and hardware playback have separate verification records.

## System architecture

1. `start.cmd` runs `tools/launch.py`, which checks or starts the Python service and opens `labview/Controller.vi`. Start the VI with the LabVIEW Run arrow.
2. The **Day Simulation** panel submits a scenario to `python/service.py` over local TCP. `python/scenario.py` validates the tables and compiles physical inputs and display events. `validate` checks input, `prepare` checks model parameters, `run` computes a day, and `results` loads a saved run that matches the scenario.
3. Python uses MATLAB Engine to call `matlab/run_latest_v2_day.m`. The builder creates a job-local copy of the Simulink model and applies the forecast, electrical and communication events, and initial storage energy. MATLAB verifies and exports the timed results.
4. Python returns graph data over TCP and generates `commands.txt` from verified traces and display rules. The playback handoff checks task identity and publishes `runtime/current_commands.txt`. Starting playback in LabVIEW can send UDP commands to physical devices.

## Repository layout

| Path | Purpose |
|---|---|
| `config/` | Shared sandbox mapping, local environment template and scenario example |
| `docs/`, `evidence/` | Operating instructions, acceptance records and change evidence |
| `labview/` | `Controller.vi`, panel VIs, project and controls. Historical copies are under `unused/`. |
| `matlab/`, `simulink/` | Model build, run and verification scripts, base model, resources and forecasts |
| `python/` | TCP service, scenario compiler, result processing and sandbox publication |
| `tools/`, `tests/` | Launcher, diagnostics, regression tests and verification tools |
| `runs/`, `runtime/`, `logs/` | Job data, current playback handoff and diagnostics. Some historical snapshots are tracked. |

## Prerequisites

- Windows and Git. The project uses Windows paths and LabVIEW COM. The minimum Windows release has not been established.
- 64-bit Python 3.11 with the Windows `py` launcher. Install the packages listed below.
- Licensed LabVIEW 2026 with COM access. The integrated VIs have been used with this version. Verify any site-specific device drivers before hardware work.
- Licensed MATLAB R2026a or R2026b with Simulink, Stateflow, Simscape, Simscape Electrical and MATLAB Engine for Python. Existing native evidence uses R2026a. The backend also accepts R2026b, which requires separate verification. The configured MATLAB root must contain `extern/engines/python/dist`.

## Setup on a Windows computer

In PowerShell, choose an unused environment directory outside the checkout. The commands below use an environment under your user profile.

```powershell
git clone https://github.com/NiZihang655/ENGR4903J.git
Set-Location ENGR4903J
$engr4903Env = Join-Path $env:USERPROFILE 'ENGR4903J-venv'
py -3.11 -m venv $engr4903Env
$engr4903Python = Join-Path $engr4903Env 'Scripts/python.exe'
& $engr4903Python -m pip install -r requirements.txt
Copy-Item config/environment.example.json config/environment.json
Test-Path labview/Controller.vi, simulink/simulator_uncertainty.slx, simulink/Output/forecasted_data_1h.mat, config/sandbox.json
& $engr4903Python tools/cli.py doctor
```

Use `Copy-Item` for a fresh checkout. If a local configuration already exists, keep it and compare its keys with the template. All four path checks should return `True`. Review the `doctor` output for path errors. The diagnostic resolves installations without starting MATLAB or validating licenses. Open MATLAB separately to finish any first-time sign-in and license activation.

| Configuration | How to use it |
|---|---|
| `config/environment.example.json` | Shared starting point with the integrated VI loopback endpoint |
| `config/environment.json` | Optional machine-specific overrides; settings start from the shared example. |
| `matlab_root` | MATLAB installation root. An empty value searches for `matlab` on `PATH`. |
| `labview_exe` | Full path to `LabVIEW.exe`. An empty value checks the default LabVIEW 2026 installation. |
| `tcp_host`, `tcp_port` | `127.0.0.3` and `18022` for the shipped VI. Keep the VI and backend matched. This is the local TCP endpoint. |
| `demo_duration_ms`, `matlab_startup_timeout_seconds` | TXT playback duration and MATLAB Engine startup timeout |
| `storage_profile`, `algorithm_identity` | Rated-capacity SOC contract and source identity; keep matched with the model snapshot. |
| `model_source` | Optional external algorithm directory; the default is this checkout's `simulink/`. |
| `config/sandbox.json` | Shared mapping from model outputs to sandbox device commands |

Use forward slashes or escaped backslashes in JSON paths. Keep environment files and credentials out of commits. The optional `environment.local.json` override also belongs on the local machine and currently needs manual exclusion if used.

## Run a scenario

1. With the virtual environment above, run `& $engr4903Python -B tools/launch.py`. For the double-click workflow, install `requirements.txt` into the interpreter selected by `py -3.11`, then open `start.cmd`. Both invoke the same launcher. `start.cmd` does not select the virtual environment above.
2. Look for `READY v6_soc_feeders` in the launcher output. The launcher opens `labview/Controller.vi`. Click **Run** and open **Day Simulation**.
3. Initial SOC is fixed internally at 50% for DESD1–DESD4. The scheduled end-of-day target is 50%. There is no Initial table in Day Simulation; actual terminal SOC and target deviation appear in Results.
4. In the event table, enter `HH:MM | object_type | object_id | property | value`. For example, enter `08:00 | component | PV1 | enabled | false` and `12:00 | component | PV1 | enabled | true`. Physical events require HH:00; legacy integer hours remain accepted. A display-only feeder row can use `10:15 | display_feeder | F106 | fault | {"value":true,"reason":"Fault indication"}`. See the [feeder event guide](docs/分钟馈线展示事件操作说明.md).
5. Set `operation` to `validate` and press **Submit**. Expect `validated`. If rejected, read the response JSON and correct the input.
6. Set `operation` to `run` and press **Submit**. Wait for `completed`; MATLAB startup and simulation take time. Check the job ID and simulation status, then open Results for the five plots and day-end table. Use `results` with identical inputs to retrieve a matching local job.
7. Check **Current Task Playback (TXT)** above Day Simulation for the published task. Leave playback off for a software-only demonstration. The toggle can send real UDP commands. If publication is deferred, stop playback and request `results` again with the same input.

## Outputs and retention

Find the task under `runs/<job-id>/`. `Output/` holds the forecast copied for the job and any model-generated files saved there. The job root holds `simulation_output.mat`, compiled inputs, verification and trace files, `commands.txt`, and its manifest. Use the job ID from the response to locate the original data. `runtime/current_commands.txt` is the replaceable playback copy.

The Git retention rule for `runs/` keeps commands, their manifest, verification reports and the result plot. Model copies, forecasts and raw MAT/CSV data remain local. Preserve the full job separately if it must be loaded using `results` or exported again. Generated caches and local configuration belong on the local machine. Review changes under `logs/` and `runtime/` before staging because the repository already tracks some historical artifacts.

## Testing and verification

Run `& $engr4903Python tools/run_checks.py` from the root for the offline Python suite, including protocol and exporter checks. It writes `logs/regression_final.log`. Run `tools/verify_results_panel.py` for a read-only comparison with a completed native LabVIEW result. `tools/verify_soc_native.py` now forwards to this fixed-50% workflow; the old editable-initial-SOC verifier is retired. Native model `prepare` checks parameters and initialization. `run` executes and verifies the physical model.

The existing records document a completed physical single-day run, chart data and TXT publication. They also cover Python playback loopback and a native single-frame UDP loopback. See the [acceptance matrix](docs/功能验收矩阵.md), [operating guide](docs/集成主终端说明.md) and [publication changes](docs/事件界面与播放保护变更.md).

## Known limitations

- Raspberry Pi/CHIL backend integration, five-day physical simulation and SOC carry-over remain pending.
- Minute-resolution feeder events are display annotations. The physical scenario uses hourly events. Legacy timeline and topology panels remain separate from the active event table.
- Native full-file playback and physical device behavior remain unverified. The publication guard checks playback state before updating and still has a race if playback starts just after the check.
- Fresh-machine end-to-end startup and third-party VI or driver requirements beyond the existing evidence require verification.

## Troubleshooting

| Symptom | Check |
|---|---|
| Missing configuration or service fails to start | Create the local configuration from the template. Run `tools/cli.py doctor` with the same Python interpreter and inspect `logs/bridge.log`. |
| MATLAB root, Engine or toolbox error | Verify the installed root, Engine distribution, license and required products. Confirm that the backend uses 64-bit Python 3.11. |
| LabVIEW fails to open or VI dependencies are missing | Check `labview_exe`, COM access and the project tree in `labview/SandboxControl.lvproj`. Keep the full `labview/` folder together. |
| TCP timeout or port already in use | Verify the configured endpoint and launcher `READY` message. Use `Get-NetTCPConnection -LocalPort 18022` to identify the listener. |
| Model reports missing forecast | Check `simulink/Output/forecasted_data_1h.mat` in the checkout and the task's `Output/` copy. |
| Graphs or TXT missing | Inspect the terminal response and job logs. `validate` and `prepare` do not produce physical results. For `results`, check exact scenario identity and availability of full local job files. |

## Team collaboration

Clone the repository, fetch and review updates before starting work, and pull with `--ff-only` on a clean `main` when synchronization is agreed. Develop on a personal branch, run relevant checks, commit focused changes and push the branch for a pull request. Coordinate before editing VI, SLX or MAT files. See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

## Week 6 reports / 第六周报告

- [完整数据流](docs/week6/nzh_01_LabVIEW到TXT完整数据流.md)
- [文件改动与组会讲解](docs/week6/nzh_02_本周文件改动与组会讲解.md)

## 跨电脑路径与迁移 / Paths and migration

### 中文

启动器现在会在 Controller 停止时，将程序框图内两个 TXT 路径值绑定到当前仓库的 `runtime/current_commands.txt`，重新导出核对后才保存 VI。直接绕过启动器打开 VI，仍可能使用上次保存的电脑路径；正常使用应经过 `start.cmd` 或 `tools/launch.py`。

1. 新电脑可从 `config/environment.example.json` 创建本机 `config/environment.json`，配置 MATLAB 和 LabVIEW 安装路径。共享默认设置在 example 中，本机文件只覆盖所需字段，不能上传。
2. 保留完整目录结构，从本地盘通过启动器打开 Controller。默认算法来自仓库 `simulink/`；若配置外部 `model_source`，须保持算法身份与该目录匹配。
3. 目录改变后先正常停止 Controller，再启动。若当前运行中的 VI 仍绑定旧路径，启动器会报错并要求正常停止，避免在播放过程中更换文件。
4. 目前采用原生字符串导入重绑定，尚未改成 Current VI Path → Strip Path twice → Build Path 的动态框图接线。只核对当前目录的原生绑定；跨电脑全链路仍需按交接说明复现。
5. 历史导出可能包含 `D:/SJTU/2026aut/ENGR4903/project` 等原开发目录，属于历史来源记录。不要直接运行旧任务模型或将旧路径当作新电脑入口。

|位置|可移植性与注意事项|
|---|---|
|start.cmd、python/、生产 tools/launch.py|启动入口及项目资源相对源码位置定位|
|config/environment.json、environment.local.json|每台电脑配置安装目录，均已忽略|
|labview/SandboxControl.lvproj|项目内VI使用相对URL，NI依赖使用vilib标识；需安装相应LabVIEW组件|
|Controller.vi TXT路径|启动器在停止状态重绑定并核对；绕过启动器可能沿用上次保存的路径|
|matlab/build_latest_v2_day.m|按自身位置找基础模型和依赖，生成任务时写入本机路径|
|runs中的清单与结果JSON|含历史运行的绝对路径，是来源记录，不能直接当作新电脑可执行路径|
|任务SLX及DayJobConfiguration|绑定原任务路径，应在新电脑从基础模型重新生成|
|runtime/current_task.json|本机运行时重新发布生成，不随仓库同步|
|docs/evidence中的路径|历史记录可能保留原机目录，不代表生产代码依赖；离线阅读时按本地仓库映射|
|tools/inspect_ui_guard.py等一次性维护工具|部分从调用时工作目录推导路径，日常启动不调用；重用前检查路径假设|

Git中的精选runs仅用于查看结果，缺少原始MAT/CSV时无法执行results重载或重新导出。新电脑需要用同一输入重新run。端口127.0.0.3:18022虽然不是文件路径，也必须与VI一致，单改环境JSON不能自动修改VI端口。

### English

The launcher now rebinds both TXT path entries in an idle Controller VI to the current checkout's `runtime/current_commands.txt`, exports them again for verification, then saves the VI. Always launch through `start.cmd` or `tools/launch.py`; opening a saved VI directly can retain the previous computer's path.

Keep local installation overrides in the ignored `config/environment.json` or `environment.local.json`. The shared example supplies portable defaults. If a running Controller still points elsewhere, stop it normally and restart; the launcher refuses to change that binding while running. The default algorithm source is the repository's `simulink/` snapshot.

This is verified native string rebinding, not dynamic Current VI Path → Build Path wiring. Full fresh-machine acceptance remains separate. Historical exports and generated job models may retain original developer paths; generate a new job in the new checkout.

Python and the MATLAB builder locate production project resources from their source locations. The project file uses relative VI URLs and NI vilib references. Generated job models and result manifests can contain historical absolute paths; rebuild jobs on the new computer. Curated Git results omit raw MAT/CSV dependencies and cannot by themselves support saved-results reload. Maintenance scripts and historical documentation may assume the original working directory. Keep the shipped VI TCP endpoint matched with configuration.

## Historical developer checkout / 历史开发目录记录

此前开发记录使用 `D:/SJTU/2026aut/ENGR4903/project`。这不是新电脑必须采用的目录；从自己当前克隆目录的 `start.cmd` 启动。历史 evidence、结果清单及任务模型可能保留旧路径作为来源记录；需要继续运行模型时从当前基础模型创建新任务，避免直接运行旧任务 SLX。Python/MATLAB 主入口从源码定位新目录。

Earlier developer records use `D:/SJTU/2026aut/ENGR4903/project`. This is not a required checkout location; start from your own checkout. Historical evidence and generated task models may retain their original paths; generate a new task from the base model for further simulation.
