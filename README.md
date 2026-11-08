# ENGR4903J 微电网仿真与沙盘控制 / Microgrid Simulation and Sandbox Controller

[中文说明](#中文说明) · [English documentation](#english-documentation)

## 中文说明

本项目在 Windows 上配置一天的微电网场景，通过 MATLAB/Simulink 计算功率与储能变化，在 LabVIEW 查看结果，并导出沙盘控制 TXT。当前版本为 `v5_integrated`。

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

1. 双击 `start.cmd`，它使用 `py -3.11` 对应的 Python。虚拟环境用户可使用该环境的 Python 执行 `tools/launch.py`。
2. 出现 `READY v5_integrated` 后，在打开的主 VI 点击 Run 箭头，打开 Day Simulation。
3. 初始表按 `storage | DESD1 | soc_percent | 30` 填写四个储能设备。百分比直接填写 0–100，四行必须齐全。
4. 事件表按 `hour | object_type | object_id | property | value` 填写。物理事件使用 0–23 的整数小时，组件支持 `enabled` 和 `power_scale`，电气及通信连接支持 `closed`。
5. 馈线展示事件使用 `HH:MM | display_feeder | F106 | fault | {"value":true,"reason":"故障展示"}`。支持的状态及恢复规则见[分钟馈线说明](docs/分钟馈线展示事件操作说明.md)。
6. 先提交 `validate`，成功后提交 `run`，等待 `completed`。`prepare` 只检查模型参数，`results` 使用完全相同的输入读取保存结果。
7. 按返回的 job ID 打开 `runs/<job-id>/commands.txt` 和 `commands_manifest.json`。播放副本位于 `runtime/current_commands.txt`，若发布被播放保护延后，可停止播放后再次获取 `results`。

命令行也可通过 `py -3.11 tools/cli.py submit <场景JSON> --operation run` 使用相同后台流程。完整剧本输入见 [input_tables.json](evidence/full_day_20261107/input_tables.json)。

### 输出、测试与限制

任务目录包含 `compiled.json`、`simulation_output.mat`、`run_result.json`、带时间戳的功率/SOC/电压 CSV、`commands.txt`、`commands_manifest.json` 和展示追踪记录。`Output/` 保存任务预测数据。Git 对 `runs/` 只保留 TXT、命令清单、验证报告、初始 SOC 验证和结果图，需要再次加载结果时应另行保留完整任务目录。

运行 `py -3.11 tools/run_checks.py` 执行离线测试，记录位于 `logs/regression_final.log`。可选原生 SOC 验证另需 `requirements-dev.txt` 和已准备的 LabVIEW 会话。已有单日物理计算、图表、TXT 导出和局部回环证据，完整硬件验收仍待完成。

五天连续物理仿真、跨日 SOC、Raspberry Pi/CHIL 集成尚待完成。分钟馈线事件属于展示层，物理事件使用小时分辨率。馈线流向与主网功率来自可视化估计。发布保护仍存在检查与替换之间的并发窗口，新电脑端到端启动和额外驱动依赖需要验证。

### 常见问题与协作

启动失败先检查本地配置、`doctor` 和 `logs/bridge.log`。MATLAB 错误检查 Engine、许可证和工具箱。VI 缺依赖时保留完整 `labview/` 目录并打开 `SandboxControl.lvproj`。端口冲突检查 18022 的监听进程。预测缺失检查 `simulink/Output/forecasted_data_1h.mat`。结果缺失检查任务日志和输入是否与保存任务一致。

开发前 fetch 并查看更新，在约定同步时对干净 main 使用 `pull --ff-only`。使用个人分支、相关检查和集中提交。修改 VI、SLX、MAT 前协调版本。详见 [CONTRIBUTING.md](CONTRIBUTING.md)、[CHANGELOG.md](CHANGELOG.md) 与[功能验收矩阵](docs/功能验收矩阵.md)。

## English documentation

# ENGR4903J Microgrid Simulation and Sandbox Controller

This Windows project lets the SJTU team configure a one-day microgrid scenario, run a MATLAB/Simulink model, inspect power and storage results in LabVIEW, and export commands for the physical sandbox. The current repository version is `v5_integrated`. The local simulation and hardware playback have separate verification records.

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
| `config/environment.json` | Required local copy. The launcher reads it directly. |
| `matlab_root` | MATLAB installation root. An empty value searches for `matlab` on `PATH`. |
| `labview_exe` | Full path to `LabVIEW.exe`. An empty value checks the default LabVIEW 2026 installation. |
| `tcp_host`, `tcp_port` | `127.0.0.3` and `18022` for the shipped VI. Keep the VI and backend matched. This is the local TCP endpoint. |
| `demo_duration_ms`, `matlab_startup_timeout_seconds` | TXT playback duration and MATLAB Engine startup timeout |
| `config/sandbox.json` | Shared mapping from model outputs to sandbox device commands |

Use forward slashes or escaped backslashes in JSON paths. Keep environment files and credentials out of commits. The optional `environment.local.json` override also belongs on the local machine and currently needs manual exclusion if used.

## Run a scenario

1. With the virtual environment above, run `& $engr4903Python -B tools/launch.py`. For the double-click workflow, install `requirements.txt` into the interpreter selected by `py -3.11`, then open `start.cmd`. Both invoke the same launcher. `start.cmd` does not select the virtual environment above.
2. Look for `READY v5_integrated` in the launcher output. The launcher opens `labview/Controller.vi`. Click **Run** and open **Day Simulation**.
3. In the initial table, add four rows using `storage | DESD1…DESD4 | soc_percent | 80`, with one storage ID per row. `80` represents 80%.
4. In the event table, enter `hour | object_type | object_id | property | value`. For example, enter `8 | component | PV1 | enabled | false` and `12 | component | PV1 | enabled | true`. The physical event hour is an integer. A display-only feeder row can use `10:15 | display_feeder | F106 | fault | {"value":true,"reason":"Fault indication"}`. See the [feeder event guide](docs/分钟馈线展示事件操作说明.md).
5. Set `operation` to `validate` and press **Submit**. Expect `validated`. If rejected, read the response JSON and correct the input.
6. Set `operation` to `run` and press **Submit**. Wait for `completed`; MATLAB startup and simulation take time. Check the job ID, simulation status and the five plots. Use `results` with identical inputs to retrieve a matching local job.
7. Check **Global System → Current Task Playback (TXT)** for the published task. Leave playback off for a software-only demonstration. The toggle can send real UDP commands. If publication is deferred, stop playback and request `results` again with the same input.

## Outputs and retention

Find the task under `runs/<job-id>/`. `Output/` holds the forecast copied for the job and any model-generated files saved there. The job root holds `simulation_output.mat`, compiled inputs, verification and trace files, `commands.txt`, and its manifest. Use the job ID from the response to locate the original data. `runtime/current_commands.txt` is the replaceable playback copy.

The Git retention rule for `runs/` keeps commands, their manifest, verification reports and the result plot. Model copies, forecasts and raw MAT/CSV data remain local. Preserve the full job separately if it must be loaded using `results` or exported again. Generated caches and local configuration belong on the local machine. Review changes under `logs/` and `runtime/` before staging because the repository already tracks some historical artifacts.

## Testing and verification

Run `& $engr4903Python tools/run_checks.py` from the root for the offline Python suite, including protocol and exporter checks. It writes `logs/regression_final.log`. Install `requirements-dev.txt` for the optional native SOC verifier, which requires a separately prepared LabVIEW session. Native model `prepare` checks parameters and initialization. `run` executes and verifies the physical model.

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

**当前版本仍有一个需要特别处理的 LabVIEW 路径依赖。** 2026-11-08 对当前 VI 的原生导出已确认（本机证据在 `logs/path_audit/`），历史导出 `docs/structure_cleanup/controller_after.xml` 也显示，`labview/Controller.vi` 的 TXT 读取分支中，`file (use dialog)` 路径常量指向开发电脑的 `D:/SJTU/2026aut/ENGR4903/project/runtime/current_commands.txt`。这个路径位于 Read from Text File 的程序框图输入，不应假定修改前面板文字就会改变实际读取文件。当前启动脚本只创建本机 runtime 文件，尚未自动重绑定此常量。

组员换目录或首次克隆时应执行以下步骤。

1. 从 `config/environment.example.json` 创建自己的 `config/environment.json`，配置 MATLAB 和 LabVIEW 安装路径。该文件已忽略，避免互相覆盖。MATLAB 在 PATH 中、LabVIEW 使用默认安装位置时，可保留对应字段为空。
2. 保留完整目录结构，通过 `start.cmd` 启动。Python 使用 `__file__`，MATLAB 构建器使用 `mfilename('fullpath')` 确定项目根目录，不要求每位组员使用同一盘符。
3. 在 Controller.vi 停止状态打开程序框图（Ctrl+E），找到读取 TXT 的 `Read from Text File` 节点，确认其路径输入实际指向自己仓库下的 `runtime/current_commands.txt`。目前可将旧绝对路径改成本机绝对路径，保存前确认没有误改其他文件读取节点。已有旧目录时尤其要防止无报错地读到旧任务。
4. 永久可移植的框图方案是“当前 Controller.vi 路径 → Strip Path 得到 labview 目录 → 再 Strip Path 得到仓库根目录 → Build Path 加 runtime/current_commands.txt → 连接到 Read from Text File”。这需要原生框图接线并在迁移目录下验证，目前尚未在共享 VI 实现。单独填一个裸相对字符串没有显式基准，不能作为已验证的迁移修复。
5. 若临时修改的是本机绝对路径，不要将这种机器专属 VI 修改作为共享功能覆盖队友版本。团队应协调完成上述动态路径接线后统一更新二进制 VI。

|位置|可移植性与注意事项|
|---|---|
|start.cmd、python/、生产 tools/launch.py|启动入口及项目资源相对源码位置定位|
|config/environment.json、environment.local.json|每台电脑配置安装目录，均已忽略|
|labview/SandboxControl.lvproj|项目内VI使用相对URL，NI依赖使用vilib标识；需安装相应LabVIEW组件|
|Controller.vi TXT路径|上述已知固定路径，需要本机核对或完成动态接线|
|matlab/build_latest_v2_day.m|按自身位置找基础模型和依赖，生成任务时写入本机路径|
|runs中的清单与结果JSON|含历史运行的绝对路径，是来源记录，不能直接当作新电脑可执行路径|
|任务SLX及DayJobConfiguration|绑定原任务路径，应在新电脑从基础模型重新生成|
|runtime/current_task.json|本机运行时重新发布生成，不随仓库同步|
|docs/evidence中的路径|历史记录可能保留原机目录，不代表生产代码依赖；离线阅读时按本地仓库映射|
|tools/inspect_ui_guard.py等一次性维护工具|部分从调用时工作目录推导路径，日常启动不调用；重用前检查路径假设|

Git中的精选runs仅用于查看结果，缺少原始MAT/CSV时无法执行results重载或重新导出。新电脑需要用同一输入重新run。端口127.0.0.3:18022虽然不是文件路径，也必须与VI一致，单改环境JSON不能自动修改VI端口。

### English

**The Controller VI still has a known machine-specific TXT path.** A native export of the current VI on 2026-11-08 confirmed the same dependency recorded in `docs/structure_cleanup/controller_after.xml`, which contains a `file (use dialog)` path constant pointing to the original developer checkout's `runtime/current_commands.txt`. It feeds Read from Text File on the block diagram. The launcher creates the current checkout's runtime file but does not rebind this constant.

On a new computer, create the ignored `config/environment.json` from the example and configure installed MATLAB/LabVIEW locations. Keep the repository layout and launch through `start.cmd`. With Controller.vi stopped, inspect its TXT-reading block-diagram path and set it to the local checkout's runtime/current_commands.txt if necessary. Avoid sharing a machine-specific VI path edit with teammates.

The portable block-diagram solution is Current VI Path → Strip Path twice → Build Path(runtime/current_commands.txt) → Read from Text File. This wiring has not yet been implemented and migration-tested in the shared VI. A bare relative path string alone does not establish the intended base directory.

Python and the MATLAB builder locate production project resources from their source locations. The project file uses relative VI URLs and NI vilib references. Generated job models and result manifests can contain historical absolute paths; rebuild jobs on the new computer. Curated Git results omit raw MAT/CSV dependencies and cannot by themselves support saved-results reload. Maintenance scripts and historical documentation may assume the original working directory. Keep the shipped VI TCP endpoint matched with configuration.

## Current local checkout / 当前本地版本

当前本机项目已迁移到 `D:/SJTU/2026aut/ENGR4903/project`，从本目录的 `start.cmd` 启动。历史 evidence、结果清单及任务模型可能保留旧路径作为来源记录；需要继续运行模型时从当前基础模型创建新任务，避免直接运行旧任务 SLX。Python/MATLAB 主入口从源码定位新目录。

The current local checkout is `D:/SJTU/2026aut/ENGR4903/project`. Start from this checkout. Historical evidence and generated task models may retain their original paths; generate a new task from the base model for further simulation.
