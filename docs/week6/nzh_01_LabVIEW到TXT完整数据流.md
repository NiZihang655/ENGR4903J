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

# 当前 project 全链路计算与接口评估（2026-11-08）

本节按迁移后的 project 实际源码评估。评价分为“规则明确且有校验”“工程近似”“尚缺充分证据”。此次为代码与已有运行证据审查，没有重新运行仿真，也没有逐个展开所有SLX内部模块证明数学正确性。不能将本节称为所有计算均已通过物理验证。

## A. 总体判断

当前链路能够把受约束的单日输入转换为可追溯的TXT。输入解析、参数编译、初始SOC绑定、分钟时间轴、命令组织都有明确计算过程。显示映射中的支路方向、主网残差和风机速度属于工程展示近似，不能按传感器测量解释。模型优化目标、末端储能约束、保护配合及暂态特性尚需专门审查。

## B. 分阶段合理性与证据

|计算环节|公式或依据|评价与适用条件|
|---|---|---|
|字符串表格→类型明确的场景|strict_json、对象注册表、数值范围、事件冲突检查|合理，拒绝未知设备与非法属性；仅支持已注册类型|
|初始SOC→Wh|E_min+SOC/100×(E_max−E_min)|当前E_min=0，和通常百分比定义一致；若以后改E_min，需要确认SOC是绝对还是可用能量比例|
|初值进入模型|apply_initial_soc同时核对积分器和Stateflow调度参数|有跨层回执；保证初值被绑定，不保证后续控制策略最优|
|小时事件持续性|每小时应用事件并保留状态|合理；限制为小时分辨率，不能声称模拟了分钟物理故障|
|有效出力倍率|enabled×power_scale×closed|对预设停机/降额合理；power_scale限制0–1，不支持需求超基准增长|
|预测缩放与物理门控|预测乘有效倍率，物理门控只乘enabled×closed|避免power_scale重复相乘；0/1重复门控在逻辑上不重复降额|
|通信图与权重|W=I−(D−A)/(max degree+1)|对无向连通图形成非负行随机权重，有数学依据；全算法收敛仍取决于更新规则、步长与停止条件|
|通信事件含义|weight_day_messages按24个时域列使用对应W|更接近预先已知整日通信计划，不宜直接声称为不可预见实时丢包实验|
|原始预测与不确定性|forecasted_data_1h.mat与初始化随机种子1|种子有利复现；预测真实性、分布标定与灾害关联仍需外部依据|
|ready对齐有效日|effective=raw−ready，计算至86400秒|合理，避免将启动过程混入一天结果|
|CSV分钟窗口|1441个端点、0至86400秒、重复/缺失拒绝|有严格完整性校验；原始CSV可含ready之前的点，读取器会过滤|
|功率区间平均|区间内分钟样本的算术均值|等间隔条件成立时合理；小时平均隐藏暂态，不能证明毫秒级供电质量|
|SOC/电压展示|取区间起点，SOC取整|表达起点状态；24:00端点未作为新播放区间，屏幕末值不等于最终SOC|
|非储能功率符号|sandbox对非DESD使用abs(raw)|依赖发电/负荷角色符号约定；会掩盖异常反向功率，应保留measured_signed_w审查|
|GRID功率|负荷总和−其他节点净出力|忽略损耗的可视化残差；不是主网真实支路测量，也未独立证明全系统能量守恒|
|馈线流向|两端节点注入之差|只能作为展示启发式；一般网络不能由两端注入差唯一求出支路潮流|
|灯带亮度/速度|loading=clip(abs(flow)/rated,0,1)，brightness=80+175loading，speed=45−42loading|映射规则清晰，常数来自展示约定；额定参数的工程选取仍需校核|
|零功率与灯亮|最低亮度80、点亮长度35|亮灯代表可显示状态，不能用来判定确有电能流动；无零流熄灭规则|
|风机速度|功率比例的立方根×额定风速，再×8.5|粗略可视化估算，不等同实测风速，忽略控制区间及切入/切出特性|
|电压编码|拆分为两个0–255字节|满足字节范围，但合计最多510V，超过会截断，小数会丢失|
|IO建筑状态|NORMAL/WARNING置位|表示逻辑接入状态，不检验欠压、供需缺口或实际功率是否满足需求|
|展示状态覆盖|off/fault/limited/normal优先级|故障红色可覆盖基础熄灭，属于故障提示；不能据此推断仍带电|
|变化压缩|比较上次实际发送值，达到阈值后更新|避免小波动和重复发送；有意丢失小变化，不是完整曲线编码|
|播放时间|round(end/T×demo)−round(start/T×demo)|端点相减使总时长望远镜求和保持一致；无变化时间追加给上一状态|
|发布校验|job、scenario、TXT散列、语法检查|能防错任务发布；场景哈希不是完整软件/模型版本指纹|
|发布并发|状态检查、临时文件替换|单文件替换较稳健，多文件和播放器无共享事务锁，仍有竞态|

