# Hourly availability in Stateflow CoDEMS

The [multi-day runner](../matlab/run_daily_consensus.m) solves one 24-hour schedule at the start of each day. Each column of the schedule uses the devices available in that hour. The [event table](../config/recovery_daily_soc_events.json) must be known before the solve. An unexpected outage during execution does not trigger a new negotiation.

## From a scheduled event to the electrical model

For example, residential area 2 returns at 15:00 on day 4. The model excludes its demand from the first 15 hourly slots. At 15:00 its switch closes, its forecast contributes to the load, and its agent starts contributing to the corresponding components of the consensus messages.

The runner builds a 13 × 24 availability matrix for each daily model copy. The day-wide mask registers Stateflow channels. The hourly mask determines the following quantities.

- **Power.** The runner scales renewable forecasts, masks offline loads and sets the power bounds of unavailable generators and batteries to zero. The next day starts from measured battery SOC. A battery arriving for the first time starts at 50%.
- **Switches.** Electrical branches follow the same availability matrix. The grid tie closes only when the grid is available and the tie command is closed. The grid is outside the 13-agent graph.
- **Messages.** For hour `h` with `n` online agents, the weight between each pair of online agents, including self, is `1/n`. All other entries are zero. A single participant has weight one. With no participants the entire matrix is zero. The CommAdapter applies these weights to the hourly components of Lambda and DeltaP.

## Reading the outputs

Each `D*/schedule_audit.json` contains the availability matrix, dispatch in watts, planned balance and measured end-of-day SOC. The balance is generation plus renewable output and net battery discharge minus scheduled load. It omits grid exchange, losses and transient energy storage in the circuit.

The [comparison data](../demo/hourly_stateflow/daily.csv) use `Daily` for fixed daily weights and `Hourly` for hourly weights. Both runs solve once per day. [Probe results](../demo/hourly_stateflow/probe.csv) cover the weighted Lambda contribution from Agent 2 to Agent 1. The 492 samples cover only that directed link.

To compare two complete MATLAB runs, pass the reference directory, hourly directory and output directory to [compare_hourly_consensus.py](../tools/compare_hourly_consensus.py). The script reads the generated daily models, which are omitted from the [portable dataset](../demo/hourly_stateflow/README.md). The [MATLAB probe check](../matlab/check_hourly_probe.m) reads the saved daily simulation outputs and applied weights.
