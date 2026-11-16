# Two-minute supply and recovery demonstration

Default native scenario: config/demo_two_minutes.json. Playback lasts 120 seconds. Four batteries start at 50% with a scheduled day-end target of 50%. Moderate PV curtailment and demand management replace the earlier severe depletion scenario. ResArea2 disconnects at 10:00 and reconnects at 15:00; PV and demand settings change at noon. Physical events are concentrated in three stages.

SOC curves are embedded directly in Controller > Results, above the day-end table and the existing five diagnostic graphs. The four series contain 1441 actual minute samples. No separate SOC window is loaded or opened. Non-result terminal responses clear old curves.

All 15 LED channels initialize and refresh hourly even when unchanged. Colour represents SOC only: green >30%, yellow 20–30% (inclusive), red <20%. Battery-adjacent feeders use local SOC; ordinary feeders use minimum online storage SOC as a system reserve indicator. Forecast power scaling, capacity limits and fault annotations cannot override the SOC colour. Disconnected, disabled or idle feeders remain dark. Display disconnection/permission/shedding events can extinguish a line; restoring permission uses the current SOC colour. Flow and grid balance remain visual estimates, not measured branch flows. This policy is recorded as soc_only_v3 in commands_manifest.json.

The current-task TXT is published automatically after successful native run/results. Select Current Task Playback (TXT) only when ready for the sandbox. Physical device response requires site acceptance.

Wind motor display: WT1 in config/sandbox.json sets motor_pwm_min=120, motor_pwm_max=200 and motor_deadband_w=1. The display uses relative wind (the cube root of measured power/rated power when no wind-speed signal is available) to interpolate between these PWM limits. Power at or below 1 W, or an isolated/offline turbine, produces zero PWM. These are configurable display values pending site calibration, not measured RPM or a verified starting threshold. This changes only device 81 commands; model forecasts, actual power, SOC curves and feeder colours are unaffected.

Acceptance on 2026-11-15: job 45677165d4054b4dac764783032ad630 completed 86400 seconds with 88 model checks. The four minimum SOC values were 11.03%, 10.11%, 20.77%, 10.11%; at most three were below 20% concurrently. Final SOC was 50.10-50.15%. Native Results readback verifies all four SOC series (1441 samples each). Python regression: 86 tests passed.

Native LabVIEW playback loopback: 522/522 UDP frames received across 21 devices, per-device payload and order verified; maximum schedule error 0.094 seconds. Original physical addresses restored afterward.

2026-11-16 SOC-only update: 88 Python regression tests passed. A native LabVIEW results request re-exported completed real job 7ac5513078304b979ee00655559ff4ed without rerunning Simulink. All 548 lit feeder intervals match their local/system SOC thresholds; all initially lit lines are green and ResArea2 feeders remain dark during isolation. The new TXT contains 526 commands for 21 devices and 120 seconds. See evidence/soc_only_20261116/acceptance.json. The earlier 522-frame loopback above applies to the previous TXT, not this updated export; physical playback of the new export remains to be checked on site.
