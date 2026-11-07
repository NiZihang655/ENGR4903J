# ENGR4903J Microgrid Simulation and Sandbox Controller

This Windows project lets the SJTU team configure a one-day microgrid scenario, run a MATLAB/Simulink model, inspect power and storage results in LabVIEW, and export commands for the physical sandbox. The current repository version is `v5_integrated`. The local simulation and hardware playback have separate verification records.

## System architecture

1. `start.cmd` runs `tools/launch.py`, which checks or starts the Python service and opens `labview/Controller.vi`. Start the VI with the LabVIEW Run arrow.
2. The **Day Simulation** panel submits a scenario to `python/service.py` over local TCP. `python/scenario.py` validates the tables and compiles physical inputs and display events. `validate` checks input, `prepare` checks model parameters, `run` computes a day, and `results` loads a saved run that matches the scenario.
3. Python uses MATLAB Engine to call `matlab/run_latest_v2_day.m`. The builder creates a job-local copy of the Simulink model and applies the forecast, electrical and communication events, and initial storage energy. MATLAB verifies and exports the timed results.
4. Python returns graph data over TCP and generates `commands.txt` from verified traces and display rules. The playback handoff checks task identity and publishes `runtime/current_commands.txt`. Starting playback in LabVIEW can send UDP commands to physical devices.

## Repository layout

| Path | Purpose |
|---|---|
| `config/` | Shared sandbox mapping, local environment template and scenario example |
| `docs/`, `evidence/` | Operating instructions, acceptance records and change evidence |
| `labview/` | `Controller.vi`, panel VIs, project and controls. Historical copies are under `unused/`. |
| `matlab/`, `simulink/` | Model build, run and verification scripts, base model, resources and forecasts |
| `python/` | TCP service, scenario compiler, result processing and sandbox publication |
| `tools/`, `tests/` | Launcher, diagnostics, regression tests and verification tools |
| `runs/`, `runtime/`, `logs/` | Job data, current playback handoff and diagnostics. Some historical snapshots are tracked. |

## Prerequisites

- Windows and Git. The project uses Windows paths and LabVIEW COM. The minimum Windows release has not been established.
- 64-bit Python 3.11 with the Windows `py` launcher. Install the packages listed below.
- Licensed LabVIEW 2026 with COM access. The integrated VIs have been used with this version. Verify any site-specific device drivers before hardware work.
- Licensed MATLAB R2026a or R2026b with Simulink, Stateflow, Simscape, Simscape Electrical and MATLAB Engine for Python. Existing native evidence uses R2026a. The backend also accepts R2026b, which requires separate verification. The configured MATLAB root must contain `extern/engines/python/dist`.

## Setup on a Windows computer

In PowerShell, choose an unused environment directory outside the checkout. The commands below use an environment under your user profile.

```powershell
git clone https://github.com/NiZihang655/ENGR4903J.git
Set-Location ENGR4903J
$engr4903Env = Join-Path $env:USERPROFILE 'ENGR4903J-venv'
py -3.11 -m venv $engr4903Env
$engr4903Python = Join-Path $engr4903Env 'Scripts/python.exe'
& $engr4903Python -m pip install -r requirements.txt
Copy-Item config/environment.example.json config/environment.json
Test-Path labview/Controller.vi, simulink/simulator_uncertainty.slx, simulink/Output/forecasted_data_1h.mat, config/sandbox.json
& $engr4903Python tools/cli.py doctor
```

Use `Copy-Item` for a fresh checkout. If a local configuration already exists, keep it and compare its keys with the template. All four path checks should return `True`. Review the `doctor` output for path errors. The diagnostic resolves installations without starting MATLAB or validating licenses. Open MATLAB separately to finish any first-time sign-in and license activation.

| Configuration | How to use it |
|---|---|
| `config/environment.example.json` | Shared starting point with the integrated VI loopback endpoint |
| `config/environment.json` | Required local copy. The launcher reads it directly. |
| `matlab_root` | MATLAB installation root. An empty value searches for `matlab` on `PATH`. |
| `labview_exe` | Full path to `LabVIEW.exe`. An empty value checks the default LabVIEW 2026 installation. |
| `tcp_host`, `tcp_port` | `127.0.0.3` and `18022` for the shipped VI. Keep the VI and backend matched. This is the local TCP endpoint. |
| `demo_duration_ms`, `matlab_startup_timeout_seconds` | TXT playback duration and MATLAB Engine startup timeout |
| `config/sandbox.json` | Shared mapping from model outputs to sandbox device commands |

Use forward slashes or escaped backslashes in JSON paths. Keep environment files and credentials out of commits. The optional `environment.local.json` override also belongs on the local machine and currently needs manual exclusion if used.

