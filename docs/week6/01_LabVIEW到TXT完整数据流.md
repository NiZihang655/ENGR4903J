# Week 6：从 LabVIEW 输入到 TXT 的完整生成逻辑

日期为 2026-11-08。本文针对当前 v5_sandbox_preflight，终点为 commands.txt。路径以项目根目录为基准，文末提供源码绝对路径导航。实际例子取任务 9ac4907335d9470c86596de124e51647。

## 1. 先回答最容易混淆的问题

LabVIEW 中填写的表格首先是内存中的二维字符串数组。点击提交时，VI 用 Flatten To JSON 将表格序列化为 JSON 文本，再组合场景及 operation 请求，通过本机 TCP 发给 Python。这里“生成 JSON 字符串”和“生成磁盘 JSON 文件”是两件事。

当前主链路不要求 LabVIEW 先写一个临时 JSON 文件，也不把表格直接传给 SLX。Python 收到请求后解析、校验、编译，接受 run 或 prepare 后才创建 runs/<job-id>/，写出 scenario.json 与 compiled.json。仅 validate 会返回校验结果，不创建该仿真任务目录。日志可能同时记录请求。

手工准备的 input_tables.json 是 CLI 的输入方式，内容与表格请求相容。它不代表 LabVIEW 每次提交时都会自动创建一个同名文件。CLI 读取文件后，通过相同 TCP 协议进入后台。

## 2. 实际项目结构与责任

```text
v5_sandbox_preflight/
├─ start.cmd                         Windows 启动入口
├─ tools/launch.py                    检查后台、打开主 VI
├─ tools/cli.py                       同一后台的命令行客户端
├─ labview/
│  ├─ Controller.vi                   主控制台
│  ├─ Day_Control_Panel.vi            单日输入、提交、显示响应
│  └─ Day_Scenario_Table_Editor.vi    表格编辑辅助 VI
├─ python/
│  ├─ service.py                      装配生产服务、调用 MATLAB、导出和发布
│  ├─ bridge.py                       TCP 收发、请求分派、任务目录、进度
│  ├─ scenario.py                     表格解析与场景编译
│  ├─ day_results.py                  验证结果、整理图表、读取保存任务
│  ├─ sandbox.py                      区间处理、设备映射调度、生成 TXT
│  ├─ device_mapping.py               数值转灯带/OLED/风机/IO 参数
│  ├─ event_plan.py                   馈线展示状态转移
│  └─ integrated_playback.py          校验并发布当前任务 TXT
├─ matlab/
│  ├─ run_latest_v2_day.m             构建、运行、保存、验证
│  ├─ build_latest_v2_day.m           构建任务专属模型
│  ├─ apply_latest_v2_day.m           应用预测、开关、通信与 SOC
│  ├─ verify_saved_latest_v2_run.m    检查真实结果、导出 CSV
│  └─ common/                         配置读取、预测处理、SOC、通信辅助
├─ simulink/                          基础 SLX、Resources、初始化 M、预测 MAT
├─ config/sandbox.json                节点与设备地址、馈线端点和额定参数
├─ runs/<job-id>/                     每次任务的独立输入、模型和结果
└─ runtime/                           当前可交付播放器的副本
```

M、PY 是执行处理逻辑的程序，JSON 是结构化数据或回执，SLX 是模型，MAT 是 MATLAB 数据容器，CSV 是测量序列，TXT 是最后的设备命令。程序会读取数据文件，并不意味着数据文件被转换成另一个程序。

## 3. LabVIEW 如何把一个输入送出去

以初始表一行为例，四格都是字符串。

```json
["storage", "DESD1", "soc_percent", "30"]
```

事件表一行可以是：

```json
["10", "electrical_edge", "E_ResArea2", "closed", "false"]
```

VI 中两次 Flatten To JSON 负责安全序列化二维字符串表，场景包装包含 schema_version、scenario_id、horizon_hours、input_format、initial_table、event_table。已导出的 VI 结构可在 docs/integration/day_verified.xml 中查看，搜索 Flatten To JSON 和 table_v1。该 XML 是历史原生导出证据，不能替代对当前二进制 VI 每一条连线重新审查。

请求的逻辑结构如下，示例省略了其他三行 SOC，因此不是可直接提交的完整场景。

```json
{
  "operation": "run",
  "scenario": {
    "schema_version": 1,
    "scenario_id": "labview_day",
    "horizon_hours": 24,
    "input_format": "table_v1",
    "initial_table": [["storage", "DESD1", "soc_percent", "30"]],
    "event_table": [["10", "electrical_edge", "E_ResArea2", "closed", "false"]]
  }
}
```

