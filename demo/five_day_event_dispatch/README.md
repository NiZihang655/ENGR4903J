# Event-dispatch replay

This dataset is an input to [install_five_day_event_replay.py](../../tools/install_five_day_event_replay.py). It uses a hybrid dispatch model with a centralized boundary planner, power trimming and voltage feedback. The Workbench uses the [hourly Stateflow dataset](../hourly_stateflow/README.md) for **5-Day Demo**.

The installer extracts [the saved inputs and measurements](native_results.zip), regenerates the replay and compares it byte for byte with [commands.txt](commands.txt). The [manifest](commands_manifest.json) records the input and output hashes.

The [five-day plots](five_day_results.pdf) and [daily statistics](five_day_statistics.csv) summarize this run. The [replay timeline](playback_timeline.json) links each simulated hour to the corresponding commands. See the [strip summary](strip_summary.csv) and [frame audit](strip_frame_audit.csv) for all 15 strips.
