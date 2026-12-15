# Single-day CoDEMS model

Open [simulator_uncertainty.slx](simulator_uncertainty.slx) to run the electrical model for one day. For hourly device access and a sequence of days, use the [Simulink Workbench](../README.md). Its [MATLAB runner](../matlab/run_daily_consensus.m) builds a separate copy for each day.

## Run the model

1. Set the MATLAB current folder to `simulink/`. The initialization callback runs [initAgents_f.m](initAgents_f.m) and loads [the hourly forecasts](Output/forecasted_data_1h.mat) relative to this directory.
2. Select the connected components in `Microgrid_Configuration`. In the standalone model these choices apply to the full day.
3. Review the network in `Communication_Topology_Editor` and forecast errors in `Uncertainty_Control_Panel`.
4. Click **Run**. The model uses an internal stop condition, so the Stop Time field may show `inf`.

The standalone model was tested with MATLAB R2025b, Simulink, Stateflow, Simscape, Simscape Electrical and Optimization Toolbox. The [five-day example](../demo/hourly_stateflow/README.md) was run with R2026a.

## Communication graph

The adjacency matrix retains all 13 rows and columns when a device disconnects. The [sandbox configuration](../config/sandbox.json) maps the four load agents to their building names.

| Index | Agent | Index | Agent |
|---:|---|---:|---|
| 1 | PV1 | 8 | Gen2 |
| 2 | Load1 (ResArea1) | 9 | Load3 (ResArea2) |
| 3 | Gen1 | 10 | DESD3 |
| 4 | WT1 | 11 | PV2 |
| 5 | Load2 (Hospital) | 12 | DESD4 |
| 6 | DESD1 | 13 | Load4 (CommCenter) |
| 7 | DESD2 | | |

Stop the simulation before editing. Click two active blue agents to toggle their link, or apply the complete graph, ring or clear preset. Green lines show active links. Dashed gray lines are saved links to inactive agents. Reconnecting an agent restores its saved links.

**Apply to Model** checks connectivity among active agents and writes a symmetric binary `AdjacencyConfig` with a zero diagonal. Applying also turns any positive legacy edge weight into a binary connection. **Cancel** discards the edits. Save a separate model copy to retain an experimental topology.

Initialization derives `ActiveAgentMask`, `A`, `D`, `L` and `W`. A disconnected agent has zero dispatch, opens both electrical terminals and drops out of the convergence check. The [multi-day runner](../docs/hourly-stateflow-communication.md) builds hourly weights from scheduled availability.

## Battery dispatch

The four batteries have rated capacities of 12, 9, 16 and 10 kWh. SOC is stored energy divided by rated capacity. The standalone defaults are 50% initial SOC, a 10–80% operating range and a 50% end-of-day schedule target.

Positive battery power denotes discharge. Each DESD agent updates a local equality multiplier for the terminal energy target.

```matlab
terminal_residual = E_init(ID) - delta_t * sum(P_DESD) - E_target(ID);
mu_terminal = mu_terminal + eta_mu_terminal * terminal_residual;
```

The multiplier starts at zero and can take either sign. The update contributes `-mu_terminal * delta_t` to each slot's power gradient. A connected battery must reach an absolute terminal residual below 0.1 Wh in addition to the power, energy and network checks. The physical SOC monitor integrates measured power, so its end value can differ from the scheduled target.

## Reading the signals

`ScheduleStatus` is 0 during negotiation and 1 after convergence. If the agents reach `K_MAX` before converging, the status becomes −1 and the physical model does not receive the unfinished schedule.

Use `Result_<AgentName>` for scheduled power and `Scopes` for electrical measurements after dispatch. The uncertainty panel can apply forecast errors separately to PV, wind and loads. `Uncertainty_Monitoring` shows forecast power, actual power, error ratios and the total power deviation.