网络上传输的是 UTF-8 JSON 字节，前置 4 字节大端无符号长度。bridge.receive_frame 先读长度，再读完整正文，因此 TCP 将数据拆成若干段也不会把请求误当成多条消息。长度上限为 1 MiB。本版本 VI 与服务使用 127.0.0.3:18022。

## 4. Python 收到后先做什么

service.main 建立 ScenarioServer，并将 LatestRunner 作为实际计算入口。bridge.ScenarioHandler.handle 验证请求只有 operation 与 scenario，再调用 scenario.compile_scenario。

scenario_from_tables 将字符串转换为明确类型："30" 变为数值 30，"false" 变为布尔 false，小时变为整数。空行忽略，半填行拒绝，非法设备、属性、重复冲突和错误值都报错。四个 SOC 必须完整提供，或整组省略以使用旧默认值。

normalize 检查 24 小时时域、初值、事件顺序。display_feeder 使用 HH:MM 和包含 value/reason 的 JSON 单元格，通过 event_plan 校验。当前物理事件仍为整数小时。

compile_scenario 逐小时推进状态。某个值修改后会保持，直到下一事件覆盖；恢复启用不会自动恢复 power_scale。每个组件生成 enabled、power_scale、closed、effective_scale 四个 24 元素序列。

```text
effective_scale = enabled × power_scale × closed
```

例如居民区2在9点 power_scale=0.6，10点 closed=false，则9点有效倍率0.6、10点起为0。16点闭合并设为0.5后，有效倍率才恢复为0.5。

通信部分按小时生成13个代理的邻接矩阵 A 和权重 W，要求图连通，计算 W=I−(D−A)/(最大度数+1)。矩阵按 MATLAB 列优先顺序展平成 A_flat、W_flat，各有13×13×24个元素。

SOC 使用额定能量范围换算初始 Wh。30%、50%、50%、80% 对应 3600、4500、8000、8000 Wh。场景规范 JSON 还计算 SHA256，用来匹配本次输入与结果。

## 5. 哪个程序真正创建了场景文件

bridge.py 在 run/prepare 通过运行锁后生成 UUID 任务号，并调用 write_json 写两个文件。

|文件|内容|后续用途|
|---|---|---|
|scenario.json|已转换类型、规范化的场景|保留人可以理解的输入意图|
|compiled.json|规范场景、小时序列、矩阵、SOC 能量、映射身份与哈希|MATLAB 真正读取的配置入口|
|status.json|starting/running/completed 等状态|查询任务进度与失败原因|

两个 JSON 来自同一内存编译结果，属于分支保存。不是先运行 scenario.json 再执行 compiled.json。write_json 通过临时文件替换写入，减少半写文件。

validate 只返回 validated；prepare 检查模型参数而不产生一天物理结果；run 计算一天；results 按场景身份寻找已保存结果并重新导出。四种操作应分开讲。

## 6. Python 如何调用 MATLAB

生产入口为 service.LatestRunner.__call__，通过 MATLAB Engine 调用：

```text
run_latest_v2_day(compiledFile, outputDir)
```

传递的是 compiled.json 路径和任务目录路径。MATLAB 用 fileread+jsondecode 读取配置。bridge.py 中还有基础 MatlabRunner 的旧方法，生产 LatestRunner 已覆盖运行入口，汇报时应沿 service.py 的实际调用追踪。

common/read_day_configuration.m 将 A_flat/W_flat reshape 成13×13×24，并再次检查矩阵、设备到代理的映射、倍率和SOC合同。Python 校验与 MATLAB 校验分处跨语言边界。

## 7. 为什么一个 SLX 还需要许多小文件

build_latest_v2_day.m 将基础 simulator_uncertainty.slx 复制到任务目录，并复制 Resources、simulink 下的 M 文件、Output/forecasted_data_1h.mat，以及 common 中的配置与初始化辅助程序。任务模型记录 DayJobConfiguration，指向该任务配置、目录和预测文件。

模型 InitFcn 顺序是 initAgents_f 然后 apply_latest_v2_day。顺序重要，因为旧初始化可能清空工作区，后执行场景应用才能保留自定义设置。

prepare_day_inputs 读取预测 MAT，用有效倍率逐小时处理 PV_profile 和 Load_profile。apply_latest_v2_day 将处理后的 data、通信 W/A、DayGate 和 DayClosed 放入模型使用的工作区。

DayGate 只使用 enabled×closed，避免预测已经乘过 power_scale 后又被乘一次。例如50%限发不应意外变为25%。DayClosed 单独驱动物理隔离。apply_initial_soc 将SOC对应Wh写入能量积分器和调度参数。

|副产物|作用|
|---|---|
|model_build.json|模型构建的清单与信号信息|
|applied_configuration.json|实际应用的配置及预测处理前后快照|
|initial_soc_receipt.json|SOC请求值与实际解析到的积分器、调度初值|
|build_progress.json|构建进度|
|Resources/、辅助 M|模型运行依赖|
|slprj/、slxc|编译缓存，不是业务输入|