## C. 不能据现有证据直接下结论的事项

1. 不能说每个SLX内部控制器和优化器都已证明正确。本次接口审查没有重新推导全部Stateflow算法、目标函数、迭代收敛、控制环和电路参数。
2. 当前initAgents_f中E_min为零，存在储能放到很低SOC的允许区间。仅由配置不能断言“算法强制日末归零”。需要继续查看终端约束、能量成本、充放电效率与功率积分一致性，才能解释为何所有电池接近日末耗尽。
3. 原始容量参数以Wh、功率以W实现，单位合同得到跨语言检查；单位正确不等于容量、额定功率与真实沙盘尺度已校准。
4. 70/82项模型检查是特定断言通过，不覆盖所有物理性质。仍缺一项清晰的跨设备功率平衡与储能积分误差总账，来统一核查能量守恒和符号。
5. 有效图连通不自动证明调度总能收敛；也没有覆盖通信延迟、乱序、丢包、节点异常及孤岛调度。
6. results以场景哈希和映射标识找旧结果。改过源码、基础模型或预测后，相同场景可能仍匹配历史任务，严格复现还需要软件版本、模型/预测散列和环境版本共同标识。
7. 当前Controller的TXT常量已经改到project目录，但仍是固定绝对路径。换电脑仍需要动态路径接线或本机重绑定。
8. 迁移后的历史任务模型可能保存旧路径。本节所有源码链接指向当前代码，历史结果路径字符串不应直接执行。

## D. 文件究竟如何交流

|发送方→接收方|调用接口|媒介/内容|落盘位置与失败行为|
|---|---|---|---|
|LabVIEW→bridge|长度前缀TCP请求|UTF-8 JSON，operation+scenario|接收后才编译；非法请求rejected|
|bridge→scenario|compile_scenario(message['scenario'])|Python字典|规范结果仍在内存|
|bridge→任务目录|write_json(path,value)|JSON序列化|run/prepare创建scenario.json和compiled.json|
|service→MATLAB Engine|run_latest_v2_day(compiled_file,output_dir)|两个路径字符串|MATLAB读取配置文件；异常返回失败|
|MATLAB配置→构建器|read_day_configuration→build_latest_v2_day|MATLAB struct|复制基础SLX及依赖到任务目录|
|配置→模型|ModelWorkspace DayJobConfiguration；InitFcn|路径配置与base workspace变量|apply_latest_v2_day应用data、W、A、DayGate、DayClosed、E_init|
|Simulink→MATLAB|sim(Simulink.SimulationInput(mdl))|SimulationOutput/timeseries|simulation_output.mat|
|MAT→验证程序|verify_saved_latest_v2_run(outputDir)|simOut、applied、manifest|CSV、run_result、SOC验证；断言失败阻断正常导出|
|CSV→图表|attach_result_payload/build_result_payload|严格分钟测量与TSV字段|labview_result.json和TCP响应|
|CSV+配置→sandbox|export_commands(folder,...)|真实测量+拓扑+展示状态|TXT、manifest、ledger、event_trace|
|sandbox→映射函数|map_feeder/map_desd_oled等|节点record和拓扑dict|返回LedParams/OledParams/MotorParams，不单独写文件|
|展示事件→sandbox|compile_plan→State→appearance|事件列表及持续状态|覆盖灯带参数，保留前后状态|
|service→发布器|publish(response)|任务输出路径和身份|校验后写runtime副本，否则暂缓或失败|
|后台→LabVIEW|send_response→send_frame|进度与终态JSON|LabVIEW解析显示；生成TXT不依赖绘图完成|

