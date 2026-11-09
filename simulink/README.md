# Multi-Agent Simulink Simulator Usage Guide

This project is a MATLAB/Simulink cyber-physical simulator for a multi-agent microgrid. It combines a distributed multi-agent scheduling layer with a physical electrical dynamics layer. 

The project has been checked in the following environment:

- MATLAB/Simulink R2025b
- Simulink
- Stateflow
- Simscape
- Simscape Electrical
- Optimization Toolbox

Earlier MATLAB releases may work, but they have not been verified for this project.

## Project File Map

- `simulator_uncertainty.slx`: the main Simulink model to open and run.
- `initAgents_f.m`: the initialization script. It defines the agent layout, communication topology, optimizer settings, uncertainty parameters, result signals, and shared communication data structures.
- `Output/forecasted_data_1h.mat`: forecast input data loaded by the initialization script.
- `Output/*.mat`: additional scheduling, redispatch, economic dispatch, and centralized scheduling data files.
- `Resources/`: image and interface resources used for documentation or model presentation.
- `slprj/`: Simulink-generated cache files. Users normally do not need to edit this folder.

## Initialization Behavior

Before running the model, set the MATLAB **Current Folder** to the project root folder:

```text
Multi-agent_Simulator_2026_v1
```

This is required because `initAgents_f.m` loads input data with a relative path:

```matlab
data = load('./Output/forecasted_data_1h.mat');
```

The Simulink model calls `initAgents_f()` automatically through its model initialization callback, so users normally do not need to run the script manually. If the model reports missing variables, missing forecast data, or path-related errors, first check that the MATLAB Current Folder is the project root.

## Basic Run Workflow

1. Open MATLAB.
2. Set the MATLAB Current Folder to the project root folder.
3. Open `simulator_uncertainty.slx`.
4. Check or adjust the settings in `Uncertainty_Control_Panel`.
5. Click **Run** in Simulink.
6. Wait for the simulation to stop automatically.

The model Stop Time is set to `inf`. This is expected. The simulation is not meant to run forever; when the internal completion condition is reached, the model stops through its internal Stop Simulation logic. The total running time would take around 2 minutes(depending on the communication topology).

## Component Access and Communication Configuration

Use the two top-level configuration blocks before starting a simulation:

- `Microgrid_Configuration` contains the 13 component access checkboxes.
- Double-click `Communication_Topology_Editor` to edit communication links graphically.

The 13 matrix rows and columns always use this order:

| Index | Component | Index | Component |
|---:|---|---:|---|
| 1 | PV1 | 8 | Gen2 |
| 2 | Load1 | 9 | Load3 |
| 3 | Gen1 | 10 | DESD3 |
| 4 | WT1 | 11 | PV2 |
| 5 | Load2 | 12 | DESD4 |
| 6 | DESD1 | 13 | Load4 |
| 7 | DESD2 |  |  |

The saved communication topology is always a `13x13` adjacency matrix in this order. Do not reduce the matrix size when one or more components are disconnected. Component access is represented separately by `ActiveAgentMask`; during initialization, the model derives the effective active communication graph from the saved 13-node topology and the current access mask.

Each checkbox controls one component for the entire run. A disconnected component:

- publishes zero communication data and does not participate in consensus;
- is excluded from the `Scheduling_done` completion condition;
- stores a zero 24-hour dispatch result;
- does not block the ready signals; and
- opens both Simscape terminals between the component and the DC bus.

## Communication Topology Usage

The recommended way to edit the topology is the graphical `Communication_Topology_Editor` block in the top level of `simulator_uncertainty.slx`.

1. Stop the simulation if it is running.
2. Set component access first in `Microgrid_Configuration`.
3. Double-click `Communication_Topology_Editor`.
4. Click two active blue agents to add or remove an undirected communication edge.
5. Use the preset buttons if needed:
   - active-node complete graph
   - active-node ring graph
   - clear active-node edges
6. Click **Apply to Model**.
7. Save `simulator_uncertainty.slx` if the topology should be kept for future runs.

The topology editor places all agents on a circular network diagram. Active agents are blue and inactive agents are gray. Green solid lines are effective communication links; gray dashed lines are saved links involving inactive agents.

To change a link, click the first active agent and then the second. The editor immediately adds or removes the undirected edge in its working copy. The shortcut buttons create a complete graph or ring among the currently active agents, or clear the active-agent edges so a new graph can be built.

Click **Apply to Model** when finished. The editor only accepts a connected active-agent graph and highlights unreachable agents in red when validation fails. Applying writes a symmetric binary topology to the hidden `AdjacencyConfig` parameter and marks the model as modified. Save the Simulink model normally to retain it; **Cancel** closes the editor without changing the model.

Inactive agents cannot be selected in the editor. Their saved edges are retained and become available again if the component is re-enabled. If an older weighted topology is loaded, every positive weight is displayed as a connected edge and is converted to weight `1` only when the visual edit is applied.

At model initialization, `initAgents_f.m` validates the saved configuration and derives `ActiveAgentMask`, effective `A`, `D`, `L`, and `W`. Invalid or disconnected configurations stop before simulation with a diagnostic naming the problem.