图形 SLX、初始化代码、预测 MAT、编译配置共同构成一次任务。把一个 SLX 发给别人通常不足以复现这次计算。

## 8. 仿真怎样产生可用的测量数据

run_latest_v2_day.m 执行 sim(Simulink.SimulationInput(mdl))，等待 ready 后的有效日达到86400秒。原始绝对仿真时间可能很大，解释一天曲线必须使用相对 ready 的有效时间。

随后保存 simulation_output.mat，包含 simOut、applied 和 manifest。verify_saved_latest_v2_run.m 读取该 MAT，核对24小时、输入身份、初始SOC、开关与目标功率、隔离电流、实际功率和采样完整性。

符合条件的 Day* timeseries 被展开为CSV。每行通常为“绝对仿真秒、有效日秒、信号值”，导出器再提取0–86400秒有效窗口。不要认为CSV的第一行一定就是当天00:00。

TXT所需主测量为13个 DayPowerW_*.csv、4个 DaySOCPercent_DESD*.csv、4个 DayVoltageV_DESD*.csv。DaySwitch、DayAvailability、DayCurrentA、DayTargetPower 等主要用于核验物理事件。

run_result.json 是验证结果。MAT存在不等于验证通过；本周曾发生仿真完成、验证器在整点判断失败，因而正常流程拒绝生成TXT的情况。

## 9. 验证后的结果分成两条支路

第一条支路是 day_results.attach_result_payload，检查采样与场景身份，整理图表响应并写 labview_result.json，最终通过TCP返回LabVIEW。部分图表采用TSV字符串传输，方便原生VI解析。

第二条支路是 sandbox.export_commands，读取真实CSV生成设备命令。图表不是再被转换成TXT，图表和TXT都从验证后的测量数据生成。

展示事件另有一条并行路径：compiled.json 中的 display_events 直接进入 event_plan/sandbox，在功率映射之后叠加状态，不进入物理模型。

```text
LabVIEW表格 → TCP JSON → bridge/scenario → compiled.json
                                          ├→ MATLAB任务模型 → MAT → 验证CSV ┬→ 图表响应
                                          │                              └→ sandbox → TXT
                                          └→ display_events → event_plan ──────↑
```

## 10. sandbox 怎样算出每一行 TXT

先检查 run_result、映射版本和场景身份，再读取CSV与 config/sandbox.json。默认每3600秒一个输出区间，也可以导出60秒版。展示事件时间会额外切分区间，所以分钟事件不会必然被小时平均吞掉。

每个区间的功率取均值，SOC与电压取区间起点。0–86400秒共有1441个分钟采样端点，对应1440个分钟区间；24:00只验证端点，不额外播放一分钟。

根据组件 enabled/closed 生成 NORMAL、OFFLINE、ISOLATED。GRID功率用负荷与其他节点功率残差估计。device_mapping 按 config/sandbox.json 的设备关系计算参数：

|对象|计算规则|
|---|---|
|15条馈线|端点功率注入差估计方向与负载；亮度80–255，速度45–3，长度35|
|4个储能屏幕|SOC取整；电压分为两个0–255字节|
|风机81|根据功率比例立方根估计风速，再换算速度字节|
|IO91|根据节点状态组合两个位掩码|

随后叠加馈线展示状态。隔离/禁止/切除使灯灭，故障显示红色，容量小于1时使用编码32。repair_complete只清除故障和维修状态，不自动接回或恢复容量。demand与repairing没有独立灯效。

变化过滤比较上一次实际发送值：亮度差超过10、速度差超过2、SOC差超过3、电压字节差超过5等才更新。方向、颜色和IO位变化立即更新。没有新命令表示保持旧状态，不是关闭。

每个区间最后一行承担等待时间，其他行等待为0。无变化区间的时间追加到之前状态。按累计时间端点计算等待差，确保总等待恰好为60000ms。

## 11. 用当前剧本解释实际命令

当前任务共有168条命令，覆盖21个地址，一天压缩为60000ms，默认每小时2500ms。

10:00居民区2物理隔离，对应101和102熄灭。IO91从255变247，即清除居民区2的bit3，医院bit0仍为1。12:00光伏2隔离，105和113熄灭，247变215，额外清除PV2的bit5。15:00光伏2恢复，16:00居民区2部分恢复，20:00解除限供。

```text
101 0 0 0 0 0 | 0
```

这行含设备101、方向0、颜色0、亮度0、长度0、速度0，表示熄灭。

```text
51 30 255 244 0 0 | 0
```

这行对应DESD1屏幕，SOC30%，电压两个字节合计499V。屏幕电压取模型值，不由SOC推算。