一个PY文件可以被import后调用多个函数，不是每经过一个脚本都生成一个新文件。映射函数返回内存对象，最终统一由sandbox写文件。MATLAB base workspace变量也属于内存接口，不是隐含生成的MAT文件。

## E. 实际接口代码摘录

以下从当前文件自动摘取，包含相对源码链接和当时行号。为控制长度，长函数只列与跨文件交流相关的关键段；这些摘录用于阅读，不是可以脱离项目执行的独立程序。LabVIEW为图形代码，表格序列化节点见此前章节及原生XML导出，不伪造等价VI源代码。

### python/bridge.py，第39行起

[打开源码](../../python/bridge.py)

```python
def receive_frame(sock):
    length, = struct.unpack(">I", receive_exact(sock, 4))
    if not 1 <= length <= MAX_FRAME:
        raise ScenarioError(f"frame length must be 1..{MAX_FRAME}")
    try:
        return strict_json(receive_exact(sock, length).decode("utf-8"))
    except UnicodeError as exc:
        raise ScenarioError("frame must be UTF-8 JSON") from exc


def send_frame(sock, value):
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if not 1 <= len(encoded) <= MAX_FRAME:
        raise ScenarioError("response exceeds frame limit")
    sock.sendall(struct.pack(">I", len(encoded)) + encoded)
```

### python/bridge.py，第151行起

[打开源码](../../python/bridge.py)

```python
            message = receive_frame(self.request)
            if message == {"operation": "ping"}:
                self.send_response({"status": "ready", "terminal": True,
                                    "simulation_executed": False})
                return
            if not isinstance(message, dict) or set(message) != {"operation", "scenario"}:
                raise ScenarioError("request requires exactly operation and scenario")
            operation = message["operation"]
            if operation not in ("validate", "prepare", "run", "results"):
                raise ScenarioError("operation must be validate, prepare, run or results")
            compiled = compile_scenario(message["scenario"])
            if operation == "results":
                loader = getattr(self.server.runner, "results", None)
                if loader is None:
                    raise ScenarioError("Saved results are unavailable on this bridge")
                result = loader(compiled, self.server.output_root)
                if (result.get("status") != "results" or result.get("terminal") is not True
                        or result.get("simulation_executed") is not False
                        or result.get("result_from_saved_run") is not True
                        or result.get("scenario_sha256") != compiled["scenario_sha256"]):
                    raise RuntimeError("Saved result identity or provenance is invalid")
                self.send_response(result)
                return
            if operation == "validate":
                self.send_response({"status": "validated", "terminal": True, "simulation_executed": False,
                           "scenario_sha256": compiled["scenario_sha256"],
                           "storage_initialization":compiled['storage_initialization']})
                return
            acquired = self.server.run_lock.acquire(blocking=False)
            if not acquired:
                self.send_response({"status": "busy", "terminal": True, "simulation_executed": False})
                return
            job_id = uuid.uuid4().hex
            job_dir = self.server.output_root / job_id
            write_json(job_dir / "compiled.json", compiled)
            write_json(job_dir / "scenario.json", compiled["scenario"])
```

### python/service.py，第75行起

[打开源码](../../python/service.py)

```python
    def __call__(self,compiled_file,output_dir,progress):
        self._ensure_engine(progress)
        requirements=self.engine.check_day_requirements(False,nargout=1)
        if not requirements['physical_model_available']:
            missing=requirements['missing']
            raise BackendUnavailable([missing] if isinstance(missing,str) else missing)
        progress('running',dict(model_source=str(ROOT/'simulink/simulator_uncertainty.slx'),
                                matlab_release=self.engine.version('-release')))
        output=io.StringIO()
        try:
            future=self.engine.run_latest_v2_day(str(compiled_file),str(output_dir),nargout=1,
                                                 stdout=output,stderr=output,background=True)
            started=time.monotonic()
            while not future.done():
                # A real build/run can exceed the VI's next-frame timeout.
                # Keep the same job alive without claiming simulation success.
                time.sleep(15)
                details=dict(elapsed_seconds=round(time.monotonic()-started,1))
                for name in ('build_progress.json','run_progress.json'):
                    file=Path(output_dir)/name
                    if file.exists():
                        try:
                            details[name.removesuffix('.json')]=json.loads(file.read_text(encoding='utf-8'))
                        except (OSError,ValueError):
                            pass
                progress('running',details)
            response=future.result()
            result = attach_result_payload(json.loads(response), output_dir)
            export = export_commands(Path(output_dir))
            return {**result, 'commands_available': True, 'commands_file': export['commands_file'],
                    'commands_manifest': str(Path(output_dir)/'commands_manifest.json')}
        finally:
            (Path(output_dir)/'matlab_messages.txt').write_text(output.getvalue(),encoding='utf-8')
```

