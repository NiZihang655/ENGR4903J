# Complete native LabVIEW run and current re-export

2026-11-16: current TXT re-export uses server v10_local_soc_green and local_soc_green_v4. It contains 508 commands over 120 seconds; SHA256 26ae8295a0cefe4c1ee6c740da852f43ff59fc7403ff7bafc9a34796f2e2d416. Ordinary powered lines are fixed green; only battery-adjacent lines use local SOC. See ../local_soc_green_20261116/acceptance.json. This supersedes the original 534-command export described below.

## Original full model run and original export

Source code main 63fb9e9; original server v9_wind_on_off. The recorded model run, SOC traces and physical quantities are unchanged. Historical receipts below retain the original export identity.

Job: f816e5c97ac94cf4aad4ced99e1b31c7.

- Full native LabVIEW run: 86400 effective seconds, 88 model checks passed.
- Four SOC series: 1441 actual samples each, native Results readback exact.
- TXT: runs/f816e5c97ac94cf4aad4ced99e1b31c7/commands.txt; 534 commands; 21 devices; 120 seconds.
- TXT SHA256: 8028f30926dec28c1ee00b3e23031d692e79cd3422d1762e62daac47263d3872.
- Wind commands: zero or 255; hourly refresh. PWM255 rotation was reported by the user on site; this new complete TXT has not been independently physically verified.
- Feeder colour: SOC only (green >30%, yellow 20–30%, red <20%); disconnected/idle lines dark. Initial lit lines all green.
- Full software regression before this run: 94 tests passed.
- Hardware playback remained off. The earlier 522-frame loopback evidence belongs to the previous export, not this 534-command file.

The five compact run files are included in Git. Complete MAT/CSV logs and model copies remain local for re-export. Device states may persist after playback; wind_motor_stop.txt stops device81 only.
