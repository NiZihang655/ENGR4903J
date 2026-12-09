# Five-day native event-dispatch replay

This release uses the final MATLAB R2026a Simulink run and its original frozen inputs. It contains 7,201 measurements, including the final boundary, for 120 simulated hours. The sand-table TXT contains 120 hourly frames and 2,520 commands over 120 seconds.

Open `start.cmd`, keep the default five-day recovery template, then click **5-Day Demo** and **Stage TXT** in Simulink Workbench. The launcher installs missing measurements and frozen inputs. You can also run `py -3.11 tools/install_five_day_event_replay.py --stage` to verify and stage the TXT on an idle controller. Start playback from the controller.

- [English results figures](five_day_results.pdf)
- [Daily statistics](five_day_statistics.csv)
- [Playback TXT](commands.txt) and [command manifest](commands_manifest.json)
- [15-strip audit summary](strip_summary.csv) and [all 1,800 strip checks](strip_frame_audit.csv)
- [Native data, frozen scenario and event receipts](native_results.zip)

The IP diagram was used to check IDs 101–115 and their displayed endpoints. Strip 102 shows residential area 1 demand and strip 113 shows residential area 2 demand. Generator or PV isolation at the supply-side tap does not suppress an online residential load. The strips change from blue to green at D4 10:00 and 15:00 respectively. Strips 114 and 115 use signed grid exchange and go dark while the tie is open. Direction bytes follow the configured endpoint ordering. Branch values outside the grid tie use the display proxies listed in the manifest. The audit verifies the exported commands and does not measure physical strip polarity.

The D5 voltage controller regulates the communication center during island operation. The center reaches 475 V at the fifth minute and settles near 480 V. Its terminal voltage falls below 475 V after the grid tie closes and island regulation ends.