### python/scenario.py，第19行起

[打开源码](../../python/scenario.py)

```python
def storage_initialization(scenario):
    rows=scenario['initial'].get('storage')
    values=STORAGE_DEFAULT_SOC if rows is None else tuple(next(r['soc_percent'] for r in rows if r['id']==name) for name in STORAGE_IDS)
    energy=[e if p==default else lo+p/100*(hi-lo) for p,default,e,lo,hi in zip(values,STORAGE_DEFAULT_SOC,STORAGE_DEFAULT_WH,STORAGE_MIN_WH,STORAGE_MAX_WH)]
    return dict(contract='initial_soc_v1',source='legacy_model_default' if rows is None else 'explicit_soc_percent',
                order=list(STORAGE_IDS),soc_percent=list(values),E_init_Wh=energy,E_min_Wh=list(STORAGE_MIN_WH),E_max_Wh=list(STORAGE_MAX_WH))
```

### matlab/common/prepare_day_inputs.m，第1行起

[打开源码](../../matlab/common/prepare_day_inputs.m)

```matlab
function inputs = prepare_day_inputs(compiledFile, forecastFile)
% Pure MATLAB application of a complete day; no Stateflow/Simscape required.
cfg = read_day_configuration(compiledFile);
original = load(forecastFile);
data = original;
inputs = struct('configuration',cfg,'forecast_original',original);
for k=1:numel(cfg.components)
    p=cfg.components(k);
    assert(isfield(original,p.forecast_field), 'Day:Forecast','Missing %s.',p.forecast_field);
    matrix=original.(p.forecast_field);
    assert(size(matrix,1)>=p.forecast_row && size(matrix,2)==24, ...
        'Day:Forecast','Unexpected forecast dimensions for %s.',p.id);
    source=matrix(p.forecast_row,:);
    assert(all(isfinite(source)), 'Day:Forecast','Nonfinite forecast for %s.',p.id);
    data.(p.forecast_field)(p.forecast_row,:)=source.*reshape(p.effective_scale,1,24);
    inputs.(['DayBase_' p.id])=repelem(source,60);
    inputs.(['DayScale_' p.id])=reshape(double(p.effective_scale),1,24);
    inputs.(['DayClosed_' p.id])=reshape(double(p.closed),1,24);
end
inputs.data=data;
inputs.W=cfg.W;
inputs.A=cfg.A(:,:,1);
end
```

### matlab/apply_latest_v2_day.m，第1行起

[打开源码](../../matlab/apply_latest_v2_day.m)