Topology rules to keep in mind:

- `AdjacencyConfig` must be real, finite, symmetric, binary after normalization, and `13x13` with a zero diagonal.
- Only the subgraph induced by active agents must be connected. Edges connected to inactive agents are ignored during the current run.
- Applying a topology is not the same as saving the model. Apply changes first, then save the `.slx` file if the new topology should become the default.
- The derived matrices `A`, `D`, `L`, and `W` are generated during initialization. Do not edit them directly in the workspace as a way to configure topology.
- The editor cannot apply changes while the simulation is running.

## Uncertainty Control

The `Uncertainty_Control_Panel` subsystem controls forecast uncertainty for PV, WT, and Load agents.

The panel provides:

- a global uncertainty switch
- PV, WT, and Load uncertainty switches
- PV, WT, and Load uncertainty level controls

Forecast uncertainty affects the actual power used by the physical layer. The original forecast curve remains the reference signal, while the uncertainty interface generates an error ratio and applies it to the physical power input.

Use `Uncertainty_Monitoring` to inspect uncertainty-related signals such as:

- forecast power
- actual power
- error ratio
- uncertainty-induced total power deviation

When uncertainty is disabled, forecast and actual power should match.

## Runtime Sequence

The simulation runs in a staged cyber-physical sequence:

1. The system first runs the CoDEMS algorithm in the multi-agent scheduling layer.
2. Each agent uses a Stateflow-controlled state machine for information exchange and local scheduling updates.
3. After all agents reach the convergence or ready condition, the dispatch results are transferred to the physical dynamics module.
4. The physical layer then runs the electrical simulation based on the scheduled power results.

If the active agents do not converge before `K_MAX`, `ScheduleStatus` becomes `-1` and the simulation stops without sending the last iterate to the physical layer. `ScheduleStatus` is `0` while scheduling and `1` after successful convergence.

Physical-layer outputs before dispatch results are ready should not be interpreted as final system-level behavior. For system-level validation, wait until the scheduling layer has completed and the dispatch results have been handed to the physical dynamics module.

## Battery SOC constraints

Battery SOC is measured against rated energy capacity, `100 * E / E_capacity`.
The four rated capacities are `[12 9 16 10]` kWh. In `initAgents_f.m`, all
batteries start at 50% SOC, their permitted energy range is 20%–80% SOC, and
each connected battery must finish the 24-hour schedule at 50% SOC:

```matlab
E_capacity = [12 9 16 10] * 1000; % Wh
E_min = 0.2 * E_capacity;
E_max = 0.8 * E_capacity;
E_init = 0.5 * E_capacity;
E_target = 0.5 * E_capacity;
eta_mu_terminal = 0.02;
```

Each DESD Agent retains its energy-limit multipliers `mu1` and `mu2` and has
one local scalar equality multiplier, `mu_terminal`, initialized to zero.
Positive scheduled battery power means discharge. Each iteration adds
`-mu_terminal * delta_t` to every time slot's power gradient, then updates
the multiplier after updating the complete power schedule:

```matlab
terminal_residual = E_init(ID) - delta_t * sum(P_DESD) - E_target(ID);
mu_terminal = mu_terminal + eta_mu_terminal * terminal_residual;
```

The equality multiplier can be positive or negative. The battery reports
convergence only when `abs(terminal_residual) < 0.1` Wh as well as satisfying
the existing power, energy-limit, and network convergence checks. The energy-limit
residual check also retains its existing 0.1 Wh tolerance. Disconnected
batteries do not participate in this condition. A scheduling timeout remains
a failure and does not transfer an unconverged schedule to the physical layer.

The terminal 50% acceptance criterion applies to the **dispatch schedule**.
The physical SOC monitors integrate actual battery power with the same initial
energy and limits, and display SOC relative to rated capacity. Physical tracking
error can cause actual terminal SOC to differ from the scheduled target; report
that difference separately rather than treating the schedule constraint as a
physical feedback controller.

Run the repeatable verification from the project root:

```matlab
addpath('tests');
report = verify_battery_soc_constraints();
```

It checks the actual chart update code, compiles the model, and runs the saved
configuration, all components enabled, and one battery disconnected. It returns
scheduled SOC, energy-limit and terminal errors, and actual terminal SOC without
saving its temporary configuration or logging changes to the model.
Recorded results are available in [the battery SOC validation report](Output/battery_soc_validation.md).

## Result Interpretation

Useful places to inspect results include:

- `Scopes`: voltage, current, power, and other physical-layer signals.
- `Uncertainty_Monitoring`: forecast-vs-actual behavior and uncertainty error signals.
- `Result_<AgentName>` signals: per-agent dispatch results created during initialization.

The model uses grouped ready signals, including:

- `PVAgent_ready`
- `LoadAgent_ready`
- `GenAgent_ready`

System-level evaluation should start only after the relevant ready condition is satisfied. Before that point, physical-layer signals may not represent a valid scheduled operating condition.
