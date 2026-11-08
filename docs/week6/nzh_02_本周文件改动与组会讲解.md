# Week 6：具体改动、技术理由与组会讲解准备

日期为2026-11-08。项目为v5_sandbox_preflight。本文区分“本周有记录的变更”与“解释现有链路所需的继承代码”。Git最初提交已经包含许多V5功能，不能把第一次看到的所有代码都归为本周新增。

## 1. 本周可以准确陈述的工作范围

可使用的汇报表述：我推进了单日输入到TXT生成的闭环验证，补充分钟馈线展示事件及状态规则，完善输入提示与播放发布检查，定位并修复了启动引用失效和整点验证问题，并设计局部灾害剧本检查生成命令的合理性。

准备技术追问时，应能解释每个改动为什么需要、落在哪个函数、如何验证。设备映射的端点功率差、固定灯带长度和风机估算公式大量沿用原translation；既有微电网优化器也不是本周重新实现的。本文的第一人称讲述用于汇报项目工作，不改变原算法的来源。

## 2. 改动清单及逐项解释

### 2.1 python/event_plan.py：独立展示状态

新增State，保存permitted、connected、fault、capacity、demand、repairing、shed。transition负责类型与合法性，compile_plan检查事件字段、时间、目标、顺序并记录前后状态，appearance决定展示类别。

旧做法用一个status表达故障、隔离、恢复，容易在恢复一项时把其他条件一起覆盖。新做法使“修复完成但未接回”仍保持熄灭。故障清除必须使用repair_complete，fault=false被拒绝；故障未修复时直接connected=true也被拒绝。

目的在于让剧情的因果顺序明确，而不是让每种状态都强制产生一个颜色。生产导出使用状态编译和appearance，但该文件的led辅助函数并不等于所有逻辑都接入生产，不能把其方向死区等规则说成已在TXT中启用。

### 2.2 python/scenario.py：接入原生五列表格

scenario_from_tables增加display_feeder分支，解析HH:MM，将value单元格的JSON拆成value与reason。原生行号成为order，控制同一时刻的事件顺序。normalize调用compile_plan校验，展示事件也进入规范场景和身份哈希。

原输入的物理事件仍采用整数小时，展示事件采用分钟。这避免把分钟显示提示误当成已经完成分钟物理故障。SOC仍是初始条件，不接受作为中途事件强行改写。

讲解例子：10:15 F106 fault，10:16 connected=false，两条事件分别生成故障与熄灭状态，不会被整小时聚合抹掉。

### 2.3 python/sandbox.py：分钟边界与状态叠加

原区间边界只来自固定步长。现在边界取固定采样边界和所有展示事件时刻的并集。读取真实功率后先生成基础设备参数，再按事件逐步推进状态并覆盖灯带表现。

同时保存event_trace.json与display_ledger.json，让每一条故障或关闭有原因与前后状态。恢复正常覆盖不会直接点亮基础映射已经判定关闭的端点；故障提示则可显示红色，因此它仍属于显示层语义。

这次全类型剧本中出现过全灯带熄灭，是因为把所有馈线同时设为shed。程序执行了该输入，但剧本不符合目标展示逻辑。后来将场景改成局部居民区与光伏隔离，证明功能覆盖与灾害合理性是两种验收维度。

### 2.4 LabVIEW两个VI：增加输入帮助

涉及labview/Day_Control_Panel.vi与Day_Scenario_Table_Editor.vi。通过原生ImportVIStrings和SaveInstrument更新事件表Description/Tip与面板提示，说明display_feeder、HH:MM、F101–F115、事件名称和value/reason参数形式。

这是帮助文字及选项说明的改动，尚未做成可点击的事件下拉选择器。证据为evidence/ui_guard_20261107中的修改前备份、manifest和verified.xml。修改工具为tools/update_event_help.py。

### 2.5 python/integrated_playback.py：发布保护

publish和invalidate替换当前文件前先读取LabVIEW播放状态。明确空闲才更新；正在播放或无法判断时，保留现文件并写pending_publication.json。

unknown采用保守处理，因为COM读取失败不代表播放器停止。停止播放后用户需用原场景再次results重新发布，pending文件没有自动排队执行器。

atomic采用临时文件加os.replace处理单文件替换。整个状态检查与多个文件发布并不具备共同事务锁，仍有竞态窗口。

### 2.6 tools/launch.py与integrated_playback.py：修复启动引用失效

引入保护后，启动器已持有Controller.vi引用，保护函数又获取同一个VI的临时引用，随后启动器在SetControlValue处出现“对象没有连接到服务器”。修复是给native_playback_state、defer_change、invalidate增加可选vi参数；启动器传入refs[0]复用已有引用。其余调用者继续使用默认探测路径。

对应提交b5fe1da，标题Fix LabVIEW startup reference handling。实际启动命令修复后正常结束，新增两个回归测试检查复用引用和播放中保留文件，总计63项Python测试通过。错误发生在READY之后，因此READY只证明服务就绪，不能独自证明LabVIEW界面启动成功。

### 2.7 matlab/verify_saved_latest_v2_run.m：整点验证修复

全类型任务4cba66425fba480aaeb865b5caf5455b完成仿真后，availability_PV2验证失败。CSV中本应12:00的数据时间为43199.9999999998秒，直接floor(t/3600)落到上一小时。进一步重验发现整点记录还可能位于离散更新前后，单纯加epsilon不足以解决所有对象。

