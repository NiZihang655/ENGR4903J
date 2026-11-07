# 现场播放包（2026-10-31）

出发前唯一入口：双击本目录 **出发前检查.cmd**。只校验文件并打开说明，不启动LabVIEW、不发送网络报文。完整操作见 [现场手册](docs/现场手册.md)。

固定真实任务：07adfccd6d3045d99c0df919205a7ca3，四路初始SOC80%，report16_v1。冻结资料在 frozen/任务ID；这是既有真实仿真的证据副本，本次没有重跑Simulink。

播放文件：playback/60000/commands.txt（60秒累计等待）、playback/600000/commands.txt（600秒累计等待）。均203条，初始化21目标；配套manifest、display_ledger及timeline.csv。不能将累计等待当作严格墙钟耗时。

验收分层：A离线通过；B Python 127.0.0.1:18008实测通过，203条原始帧一致、最大累计发送偏差约16ms；C仅原生绑定/回读通过，原生UDP、script Status、完成/重放/停止退出尚未通过。实体设备完全未测。

现场打开停止状态的慢速原生副本：在本目录终端执行 `py -3.11 -B tools/launch_playback.py --seconds 600`。60秒使用 `--seconds 60`。入口只绑定并打开，不调用Run。只有负责人完成设备/供电/网络校准后，才在该新副本Global System页单次运行并打开5-Day开关；这一步才会产生实体发送。禁止使用旧目录旧开关。原生完整发送未经电脑端回环验收，首次现场运行应作为受控试验。

本机依赖：Python3.11、pywin32、已授权LabVIEW（本次原生COM实际可用）。播放不需要MATLAB。另一台机器的软件/许可和原生路径迁移尚未验证。勿运行tools/prepare.py：它是本次构建来源记录，不是现场入口。

证据：evidence/offline.json、loopback.json、udp_raw.json、native.json及原生导出XML；SHA256.json校验分发文件。source_before.json与source_preservation.json证明所选源任务文件和v4最新指针保持不变。
