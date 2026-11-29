# ENGR4903J 微电网仿真与沙盘控制

[中文使用说明](#中文使用说明) · [English quick start](#english-quick-start)

本项目在 LabVIEW 中设置单日场景，通过 MATLAB/Simulink 计算微电网运行状态，在 LabVIEW 查看结果，并生成供沙盘回放的 `commands.txt`。

最新演示默认播放 **120 秒**，四台储能 SOC 曲线直接显示在 **Controller → Results** 首屏。详见 [演示说明](docs/supply_soc_v2.md)。

## 中文使用说明

### 可视化多日场景工作台

[最终验收与现场演示手册](docs/06_最终验收与演示手册.md) 含五天正式结果的快速装载步骤、医院单变量对照、六天跨午夜测量及现场硬件核对表。

新检出安装 Python 3.11 依赖后，首次启动会从 `demo/five_day_native.zip` 装入缺少的正式五天任务，保留已有任务目录。多日仿真的参考模型随源码位于 `matlab/multiday_reference/`。其他历史任务的完整 MAT 与 CSV 保存在实验电脑。

双击 `start.cmd`，等待 READY 和 LabVIEW Controller 窗口，再在「多日场景工作台」用鼠标选择模板、日期、设备和事件。工作台连接同一 TCP 桥接服务，使用 `runtime/multiday/panel.json`；服务已启动时可用 `py -3.11 python/multiday_gui.py` 单独打开。无窗口读取当前两条曲线可用 `--inspect`。

左图的 Shared 虚线为共用预测，当日实线为已加载预测。点 Edit Forecast 编辑，保存后点 Load；Reset 恢复继承。用 Add、Edit、Delete 修改事件。先点 Check，再点 Run N Days。5-Day Demo 读取匹配模板的正式结果，All 与各日期按钮切换 Results。改播放秒数后点 Stage TXT 可复用同一结果。

Day Simulation 的 Action 支持 `gui` 重开工作台、`template` 载入模板、`demo` 查看正式结果、`new 2` 新建两天、`day 3` 或 `d3` 切换日期、`check` 检查场景。已在运行的旧桥接服务需正常关闭后重新启动，才能使用新版指令。

#### 原生 Day Simulation 文本操作（兼容入口）

启动控制台（双击 `start.cmd` 或运行 `py -3.11 tools/launch.py`）并运行 `Controller.vi` 后，在 **Day Simulation** 页面的 **Action** 框可直接编辑多日场景并调用原生 MATLAB/Simulink 多日模型：

| 操作命令 | 功能说明 |
|---|---|
| `md_template` / `md_new N` | 加载五天暴雨恢复默认模板（`120s` 回放，日末目标 `50%`），或新建 `N` 天空白场景 |
| `md_plus` / `md_minus` | 增加 / 缩短 1 天（若被移除日期含专属预测或事件，首次 `md_minus` 给出丢失提示，再次提交确认；也支持 `md_preview N` 与 `md_resize N`） |
| `md_seconds S` | 设置沙盘总回放秒数（如 `md_seconds 60`、`md_seconds 120`） |
| `md_day D1` … `md_day DN` | 切换当前日期，同步刷新右侧当日事件表、左侧 24 小时共用/当日双曲线对比表与底部实时时间线 |
| `md_device Hospital` | 切换左侧预测对比设备（`Hospital`, `CommCenter`, `ResArea1`, `ResArea2`, `PV1`, `PV2`, `WT1`） |
| `md_edit` / `md_load` / `md_inherit` | 在 MATLAB Signal Editor 打开当日预测（传 `shared` 则编辑共用预测）；保存未加载时自动显示 **`待加载`** 并拦截误运行；`md_load` 加载为当日专属曲线，`md_inherit` 恢复继承共用预测 |
| `md_add HH:00 \| 类型 \| 对象 \| 属性 \| 值` / `md_del 行号` | 增删或直接在事件表编辑当天整点事件，实时校验因果约束 |
| `md_check` / `md_run` | 执行多日因果与储能可行性预检；冻结场景并启动原生 Simulink 多日连续仿真，实时心跳汇报进度与 `job_id` |
| `md_results all` / `md_results D1`…`DN` | 在 **Results** 页面切换全程或按日视图（含医院基础需求/有效输入/实测供电三曲线、实测开关反馈、四路 DESD SOC 与里程碑汇总表；旧 Python 试算均显式标注来源） |

命令行工具 `tools/multiday.py` 仍保留用于离线批处理：

```powershell
$scene = 'runtime/multiday/demo.json'
py -3.11 tools/multiday.py $scene new 5 --template
py -3.11 tools/multiday.py $scene edit D3
# 在原生 Signal Editor 保存，然后用上一条命令返回的 session 路径加载
py -3.11 tools/multiday.py $scene load '<session 路径>'
py -3.11 tools/multiday.py $scene freeze
```

### 五天恢复剧本预览

在 **Day Simulation** 的 **Action** 输入 `storyline` 并提交。状态出现 `storyline_preview` 后，切到 **Results**，滚动 **Scenario timeline / storage summary** 表查看五天的计划时点。第三天分开显示设备到场、母线就绪和医院复电，第四天才恢复通信站。[当前五天剧本详情](docs/五天灾后恢复剧本_20261126.md) · [本周交接与回放证据](docs/项目交接_20261126.md)

预览表中的状态和检查项来自剧本。要运行原有单日模型，填写单日事件表，再依次提交 `validate` 和 `run`。提交 `results` 可重新显示匹配的已完成单日结果和日末 SOC。

### 第 2 至 3 天医院孤岛试算

在 **Day Simulation** 提交 `run_recovery`。状态显示 `recovery_completed` 后，切到 **Results**。对照医院需求与实供曲线、节点功率和各关键时段结束时的 DESD3 SOC。图上第 0 分钟对应 D2 06:00，第 1620 分钟对应 D3 09:00。

试算使用当前加载的 24 小时负荷预测，或工程默认预测，将相同的日曲线应用于两天。模型按小时计算从 D2 06:00 到 D3 10:00 的负荷缺供。Gen1 优先出力，DESD3 补足余量，主网联络保持断开。孤岛母线就绪时刻由剧本给定，本模型采用无损功率平衡。完整负荷数据、储能状态和输入摘要保存在 `runs/<job-id>/recovery_result.json`。该计算不发布沙盘指令。

### 第 4 天微电网扩区试算

在 **Day Simulation** 提交 `run_expansion`，等待 `recovery_completed` 后打开 **Results**。计算从 D2 06:00 连续运行至第 4 天日末。表格列出 D4 06:00、10:00 和 15:00 四处负荷的需求、实供和缺供原因。医院需求与实供图仍使用从 D2 06:00 起算的分钟轴。

通信站、住宅一区、住宅二区按剧本时刻依次具备接入条件。每小时按医院、通信站、住宅一区、住宅二区的顺序分配电力。恢复后的 PV1 和 WT1 优先使用，其后由 Gen1、Gen2 及可用储能补足。储能到场时按 50% 初始化，之后连续积分并保留 10% 放电下限。模型使用理想母线，剩余可再生出力弃用，主网联络保持断开。逐时结果、各负荷首次得电和首次满供时刻保存在对应任务的 `recovery_result.json`。

### 五天连续恢复试算

在 **Day Simulation** 提交 `load_five_day_events`，把模板填入事件表。时间列用 `D1 08:00` 这样的整点写法。修改事件后提交 `run_five_days`，运行将读取当前表格，连续计算 D1 00:00 至 D5 24:00，并生成任务目录下的 `commands.txt`。播放开关关闭时，生成的 TXT 会装入当前播放器。

模板各行依次为 **时间、对象类型、对象、属性、值**。例如 `D5 09:00 | grid | GRID | tie_closed | true`。同一小时的设置一起生效，`note` 行用于结果页说明。单日 `validate` 和 `run` 仍使用不带日期的 `HH:MM` 事件。加载五天模板会替换当前输入。

状态显示 `recovery_completed` 后打开 **Results**，查看各事件的主网进口功率、当小时未供电量，以及持续全额供电、主网恢复进口和恢复常态运行的时刻。

默认五天模板在 D1 16:00 隔离 DESD1，D2 06:00 区域停电，D3 09:00 只恢复医院。D4 06:00 恢复通信站，10:00 和 15:00 分别恢复两个住宅区。D5 07:00 主网可用，09:00 联络开关闭合，12:00 修复的 PV2 和 DESD1 重新接入。

模板的储能 `power_w` 为单小时指令，正数放电，负数充电。逐时理想母线模型检查供需与 SOC，跨日沿用已计算的电量。D2 无储能可接入，隔离电池的 SOC 保持不变。Results 显示四条 SOC 曲线和逐日储能汇总。基准预测下，已到场电池在每个日末均为 50%。

输入预测与逐小时结果保存在 `runs/<job-id>/`。五天图表直接写入 LabVIEW Results，横轴第 0 分钟对应 D1 00:00。详细结果文件为 `recovery_result.json`。

### 五天沙盘回放

保持 **Current Task Playback (TXT)** 关闭。在 **Day Simulation** 提交 `stage_five_day`，把最近一份五天试算结果转换为沙盘指令。看到 `five_day_staged` 与 **FIVE-DAY TXT READY** 后，才打开 **Current Task Playback (TXT)** 开始现场发送。默认回放 120 秒，每个仿真小时对应 1 秒。重新启动控制台后可再次提交 `stage_five_day`，无需重算。

计划接入时，使用对应位置的灯带提前一到两个仿真小时显示低亮度、慢速蓝色短灯段。主网预告从主网可用后开始。Gen1 和 DESD3 在建立孤岛前一小时预告。馈线从熄灭或蓝色预告切换到传输状态时，在默认回放速度下用半秒分三档渐亮。故障隔离时在相应帧立即熄灭。普通馈线有功传输显示绿色，储能馈线按交换功率和本机 SOC 显示。

91 号控制器的底座灯是继电器开关。负荷底座表示收到供电，储能底座表示已接入，允许出现底座亮而灯带暗的待机状态。移动储能到场后等接入才点亮。灯带 115 的运行状态取自主网进口功率，其他馈线为示意。OLED 电压字段用 0 表示缺测。任务目录中的 `playback_timeline.json` 记录预告和渐亮的灯带。

### 1. 准备环境

需要 Windows、64 位 Python 3.11、LabVIEW 2026，以及已授权的 MATLAB R2026a 或 R2026b。MATLAB 需要 Simulink、Stateflow、Simscape、Simscape Electrical 和 MATLAB Engine for Python。已有原生运行记录使用 R2026a，R2026b 需要在目标电脑上验证。

首次在一台电脑上运行时，在项目根目录打开 PowerShell，执行：

```powershell
py -3.11 -m pip install -r requirements.txt
Copy-Item config/environment.example.json config/environment.json
```

如果 `config/environment.json` 已存在，请保留已有文件并对照模板检查。用文本编辑器打开该文件，按本机情况填写下面的路径：

| 配置项 | 填写内容 |
|---|---|
| `matlab_root` | MATLAB 安装根目录，例如 `D:/Matlab/R2026a` |
| `labview_exe` | `LabVIEW.exe` 的完整路径，例如 `C:/Program Files/National Instruments/LabVIEW 2026/LabVIEW.exe` |
| `tcp_host`、`tcp_port` | 与发布的 VI 保持一致，分别为 `127.0.0.3` 和 `18022` |

JSON 路径可使用正斜杠 `/` 或双反斜杠 `\\`。其余配置先沿用模板。每台电脑的环境配置留在本机。

在项目根目录运行 `py -3.11 tools/cli.py doctor`，检查 Python、MATLAB 和 LabVIEW 路径。首次使用 MATLAB 时，先单独打开 MATLAB，完成登录和许可证激活。`doctor` 检查安装路径，许可证和工具箱需在 MATLAB 中确认。

### 2. 打开控制台

1. 在项目根目录双击 **`start.cmd`**。保留弹出的启动窗口。
2. 等待窗口显示 `READY`，并打开 `Controller.vi`。
3. 在 LabVIEW 窗口左上角点击 **Run 箭头**，再选择 **Day Simulation** 页面。
4. 找到页面中的 **Action** 输入框、**Submit / Send** 和 **Request status**。Action 框是可以输入文字的白色框，Submit / Send 是旁边的小方框。每次输入一项操作后点击 Submit / Send。

![LabVIEW Day Simulation 页面，显示 Action、Submit 和事件表](docs/images/day-simulation.jpg)

> 如果只做软件仿真，保持上方 **Current Task Playback (TXT)** 关闭。打开它会启动 TXT 播放，可能通过 UDP 控制沙盘设备。

### 3. 使用默认预测运行一天

如果还没有加载过自定义预测，项目使用 `simulink/Output/forecasted_data_1h.mat` 中的默认预测。四个储能单元的初始 SOC 为 50%，调度日末目标为 50%。

1. 在 Day Simulation 检查事件表。页面可能已经有事件行，请确认这些行符合要运行的场景。
2. 在 **Action** 框输入 `validate`，点击 **Submit / Send**。等待 **Request status** 显示 `validated`。
3. 把 Action 改为 `run`，再次点击 **Submit / Send**。等待状态显示 `completed`。MATLAB 启动和仿真需要时间。
4. 选择上方 **Results** 页面，查看功率、电流、开关曲线和四个储能的实际日末 SOC、目标及偏差。
5. 查看返回的 job ID，在 `runs/<job-id>/` 中找到本次任务的 `commands.txt`、`commands_manifest.json`、验证报告及其他结果。

若要再次读取本机已完成任务，在保持事件表和预测选择相同的情况下，输入 `results` 并提交。`prepare` 用于检查模型参数和初始化，`run` 执行实际单日仿真。

### 4. 用鼠标修改预测曲线

Signal Editor 可以编辑 PV1、PV2、WT1、Hospital、CommCenter、ResArea1 和 ResArea2 的预测。每次开始使用新曲线时，请依次完成“打开、修改、保存、加载”。

#### 第一步：从 LabVIEW 打开编辑器

1. 回到 **Day Simulation**。
2. 在 **Action** 白色输入框中输入 `edit_profile`。
3. 点击旁边 **Submit / Send** 的小方框。
4. 等待 MATLAB 和 Signal Editor 打开。首次启动 MATLAB 可能需要较长时间，窗口可能出现在 LabVIEW 后面，可以通过任务栏切换。

#### 第二步：选择并修改曲线

1. 在 Signal Editor 左侧 **输入 / Inputs** 中，点击 `scenario` 左边的小三角，展开设备列表。
2. 找到要编辑的设备，例如 `PV2`。双击该行最右侧的**眼睛图标**，中间会显示曲线，右侧显示时间和数值表。
3. 点击上方 **编辑 / Edit** 页中的 **选择 / Select** 工具。先点击曲线上的一个圆点，再按住鼠标拖动该点。右侧表格也可用于查看和修改具体数值。
4. 点击上方 **保存 / Save**，或按 `Ctrl+S`。确认保存完成后切回 LabVIEW。

![Signal Editor 中展开设备并显示 PV2 曲线](docs/images/signal-editor.jpg)

上图是本机已有编辑文件的示例，时间轴以秒显示。新建编辑文件以小时显示，例如 `9` 表示 09:00；秒制文件中的 `32400` 也表示 09:00。曲线数值为对应设备的预测功率，单位 W。

拖动时请保持时间递增，覆盖至少 00:00 到 23:00，功率值应为有限的非负数。加载时，程序在每个整点取该时刻或之前最近的数据点，形成 24 个小时值。若拖动时同时改变了时间，请在右侧表格检查。

#### 第三步：加载并运行

1. 回到 LabVIEW 的 Day Simulation，在 **Action** 输入 `load_profile`，点击 **Submit / Send**。
2. 等待 **Request status** 显示 `profile_loaded`。若显示 `failed` 或 `rejected`，查看响应 JSON 中的错误，回到编辑器修正并保存，再次提交 `load_profile`。
3. 检查事件表，然后依次提交 `validate` 和 `run`。

加载成功的预测会用于后续 LabVIEW 单日请求，无需每次重新编辑。再次修改并保存后，需要再次提交 `load_profile`，后续运行才会使用新修改。

要切回默认预测，在 Action 输入 `default_profile` 并提交，等待 `profile_default`。这会切换后续运行的预测选择。之前的编辑文件保留，再次打开编辑器时可能看到之前的修改。

本版使用 Action 输入框和 Submit 发起编辑与加载，曲线显示在独立的 Signal Editor 窗口中。LabVIEW 暂无预测曲线对照预览或任意 MAT 文件选择入口。

### 5. 填写事件，以及事件与预测的关系

事件表每行依次填写 `HH:MM | object_type | object_id | property | value`。物理事件使用整点，范围为 `00:00`–`23:00`。例如：

| 时间 | object_type | object_id | property | value | 作用 |
|---|---|---|---|---|---|
| `08:00` | `component` | `PV2` | `power_scale` | `0.6` | PV2 预测乘以 0.6 |
| `12:00` | `component` | `PV2` | `power_scale` | `1.0` | 恢复倍率 |
| `14:00` | `electrical_edge` | `E_PV2` | `closed` | `false` | 打开 PV2 的电气隔离开关 |
| `16:00` | `electrical_edge` | `E_PV2` | `closed` | `true` | 恢复电气连接 |

事件状态会持续到后续事件修改它或当天结束。`component` 还支持 `enabled`。物理组件事件当前适用于 PV1、PV2、Hospital、CommCenter、ResArea1 和 ResArea2。`communication_edge` 的 `closed` 改变代理通信关系。`display_feeder` 事件可按分钟控制展示，具体填写和恢复规则见[分钟馈线展示事件操作说明](docs/分钟馈线展示事件操作说明.md)。

**事件倍率作用在当前选中的预测上。** 例如 Signal Editor 中 PV2 的 10:00 预测为 1000 W，同时事件表的倍率为 0.6，则该小时有效预测为 600 W。`E_PV2.closed=false` 会使该时段有效预测为零并打开已有隔离开关。填写事件前请检查是否已经在曲线中表达了相同的降幅。

事件表可以在编辑曲线前或后填写。提交 `run` 时，程序使用当时已加载的预测和当前事件表。

### 6. 文件、播放与结果保留

| 位置 | 内容 |
|---|---|
| `runs/<job-id>/` | 特定任务的输入、模型结果、验证报告、曲线数据和 `commands.txt` |
| `runs/<job-id>/forecast_input.mat` | 使用自定义预测时保存的任务预测副本 |
| `runtime/forecast_editor/` | 本机编辑文件与已加载预测快照 |
| `runtime/current_commands.txt` | 已发布给 LabVIEW 的当前播放副本 |
| `logs/bridge.log` | 后台服务日志 |

Git 中的精选 `runs/` 内容用于查看结果，通常不包含原始 MAT 和 CSV。若之后需要使用 `results` 或重新导出 TXT，应另行保留完整任务目录及相关本机预测快照；新电脑也可以使用相同输入重新运行。

要播放当前任务，先核对界面显示的 job ID、任务文件和设备连接，再操作 **Current Task Playback (TXT)**。若发布因播放状态而延后，停止播放后，用相同输入再次提交 `results`。播放发布保护在检查状态与替换文件之间仍有并发窗口。

当前 TXT 中，仅直接连接电池的灯带按本地 SOC 变色：大于 30% 为绿、20%–30%（含端点）为黄、低于 20% 为红。不直接连接电池的普通线路在有效传输时固定绿色，表示电路畅通，不读取其他电池的 SOC。功率倍率、能力受限和故障注释不会覆盖颜色；断开、停用或无有效功率传输时熄灭。储能放电下限为额定容量的 10%，触底后允许回充。

风机目前采用启停展示：现场反馈 PWM 255 可以转动，而此前较低指令只能产生声音或抖动，因此 `config/sandbox.json` 中 WT1 的 `motor_pwm_min` 和 `motor_pwm_max` 均设为 255。有效出力时发送 255，出力不超过 `motor_deadband_w`（1 W）或设备断开、停用时发送 0。风机状态每模拟整点重发，避免单次启动指令丢失后一直停转。风机不再通过转速区分风电大小；模型功率、SOC 和灯带颜色不变。以后确认较低可持续转速后，可重新设置不同的上下限。

### 7. 常见问题

| 现象 | 检查方法 |
|---|---|
| 双击 `start.cmd` 后没有 READY | 核对环境配置，运行 `py -3.11 tools/cli.py doctor`，查看 `logs/bridge.log`。 |
| LabVIEW 缺少 VI | 保留完整 `labview/` 目录，并打开 `labview/SandboxControl.lvproj` 检查依赖。 |
| `edit_profile` 后没有看到窗口 | 检查任务栏中是否有 MATLAB 或 Signal Editor，确认 MATLAB 许可、工具箱和 Engine 可用。 |
| `load_profile` 失败 | 先在 Signal Editor 保存；检查七条信号是否存在、时间是否递增并覆盖 00:00–23:00、数值是否为有限非负数。查看响应 JSON 的具体错误。 |
| 保存曲线后仿真还是旧预测 | 保存之后再次提交 `load_profile`，等待 `profile_loaded` 后再提交 `run`。 |
| 运行结果和编辑曲线不一样 | 检查是否加载了最新曲线、整点取值，以及事件表的 `power_scale`、`enabled` 和电气隔离。实际功率由模型计算。 |
| `results` 找不到任务 | 确认事件表与预测选择和当次运行一致，并确认完整本机任务文件仍在。 |
| 迁移到新电脑后路径错误 | 保留完整项目目录，从该电脑项目根目录的 `start.cmd` 启动。空闲时启动器会核对并重绑定 Controller 的 TXT 路径。历史任务中的绝对路径是来源记录，新电脑应重新运行任务。 |

在项目根目录运行 `py -3.11 tools/run_checks.py` 可以执行离线测试，日志保存在 `logs/regression_final.log`。当前物理事件使用小时分辨率，分钟馈线事件属于展示层；馈线方向与主网功率使用展示估计。五天连续计算及跨日 SOC 接续尚未接入当前单日流程。

## English quick start

1. Install 64-bit Python 3.11, LabVIEW 2026 and licensed MATLAB R2026a or R2026b with Simulink, Stateflow, Simscape, Simscape Electrical and MATLAB Engine for Python. Run `py -3.11 -m pip install -r requirements.txt` in the project root.
2. For a new machine, copy `config/environment.example.json` to `config/environment.json`, set `matlab_root` and `labview_exe`, and keep the VI endpoint at `127.0.0.3:18022`. Run `py -3.11 tools/cli.py doctor` and activate MATLAB separately.
3. Open `start.cmd`, wait for `READY`, click the LabVIEW Run arrow and select **Day Simulation**. Check the event table, enter `validate` in **Action**, click **Submit / Send**, then submit `run`. Open **Results** after `completed`.
4. To edit a forecast, submit `edit_profile`. In Signal Editor expand `scenario`, double-click the eye icon for a device, select and drag a point, then save. Return to LabVIEW, submit `load_profile` and wait for `profile_loaded` before running. Submit `default_profile` to select the default forecast again.
5. The selected profile remains active for subsequent native day requests. Event scaling applies to that profile. Physical events use hourly times; display feeder events can use minute times. See the Chinese guide above for screenshots and examples.
6. Find task outputs under `runs/<job-id>/`. Preserve the complete local task and forecast snapshots if you need saved-result reload or re-export. Keep **Current Task Playback (TXT)** off for a software-only run.

The launcher rebinds the Controller's TXT path when the VI is idle. On a new computer, launch from that checkout and create a new task. If startup fails, check `config/environment.json`, `tools/cli.py doctor` and `logs/bridge.log`.
