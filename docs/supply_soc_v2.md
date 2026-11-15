# Two-minute supply and recovery demonstration

Default native scenario: config/demo_two_minutes.json. Playback lasts 120 seconds. Four batteries start at 50% with a scheduled day-end target of 50%. Moderate PV curtailment and demand management replace the earlier severe depletion scenario. ResArea2 disconnects at 10:00 and reconnects at 15:00; PV and demand settings change at noon. Physical events are concentrated in three stages.

SOC curves are embedded directly in Controller > Results, above the day-end table and the existing five diagnostic graphs. The four series contain 1441 actual minute samples. No separate SOC window is loaded or opened. Non-result terminal responses clear old curves.

All 15 LED channels initialize and refresh hourly even when unchanged. Battery-adjacent feeders use local SOC; ordinary feeders use minimum online storage SOC as a system reserve indicator. Green >30%, yellow 20–30%, red <20%. Curtailment sets at least yellow; critical reserve takes precedence. Disconnected or idle feeders remain dark. Flow and grid balance remain visual estimates, not measured branch flows.

The current-task TXT is published automatically after successful native run/results. Select Current Task Playback (TXT) only when ready for the sandbox. Physical device response requires site acceptance.

Acceptance on 2026-11-15: job 45677165d4054b4dac764783032ad630 completed 86400 seconds with 88 model checks. The four minimum SOC values were 11.03%, 10.11%, 20.77%, 10.11%; at most three were below 20% concurrently. Final SOC was 50.10-50.15%. Native Results readback verifies all four SOC series (1441 samples each). Python regression: 86 tests passed.

Native LabVIEW playback loopback: 522/522 UDP frames received across 21 devices, per-device payload and order verified; maximum schedule error 0.094 seconds. Original physical addresses restored afterward.