## Run a scenario

1. With the virtual environment above, run `& $engr4903Python -B tools/launch.py`. For the double-click workflow, install `requirements.txt` into the interpreter selected by `py -3.11`, then open `start.cmd`. Both invoke the same launcher. `start.cmd` does not select the virtual environment above.
2. Look for `READY v5_integrated` in the launcher output. The launcher opens `labview/Controller.vi`. Click **Run** and open **Day Simulation**.
3. In the initial table, add four rows using `storage | DESD1…DESD4 | soc_percent | 80`, with one storage ID per row. `80` represents 80%.
4. In the event table, enter `hour | object_type | object_id | property | value`. For example, enter `8 | component | PV1 | enabled | false` and `12 | component | PV1 | enabled | true`. The physical event hour is an integer. A display-only feeder row can use `10:15 | display_feeder | F106 | fault | {"value":true,"reason":"Fault indication"}`. See the [feeder event guide](docs/分钟馈线展示事件操作说明.md).
5. Set `operation` to `validate` and press **Submit**. Expect `validated`. If rejected, read the response JSON and correct the input.
6. Set `operation` to `run` and press **Submit**. Wait for `completed`; MATLAB startup and simulation take time. Check the job ID, simulation status and the five plots. Use `results` with identical inputs to retrieve a matching local job.
7. Check **Global System → Current Task Playback (TXT)** for the published task. Leave playback off for a software-only demonstration. The toggle can send real UDP commands. If publication is deferred, stop playback and request `results` again with the same input.

## Outputs and retention

Find the task under `runs/<job-id>/`. `Output/` holds the forecast copied for the job and any model-generated files saved there. The job root holds `simulation_output.mat`, compiled inputs, verification and trace files, `commands.txt`, and its manifest. Use the job ID from the response to locate the original data. `runtime/current_commands.txt` is the replaceable playback copy.

The Git retention rule for `runs/` keeps `Output/` and `commands.txt`. Preserve the full job separately if it must be loaded using `results` or exported again. Generated caches and local configuration belong on the local machine. Review changes under `logs/` and `runtime/` before staging because the repository already tracks some historical artifacts.

## Testing and verification

Run `& $engr4903Python tools/run_checks.py` from the root for the offline Python suite, including protocol and exporter checks. It writes `logs/regression_final.log`. Install `requirements-dev.txt` for the optional native SOC verifier, which requires a separately prepared LabVIEW session. Native model `prepare` checks parameters and initialization. `run` executes and verifies the physical model.

The existing records document a completed physical single-day run, chart data and TXT publication. They also cover Python playback loopback and a native single-frame UDP loopback. See the [acceptance matrix](docs/功能验收矩阵.md), [operating guide](docs/集成主终端说明.md) and [publication changes](docs/事件界面与播放保护变更.md).

## Known limitations

- Raspberry Pi/CHIL backend integration, five-day physical simulation and SOC carry-over remain pending.
- Minute-resolution feeder events are display annotations. The physical scenario uses hourly events. Legacy timeline and topology panels remain separate from the active event table.
- Native full-file playback and physical device behavior remain unverified. The publication guard checks playback state before updating and still has a race if playback starts just after the check.
- Fresh-machine end-to-end startup and third-party VI or driver requirements beyond the existing evidence require verification.

## Troubleshooting

| Symptom | Check |
|---|---|
| Missing configuration or service fails to start | Create the local configuration from the template. Run `tools/cli.py doctor` with the same Python interpreter and inspect `logs/bridge.log`. |
| MATLAB root, Engine or toolbox error | Verify the installed root, Engine distribution, license and required products. Confirm that the backend uses 64-bit Python 3.11. |
| LabVIEW fails to open or VI dependencies are missing | Check `labview_exe`, COM access and the project tree in `labview/SandboxControl.lvproj`. Keep the full `labview/` folder together. |
| TCP timeout or port already in use | Verify the configured endpoint and launcher `READY` message. Use `Get-NetTCPConnection -LocalPort 18022` to identify the listener. |
| Model reports missing forecast | Check `simulink/Output/forecasted_data_1h.mat` in the checkout and the task's `Output/` copy. |
| Graphs or TXT missing | Inspect the terminal response and job logs. `validate` and `prepare` do not produce physical results. For `results`, check exact scenario identity and availability of full local job files. |

## Team collaboration

Clone the repository, fetch and review updates before starting work, and pull with `--ff-only` on a clean `main` when synchronization is agreed. Develop on a personal branch, run relevant checks, commit focused changes and push the branch for a pull request. Coordinate before editing VI, SLX or MAT files. See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).
