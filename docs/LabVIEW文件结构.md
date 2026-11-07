# LabVIEW 文件结构

日常从根目录 start.cmd 启动，主文件固定为 labview/Controller.vi。版本标志只保留在外层目录与 version.json，VI 文件名不再包含 V5_。

- Controller.vi：主终端。
- Day_Control_Panel.vi：SOC、事件输入和结果图表。
- monitoring_center.vi、raspberry_pi_control_panel.vi、system_config.vi、timeline_config.vi、topology_config.vi、translation_control_panel.vi：主窗口内嵌页面。
- SandboxControl.lvproj：统一项目入口。
- TCP_Read_Frame.vi、TCP_Write_Frame.vi、Day_Build_Request.vi、SendUDP.vi 等：保留通信与请求组件。
- .ctl、.xctl、图片、config 和其他设备 VI：暂保留原位置，避免破坏静态依赖与设备界面；没有把“未手动打开”视为“未使用”。
- unused/：历史 SOC_、V5_ 命名副本、旧 ControllerUI_New 系列以及重复 Day_ControlCenter.lvproj，均移动保留而非删除。

动态页面引用、Python 状态通知、启动工具、验证工具、独立播放绑定工具和当前操作说明已同步到新名称。历史验收记录保留当时名称，整理映射见 structure_cleanup/changes.json。整理前快照见 evidence/structure_before_20261101。

runtime/current_commands.txt 的位置不变，重命名不改变仿真计算或播放协议。