最终在小时索引加入1e-6秒容差，并在availability、switch和off-command状态比较中排除距整点不超过1e-6秒的采样，继续检查其他点。功率、电流等稳态检查仍保留。修改的是验证边界语义，不是篡改测量值，也没有改优化器。

证据保存在evidence/full_day_20261107/verifier_before.m、run_console.log、reverify.py、reverify.log。重新验证同一个原始MAT后82项模型检查通过，生成默认406条与分钟版541条命令；正常results入口随后确认可读可导出。此任务经历过修复后重验，应如实描述。

### 2.8 config/rainstorm_local_flood_day_input.json：符合局部灾害逻辑的场景

将全覆盖压力测试替换为更适合演示的局部洪灾输入。四个SOC保持30%、50%、50%、80%；6–8点光伏受雨云影响；10点居民区2隔离；12点光伏2隔离；15点恢复光伏2；16点居民区2分批恢复；20点恢复居民区2正常需求。医院和通信中心保持接入。

physical closed与关联馈线connected同刻变化，使局部熄灭有物理输入依据。没有为了展示所有灯效给全网同时设置fault或shed。

该输入对应用户提供的任务9ac4907335d9470c86596de124e51647，结果70项模型检查、168条TXT命令、60000ms。最多4条馈线熄灭，医院3条关联灯带持续点亮，分钟测量也支持持续供电。

### 2.9 README与协作文档

README增加中文操作、目录、输出、测试与限制说明，保留英文内容，形成双语入口。仓库标准化提交67ab7f4用于安装与协作文档；本地AGENTS属于本机协作配置，不应当作为共享产品功能汇报。本次报告写作不执行提交或推送。

## 3. 测试文件分别验证什么

|文件|核心目的|
|---|---|
|tests/test_event_plan.py|状态转移、无效输入、故障恢复顺序等|
|tests/test_display_integration.py|从表格解析到分钟事件导出的串联|
|tests/test_playback_guard.py|播放中、未知、空闲及复用调用方VI引用|
|tests/test_integrated_playback.py|任务身份与发布行为；隔离模拟未播放状态|
|tests/test_soc_input.py|初始SOC输入合同|
|tests/test_sandbox.py|命令格式、时间与导出基础逻辑|

63项是Python测试数量，不能描述为63次真实Simulink仿真。MATLAB的70/82项属于不同剧本的物理结果验证，两种证据应分别汇报。

## 4. 原translation的继承与V5整体改造

|原文件|V5对应|正确归属|
|---|---|---|
|sim_adapter.py|day_results.py和sandbox.py，以及MATLAB验证程序|V5整体数据适配重构，不全部属于本周新写|
|mapping.py|device_mapping.py|主要公式继承，统一W/Wh并限制电压字节|
|txt_writer.py|sandbox.py|继承变化阈值思想；V5改时间调度与验证，本周补展示事件|
|topology.json|config/sandbox.json|设备与馈线端点大量沿用，增加映射身份和方向约定|
|timeline状态解释|scenario.py/event_plan.py|本周重点是独立分钟展示状态接入|

原版已有双端功率差、亮度80–255、速度3–45、固定长度35、风机立方根估算、差分发送。V5仍未增加真正逐支路潮流测量。v5的正向方向字节由导出层按配置转为0，现场方向需要校准。

## 5. 可以按文件演示的组会讲述顺序

1. 我先统一了输入合同。打开scenario.py中的scenario_from_tables，解释字符串表格怎样变成类型明确的场景。
2. 我将物理事件和展示事件分开。打开compile_scenario与event_plan，说明谁进入模型、谁改变显示。
3. 我补充事件时间边界。打开sandbox的boundaries，说明分钟事件为什么不会丢。
4. 我增加追踪证据。打开event_trace和display_ledger，把一个隔离事件对应到最终熄灭命令。
5. 我处理实际运行问题。展示启动引用修复和整点验证案例，说明复现、定位与修复依据。
6. 我重新检查剧本合理性。对照全覆盖任务与局部灾害任务，解释为什么本周的目标是正确表达，而不是让所有元件都闪一遍。
7. 我明确验收边界。软件单日闭环完成，显示估计与硬件响应仍需后续工作。

这些句子应结合自己实际掌握和负责的工作使用。能解释调用链、公式和验证证据，比声称所有模块从零实现更有说服力。

## 6. 常见追问与回答依据

**为什么需要两个场景JSON？** scenario保存输入意图，compiled保存供模型直接使用的确定性序列与矩阵。

**输入SOC为何不是一直保持30%？** 30%只设定t=0的能量，之后由模型功率积分改变。

**为什么修好后灯还不亮？** 修复完成不等于闭合连接，connected仍可能为false。

**为什么灯亮不能证明有供电？** 映射有最低亮度且采用端点差估算，要用实际功率、电流验证。

**有没有改微电网优化器？** 本周列出的重点是接口、状态、导出、发布和验证；不能把旧优化器作为本周新增成果。

**TXT与runtime有什么区别？** 前者属于固定任务，后者是经过身份校验后发布的当前副本。

**MAT存在为什么还失败？** 计算完成之后还要通过验证，失败时不应把未经核验的数据直接当作可交付TXT。

**全类型剧本为何全灯灭？** 输入要求全部shed，说明剧本设计需要合理性约束，不能只追求覆盖数量。

## 7. 阶段验收表述

单日输入→实际仿真→验证→TXT已阶段性贯通。局部洪灾结果符合隔离、恢复和医院持续供电的展示预期。完整原生LabVIEW交互、真实设备全文件执行、严格播放互斥、真实馈线潮流和跨日SOC不在本次已完成验收范围。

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