```matlab
function apply_latest_v2_day(mdl)
% InitFcn runs this AFTER v2 initAgents_f, which clears the base workspace.
workspace=get_param(mdl,'ModelWorkspace');
job=getVariable(workspace,'DayJobConfiguration');
inputs=prepare_day_inputs(job.compiled_file,job.forecast_file);
cfg=inputs.configuration;
socReceipt=apply_initial_soc(cfg,mdl);
assignin('base','data',inputs.data);
assignin('base','W',cfg.W);
assignin('base','A',cfg.A(:,:,1));
for k=1:numel(cfg.components)
    p=cfg.components(k);
    % Dispatch already includes power_scale. This separate binary gate makes
    % an outage exact without applying a power reduction a second time.
    assignin('base',['DayGate_' p.id],reshape(double(p.enabled).*double(p.closed),1,24));
    assignin('base',['DayClosed_' p.id],reshape(double(p.closed),1,24));
end
registry=evalin('base','agent_registry');
for k=1:numel(registry)
    registry(k).neighbor_indices=find(any(cfg.A(registry(k).index,:,:)~=0,3));
end
assignin('base','agent_registry',registry);
assignin('base','DayScenarioApplied',cfg);
snapshot=struct('scenario_sha256',cfg.scenario_sha256,'components',cfg.components, ...
    'storage_initialization',socReceipt, ...
    'agent_order',{cfg.agent_order},'A_flat',cfg.A_flat,'W_flat',cfg.W_flat, ...
    'forecast_file',job.forecast_file,'forecast_before',inputs.forecast_original, ...
    'forecast_applied',inputs.data);
fid=fopen(fullfile(job.output_dir,'applied_configuration.json'),'w','n','UTF-8');
assert(fid>=0,'LatestV2:Output','Cannot write applied inputs.');
cleanup=onCleanup(@() fclose(fid));
fprintf(fid,'%s',jsonencode(snapshot,'PrettyPrint',true));
fid2=fopen(fullfile(job.output_dir,'initial_soc_receipt.json'),'w','n','UTF-8');
assert(fid2>=0,'SOC:Receipt','Cannot write SOC receipt.');
fprintf(fid2,'%s',jsonencode(socReceipt,'PrettyPrint',true));fclose(fid2);
end
```

### matlab/common/weight_day_messages.m，第1行起

[打开源码](../../matlab/common/weight_day_messages.m)

```matlab
function y = weight_day_messages(u,W,agentIndex)
%#codegen
% Shared production kernel: each horizon column has its own graph weights.
y=u;
for neighbor=1:13
    for hour=1:24
        y(neighbor).Lambda_Vector(hour)=u(neighbor).Lambda_Vector(hour)*W(agentIndex,neighbor,hour);
        y(neighbor).DeltaP_Vector(hour)=u(neighbor).DeltaP_Vector(hour)*W(agentIndex,neighbor,hour);
    end
end
end
```

### matlab/run_latest_v2_day.m，第1行起

[打开源码](../../matlab/run_latest_v2_day.m)

```matlab
function text=run_latest_v2_day(compiledFile,outputDir,reuseExisting)
% Execute and verify the actual latest v2 electrical model for an effective day.
cleanup=onCleanup(@() closeModel);
try
    cfg=read_day_configuration(compiledFile);
    if nargin>=3 && reuseExisting
        manifest=jsondecode(fileread(fullfile(outputDir,'model_build.json')));
        mdl='simulator_uncertainty';
        if bdIsLoaded(mdl), close_system(mdl,0); end
        cd(outputDir);
        load_system(fullfile(outputDir,[mdl '.slx']));
        set_param(mdl,'StopTime','inf');
        save_system(mdl);
    else
        [mdl,manifest]=build_latest_v2_day(compiledFile,outputDir);
    end
    write(fullfile(outputDir,'run_progress.json'),struct('stage','simulating','started',datestr(now,30)));
    fprintf('LATEST_V2_SIMULATION_STARTED %s\n',datestr(now,30));
    simOut=sim(Simulink.SimulationInput(mdl));
    write(fullfile(outputDir,'run_progress.json'),struct('stage','verifying_outputs'));
    fprintf('LATEST_V2_SIMULATION_STOPPED %s\n',datestr(now,30));
    applied=evalin('base','DayScenarioApplied');
    save(fullfile(outputDir,'simulation_output.mat'),'simOut','applied','manifest','-v7.3');
    text=verify_saved_latest_v2_run(outputDir);
    plot_latest_v2_day(outputDir);
```

### python/day_results.py，第48行起

[打开源码](../../python/day_results.py)

```python
def _read_trace(folder, name, ready):
    samples = {}
    with (folder / f"{name}.csv").open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.reader(stream):
            if len(row) != 3:
                raise ValueError(f"{name}: expected raw time, effective time, value")
            raw, effective, value = map(float, row)
            if not all(map(math.isfinite, (raw, effective, value))):
                raise ValueError(f"{name}: nonfinite result")
            if effective < -TIME_TOLERANCE or effective > 86400 + TIME_TOLERANCE:
                continue
            index = round(effective / DT)
            if abs(effective - index * DT) > TIME_TOLERANCE:
                raise ValueError(f"{name}: samples are not on the 60 second grid")
            if abs(raw - effective - ready) > TIME_TOLERANCE:
                raise ValueError(f"{name}: raw and effective time disagree")
            if index in samples:
                raise ValueError(f"{name}: duplicate sample at {index * DT} seconds")
            samples[index] = (raw, effective, value)
    if set(samples) != set(range(SAMPLES)):
        raise ValueError(f"{name}: incomplete day: {len(samples)}/{SAMPLES} samples")
    return [samples[i] for i in range(SAMPLES)]
```

