# Changelog

All notable changes to this project are documented here.

## [Unreleased]

### Added

- English setup and operating instructions, and a team contribution guide.
- An optional development requirements file for the native SOC verification tool.

### Fixed

- Aligned the shared environment template with the shipped LabVIEW TCP endpoint.

## [v5_integrated]

### Added

- Integrated the native LabVIEW terminal, local Python service and single-day MATLAB/Simulink workflow, extending `v4_soc_input`.
- Added minute-resolution feeder display events and trace output while retaining hourly physical events.
- Added event table help and a publication guard that defers replacement while playback is active or its state is unknown.

### Verification

- Recorded native single-day simulation, result charts and TXT handoff. Native full-file playback and physical hardware acceptance remain open.
- See the [V5 acceptance matrix](docs/功能验收矩阵.md) and [November work record](docs/近期工作简明记录_20261107.md) for the underlying evidence.
