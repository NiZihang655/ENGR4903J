# Hourly Stateflow communication for multi-day runs

The multi-day runner still solves a 24-hour schedule once per day. The existing Stateflow channels are registered for the daily union of devices. For each hour the existing CommAdapter kernel applies the complete-graph consensus weights only inside the available subset. Offline rows and columns are zero. An empty hour has zero weights even when the model needs registered channels to initialize. A single participant has weight one. The main grid tie is an electrical switch, outside the 13-agent graph.

The agent schedule functions, including the pre-existing hourly power bounds, are unchanged from e375c55. The model uses the same physical switches and island regulator. This implements planned availability only. Unexpected events do not trigger another negotiation during execution.

Each D*/schedule_audit.json records the 13 chart outputs in W, the availability mask, signed residual and measured end SOC. The residual sums generator, renewable and signed battery dispatch and subtracts loads. It measures the planned balance, without a physical loss model. The original applied_hours.mat forecast contract is preserved. Use run.json communication = hourly_stateflow to distinguish new runs from older replay archives.

For comparison use a fixed-graph reference with the same read-only chart taps. Run python tools/compare_hourly_consensus.py REFERENCE NEW OUTPUT. It checks the two saved model copies, scheduling function equality, all hourly graphs, offline dispatch, settled switch states, island grid current and SOC limits. For five-day MATLAB probe validation add matlab to the path and call check_hourly_probe(NEW,REPORT_CSV). The probe samples the weighted Lambda contribution from agent 2 to agent 1. It does not observe every link.

On the five-day recovery scenario both runs completed. Maximum absolute scheduled residual was 0.023739 W with fixed daily weights and 0.049968 W with hourly weights. The new D4 10:00 Gen1 reading was 4312.32 W against a 4000 W rating. One-minute sampling cannot establish excursion duration. The hourly run also had two online voltage samples outside 450–550 V.