### python/sandbox.py，第34行起

[打开源码](../../python/sandbox.py)

```python
def _parameters(records,topology):
    commands={}
    for edge,cfg in topology['feeders'].items():
        f,t=cfg['from'],cfg['to']
        p=mapping.map_feeder(cfg,records[f],topology['nodes'][f]['type'],
                             records[t],topology['nodes'][t]['type'])
        # Legacy mapping used 1=forward; the manual specifies 0=forward.
        direction=topology['direction_forward'] if p.direction==1 else 1-topology['direction_forward']
        commands[int(cfg['device_id'].removeprefix('LED'))]=(direction,p.color,p.brightness,p.length,p.speed)
    for name,cfg in topology['nodes'].items():
        if cfg['type']=='DESD':
            p=mapping.map_desd_oled(records[name])
            # Explicit zero display replaces stale screen content. This is not
            # claimed to be a hardware blanking command (none documented).
            commands[int(cfg['device_id'].removeprefix('SCREEN'))]=(p.battery_pct,p.voltage1,p.voltage2,0,0) if p else (0,0,0,0,0)
        elif cfg['type']=='WT':
            p=mapping.map_wind_turbine(records[name],cfg)
            commands[int(cfg['device_id'].removeprefix('WT'))]=(p.speed,0,0,0,0)
    a,b=mapping.map_io_bitmask(records,topology)
    commands[int(topology['io_device']['device_id'])]=(a,b,0,0,0)
    return commands


def _changed(dev,old,new):
    if old is None:return True
    if 101<=dev<=115:
        return old[:2]!=new[:2] or old[3]!=new[3] or abs(old[2]-new[2])>10 or abs(old[4]-new[4])>2
    if 51<=dev<=54:return abs(old[0]-new[0])>3 or any(abs(x-y)>5 for x,y in zip(old[1:3],new[1:3]))
    if dev==81:return abs(old[0]-new[0])>3
    return old!=new
```

### python/sandbox.py，第91行起

[打开源码](../../python/sandbox.py)