医院107、109、114全程亮，IO医院位始终为1。有效日120秒后分钟采样中医院功率416.87–525.68W、电流0.829–1.046A，没有持续性掉电证据。分钟采样不能排除更短瞬态。

## 12. TXT生成后的副产物与发布

|文件|说明|
|---|---|
|commands.txt|任务原始设备命令，主要交付物|
|commands_manifest.json|命令条数、等待总时长、输入身份、源CSV及TXT散列|
|display_ledger.json|每区间功率、SOC、节点与展示状态，解释为何出现某行命令|
|event_trace.json|展示事件执行前后状态，解释故障/恢复的顺序|
|runtime/current_commands.txt|校验后发布给当前播放器的副本|
|runtime/current_task.json|当前副本对应哪个任务|
|runtime/pending_publication.json|播放中或状态未知时的暂缓发布记录|
|runs/latest_commands.json|最近命令摘要|
|logs/frames.jsonl|实际请求与响应记录|
|matlab_messages.txt、actual_day_signals.png|MATLAB诊断文字与结果图|

integrated_playback.publish 检查TXT散列、任务ID与场景哈希一致，再替换当前副本。后台计算完成与当前副本已更新是两个状态。播放保护有检查后状态变化的并发窗口，不能称为严格互斥。

## 13. 组会现场建议按这个顺序打开文件

先打开输入表，解释30%如何成为3600Wh；再打开任务compiled.json搜索storage_initialization与effective_scale；随后initial_soc_receipt.json证明值进入模型；再看医院功率CSV与run_result.json；最后并排看10:00的display_ledger和commands.txt。这样每一步都有可追溯的文件证据。

当前任务的原始客户端来源应以frames日志核实。本文的LabVIEW入口解释基于VI导出和后台合同，不能仅凭一个任务成功就断言该任务由原生LabVIEW提交。此前全类型任务明确由CLI提交。

## 14. 当前结论与边界

已经形成单日输入、物理仿真、验证、TXT生成的软件闭环。映射是可视化规则，馈线方向不是真实支路测量，最低亮度也不代表一定有功率。颜色32需要设备端支持。储能日末接近零不等于所有电源消失。五天连续仿真、跨日SOC与完整硬件验收仍为后续工作。

## 配合阅读的源码与证据索引

建议先读输入示例、TXT核心导出和设备拓扑，再沿本文顺序向前追踪。

|资料|阅读目的|
|---|---|
|[输入示例](../../config/rainstorm_local_flood_day_input.json)|先理解四个SOC和局部灾害事件|
|[表格编译](../../python/scenario.py)|按scenario_from_tables→normalize→compile_scenario阅读|
|[网络与任务创建](../../python/bridge.py)|重点看receive_frame和ScenarioHandler.handle|
|[生产执行入口](../../python/service.py)|重点看LatestRunner.__call__|
|[任务模型构建](../../matlab/build_latest_v2_day.m)|看模型复制、InitFcn和测量tap|
|[实际应用配置](../../matlab/apply_latest_v2_day.m)|理解倍率与二进制门控分工|
|[SOC应用](../../matlab/common/apply_initial_soc.m)|理解百分比到Wh以及参数绑定|
|[真实结果验证](../../matlab/verify_saved_latest_v2_run.m)|理解为什么MAT完成还要验证|
|[测量到显示记录](../../python/day_results.py)|理解ready时间和图表数据|
|[TXT核心导出](../../python/sandbox.py)|重点看export_commands、_parameters和_changed|
|[设备映射公式](../../python/device_mapping.py)|查看灯带、屏幕、风机和IO公式|
|[独立事件状态](../../python/event_plan.py)|看transition和appearance|
|[设备拓扑](../../config/sandbox.json)|确认F101、F102和医院关联馈线|
|[当前任务TXT](../../runs/9ac4907335d9470c86596de124e51647/commands.txt)|组会展示局部停电与恢复|
|[逐区间账本](../../runs/9ac4907335d9470c86596de124e51647/display_ledger.json)|解释为什么发出某条命令|
|[模型验证记录](../../runs/9ac4907335d9470c86596de124e51647/run_result.json)|查看70项检查|
|[任务结果图](../../runs/9ac4907335d9470c86596de124e51647/actual_day_signals.png)|先直观看功率与储能变化|
|[原生VI结构导出](../../docs/integration/day_verified.xml)|搜索Flatten To JSON和table_v1|
|[本周早期工作记录](../../docs/近期工作简明记录_20261107.md)|区分当时已完成与后续修复|
|[LabVIEW结构说明](../../docs/LabVIEW文件结构.md)|辅助理解VI之间的关系|
|[完整验收矩阵](../../docs/功能验收矩阵.md)|注意文档时间与最新任务证据差异|
