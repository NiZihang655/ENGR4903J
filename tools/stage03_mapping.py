"""Record one traceable mapping for each row of the default recovery template."""
import json
from pathlib import Path


root = Path(__file__).resolve().parents[1]
out = root / "runs/stage03_topology"
events = json.loads((root / "config/recovery_daily_soc_events.json").read_text())
topology = json.loads((out / "topology.json").read_text())
paths = {r["path"].split("/",1)[1] for r in topology}
rows = []
for date, kind, node, field, value in events:
    agent = {"PV1":"PVAgent1","PV2":"PVAgent2","Hospital":"LoadAgent2",
             "CommCenter":"LoadAgent4","ResArea1":"LoadAgent1","ResArea2":"LoadAgent3"}.get(node)
    for prefix in ("Gen","DESD","WT"):
        if node.startswith(prefix):
            agent = node.replace(prefix,prefix+"Agent")
    power = "DayPowerW_"+node
    if field == "scale":
        control, signal = f"{agent}/Physics 内有功计划 × 倍率", power
    elif field == "eligible":
        control = f"{agent}/DayClosed_{node} + Physics/DayGate_{node}"
        signal = f"DaySwitch_{node}、DayCurrentA_{node}、{power}"
    elif field in ("connected","available") and node != "GRID":
        assert agent+"/Bus_Isolation_Switch_Conn2" in paths
        control = agent+"/Access_Control_PS_Conn1/2 → Bus_Isolation_Switch_Conn1/2（需逐时驱动并门控功率）"
        signal = "双端驱动命令与 "+power
    elif field == "power_w":
        control = agent+"/Control Layer 单小时计划 → storage_allowed_power"
        signal = f"DayAllowedPower_{node}、{power}、DaySOCPercent_{node}"
    elif field == "arrival_soc":
        control = agent+" 接入前能量初值（需核对离网期间能量和到场 SOC）"
        signal = "DaySOCPercent_"+node
    elif node == "GRID":
        control = "DC Voltage Source → 新联络开关 → Current Sensor；available AND tie_closed"
        signal = "联络命令、电流 A、500 V 源侧功率 W、负荷端电压 V"
    elif field == "label":
        control, signal = "场景说明", "事件时间戳"
    else:
        assert field == "standby_allowed"
        control, signal = "应急备用许可，无独立 Emergency 机组", "仅记录许可"
    rows.append([date,kind,node,field,value,control,signal])
notes = [
"D2 06:00 起全黑：外部 500 V 源必须物理断开，同时断开负荷和不可用资源并清零功率请求。接地仅指定零电位；断开后的漏导、吸收电阻与低压控制需做数值验证。",
"D3 08:00 至 D5 09:00：Gen1 和 DESD3 均为受控电流源。现有连接未识别出维持额定母线电压的孤岛控制。即使求解器完成，也须验证医院端电压、电流及电网交换才可判定供电。",
"D5 07:00 主网可用，09:00 才合闸；须分别核验开闸期交换与合闸后负荷恢复。",
"功率单位 W，储能指令正放负充；允许值为限幅后指令，实际功率取 Scopes 的电压电流乘积，SOC 为 %。DaySwitch 为控制信号。通信与展示状态不能用来判定供电。"]
keys = ["日期","类型","节点","字段","值","控制路径或待实现输入","验证信号"]
(out/"mapping.json").write_text(json.dumps(dict(events=[dict(zip(keys,r)) for r in rows],feasibility=notes),ensure_ascii=False,indent=2),encoding="utf-8")
(out/"mapping.md").write_text("# 五天默认模板逐项映射\n\n"+"\n\n".join(notes)+"\n\n|"+"|".join(keys)+"|\n|"+"---|"*len(keys)+"\n"+"\n".join("|"+"|".join(r)+"|" for r in rows),encoding="utf-8")