```python
    profiles={c['id']:c for c in compiled['components']}
    from event_plan import State, compile_plan, appearance
    display_events=actual['scenario'].get('display_events',[])
    display_trace=compile_plan(dict(schema='event_plan_v1',days=1,events=display_events))['trace']
    states={};event_index=0
    boundaries=sorted(set(range(0,86401,step_seconds))|{e['minute']*60 for e in display_events})
    blocks=[];ledger=[];last={}
    for start,end in zip(boundaries,boundaries[1:]):
        begin=start//60;stop=end//60;hour=start//3600; width=(end-start)//60
        records={}
        for node in ALL_POWER_NODES:
            cfg=topology['nodes'][node]
            # The endpoint at 86400 is validated, never counted as a 1441st
            # one-minute interval. Power is averaged on [start,end).
            raw=sum(traces[f'DayPowerW_{node}'][begin:stop])/width
            power=raw if cfg['type']=='DESD' else abs(raw)
            profile=profiles.get(node)
            status='NORMAL'
            if profile and not profile['enabled'][hour]:status='OFFLINE'
            elif profile and not profile['closed'][hour]:status='ISOLATED'
            record=dict(P=power,status=status,measured_signed_w=raw)
            if cfg['type']=='DESD':
                record['soc_pct']=traces[f'DaySOCPercent_{node}'][begin]
                record['voltage_v']=traces[f'DayVoltageV_{node}'][begin]
            records[node]=record
        # Main-grid measurement is absent. This residual is deliberately
        # marked a visual proxy and ignores network losses.
        residual=sum(records[n]['P'] for n in ALL_POWER_NODES if topology['nodes'][n]['type']=='Load')-sum(records[n]['P'] for n in ALL_POWER_NODES if topology['nodes'][n]['type']!='Load')
        records['GRID']=dict(P=residual,status='NORMAL',provenance='unmeasured_balance_proxy')
        current=_parameters(records,topology)
        applied=[]
        while event_index<len(display_trace) and display_trace[event_index]['minute']*60<=start:
            event=display_trace[event_index];states[event['target']]=State(**event['after']);applied.append(event);event_index+=1
        for target,state in states.items():
            dev=int(target[1:]);old=current[dev];visual=appearance(state)
            # Retain physical endpoint isolation: a normal overlay cannot energise it.
            if visual=='off':current[dev]=(old[0],0,0,0,0)
            elif visual=='fault':current[dev]=(old[0],0,255,35,45)
            elif old[2]>0:current[dev]=(old[0],32 if visual=='limited' else 128,*old[2:])
        changed=[(dev,p) for dev,p in current.items() if _changed(dev,last.get(dev),p)]
        wait=round(end/86400*demo_ms)-round(start/86400*demo_ms)
        if changed:
            blocks.append(dict(start=start,commands=changed,wait=wait))
            last.update(changed)
        else:
            blocks[-1]['wait']+=wait
        ledger.append(dict(effective_start_seconds=start,effective_end_seconds=end,records=records,display_events_applied=applied,display_states={k:v.__dict__ for k,v in states.items()}))
    lines=[f'# v4_soc_input job={folder.name} scenario_sha256={actual["scenario_sha256"]}',
           '# Units: W / Wh / SOC percent. Feeder direction and grid balance are visual proxies.',
           '# Display timing: power interval mean; SOC at interval start; final endpoint is validation only.']
    for block in blocks:
        lines.append(f'# Day 1, hour {block["start"]//3600:02d}:{block["start"]%3600//60:02d}')
        for j,(dev,args) in enumerate(block['commands']):
            lines.append(' '.join(map(str,(dev,*args)))+' | '+str(block['wait'] if j==len(block['commands'])-1 else 0))
        lines.append('')
```

### python/integrated_playback.py，第70行起

[打开源码](../../python/integrated_playback.py)

```python
def publish(response):
 from sandbox import read_commands
 folder=Path(response['output_dir']).resolve()
 folder.relative_to(ROOT/'runs')
 manifest=json.loads((folder/'commands_manifest.json').read_text(encoding='utf-8'))
 file=folder/'commands.txt'
 digest=hashlib.sha256(file.read_bytes()).hexdigest()
 if digest!=manifest['command_sha256'] or manifest['job_id']!=response['job_id'] or manifest['scenario_sha256']!=response['scenario_sha256']:
  raise ValueError('Refusing to publish mismatched command identity')
 read_commands(file)
 if defer_change('publish',response):
  return dict(publication_deferred=True,commands_published=False,publication_reason='Stop playback and request matching results to publish')
 atomic(ROOT/'runtime/current_commands.txt',file.read_bytes())
 snapshot={**manifest,'source_commands_file':str(file),'integrated_commands_file':str(ROOT/'runtime/current_commands.txt')}
 atomic(ROOT/'runtime/current_task.json',json.dumps(snapshot,ensure_ascii=False,indent=2).encode('utf-8'))
 atomic(ROOT/'runs/latest_commands.json',json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf-8'))
 notify_native('CURRENT JOB: '+response['job_id']+' | '+str(manifest['total_wait_ms']/1000)+' s | '+str(manifest['command_count'])+' commands. Static 5-day image is a reference only.')
 return dict(integrated_commands_file=str(ROOT/'runtime/current_commands.txt'),current_task_file=str(ROOT/'runtime/current_task.json'))
```

## F. 评估结论及后续优先级

当前阶段可交付的是“有明确接口、可追踪结果的单日TXT生成系统”。不能宣称整个模型与每条展示规则都具备严格物理证明。

后续首先补实际支路与主网功率测量及能量平衡核验，再核查优化器终端SOC和调度收敛依据。工程上应完善模型/预测/源码版本身份、移植路径与播放原子交接。展示层再处理零功率灯效、限容多档区别及维修提示。以上为审查建议，此次没有修改算法或新增功能。
