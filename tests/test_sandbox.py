"""Synthetic protocol fixtures only; these tests are NOT physical-run evidence."""
import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scenario import compile_scenario,load_scenario,write_json
from day_results import ALL_POWER_NODES
from sandbox import export_commands,read_commands,_parameters
from project_config import ROOT


class SandboxTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'runs');self.folder=Path(self.temp.name)
        self.compiled=compile_scenario(load_scenario(ROOT/'scenarios/demo_day.json'))
        # Explicitly synthetic SOC receipt: protocol fixture, not model evidence.
        fixture_soc=self.compiled['storage_initialization']
        write_json(self.folder/'initial_soc_verification.json',dict(
            scenario_sha256=self.compiled['scenario_sha256'],requested=fixture_soc,
            actual_model_receipt=dict(actual_E_init_Wh=fixture_soc['E_init_Wh']),
            measured_start_percent=fixture_soc['soc_percent'],measured_end_percent=fixture_soc['soc_percent'],synthetic_fixture=True))
        write_json(self.folder/'compiled.json',self.compiled)
        write_json(self.folder/'run_result.json',dict(status='completed',mapping_profile='report16_v1',
            simulation_executed=True,timed_events_executed=True,scenario_sha256=self.compiled['scenario_sha256'],
            effective_day_seconds=86400,ready_start_sim_seconds=120000,
            checks=[dict(name='SYNTHETIC_PROTOCOL_FIXTURE_ONLY',passed=True)]))
        write_json(self.folder/'model_build.json',dict(all_power_nodes=list(ALL_POWER_NODES)))
        names=[*(f'DayPowerW_{n}' for n in ALL_POWER_NODES),
               'DayTargetPower_PV1','DayTargetPower_ResArea1','DayCurrentA_PV2','DaySwitch_PV2',
               *(f'DaySOCPercent_DESD{i}' for i in range(1,5)),
               *(f'DayVoltageV_DESD{i}' for i in range(1,5))]
        for name in names:
            value=50 if 'SOCPercent' in name else 500 if 'Voltage' in name else 1 if 'Switch' in name else 100
            with (self.folder/(name+'.csv')).open('w',newline='') as f:
                csv.writer(f).writerows((120000+t,t,value) for t in range(0,86401,60))
        # Keep each test's latest pointer inside its own disposable version directory.
        self.root_patch=patch('sandbox.ROOT',self.folder);self.root_patch.start()
        (self.folder/'runs').mkdir();(self.folder/'config').mkdir()
        (self.folder/'config/sandbox.json').write_bytes((ROOT/'config/sandbox.json').read_bytes())

    def tearDown(self):
        self.root_patch.stop();self.temp.cleanup()

    def test_time_compression_sends_event_at_exact_proportional_boundary(self):
        manifest=export_commands(self.folder,demo_ms=60000)
        rows=read_commands(self.folder/'commands.txt')
        self.assertEqual(sum(r[-1] for r in rows),60000)
        self.assertEqual(len({r[0] for r in rows}),21)
        elapsed=0;off_times=[]
        for row in rows:
            if row[0]==91 and not row[1] & (1<<4):off_times.append(elapsed)
            elapsed+=row[-1]
        self.assertIn(20000,off_times)  # 08:00 / 24 hours * 60 seconds
        self.assertEqual(manifest['mapping_profile'],'report16_v1')
        self.assertEqual(manifest['power_unit'],'W')

    def test_endpoint_is_verified_but_not_a_1441st_interval(self):
        manifest=export_commands(self.folder,demo_ms=60001,step_seconds=60)
        ledger=json.loads((self.folder/'display_ledger.json').read_text(encoding='utf-8'))
        self.assertEqual(len(ledger['intervals']),1440)
        self.assertEqual(ledger['intervals'][-1]['effective_end_seconds'],86400)
        self.assertEqual(manifest['total_wait_ms'],60001)

    def test_all_strips_are_explicitly_refreshed_even_without_colour_changes(self):
        export_commands(self.folder,demo_ms=86400000)
        rows=read_commands(self.folder/'commands.txt')
        elapsed=0;at_hour={h:set() for h in range(24)}
        for row in rows:
            if elapsed%3600000==0 and row[0] in range(101,116):
                at_hour[elapsed//3600000].add(row[0])
            elapsed+=row[-1]
        self.assertTrue(all(devices==set(range(101,116)) for devices in at_hour.values()))

    def test_ordinary_lines_stay_green_independent_of_battery_soc(self):
        topology=json.loads((ROOT/'config/sandbox.json').read_text(encoding='utf-8'))
        records={n:dict(P=100,status='NORMAL',soc_pct=50,voltage_v=380) for n in topology['nodes']}
        records['Gen1']['P']=1000
        self.assertEqual(_parameters(records,topology)[109][1],96)
        records['DESD1']['soc_pct']=25
        self.assertEqual(_parameters(records,topology)[109][1],96)
        records['DESD1']['soc_pct']=15
        self.assertEqual(_parameters(records,topology)[109][1],96)
        self.assertGreater(_parameters(records,topology)[109][2],0)
        for node in ('DESD1','DESD2','DESD3','DESD4'):
            records[node]['soc_pct']=10
        self.assertEqual(_parameters(records,topology)[109][1],96)
        records['DESD1']['soc_pct']=50;records['Hospital']['power_scale']=0.5
        self.assertEqual(_parameters(records,topology)[109][1],96)
        records['Hospital']['status']='ISOLATED'
        self.assertEqual(_parameters(records,topology)[109][2:],(0,0,45))
        records['Hospital']['status']='NORMAL'
        records['Hospital']['P']=records['Gen1']['P']=0
        self.assertEqual(_parameters(records,topology)[109][2],0)

    def test_transformer_feeders_share_signed_exchange(self):
        topology = json.loads((ROOT/'config/sandbox.json').read_text(encoding='utf-8'))
        records = {name: dict(P=100, status='NORMAL', soc_pct=50, voltage_v=380)
                   for name in topology['nodes']}
        deadband = topology['feeder_display']['deadband_w']
        for power in (0, deadband, -deadband, 1500, -1500, 7500, -7500):
            with self.subTest(power=power):
                records['GRID']['P'] = power
                commands = _parameters(records, topology)
                if abs(power) <= deadband:
                    self.assertEqual(commands[114][2:], (0, 0, 0))
                    self.assertEqual(commands[115][2], 0)
                else:
                    self.assertEqual(commands[114][0], int(power < 0))
                    self.assertEqual(commands[114][0], commands[115][0])
                    # The same watts load the 15 kW feeder more than the 20 kW tie.
                    self.assertGreater(commands[114][2], commands[115][2])
                    self.assertLess(commands[114][4], commands[115][4])
        records['GRID']['status'] = 'ISOLATED'
        commands = _parameters(records, topology, branch_flows={'115': 9000})
        self.assertEqual(commands[114][2:], (0, 0, 0))
        self.assertEqual(commands[115][2], 0)
        self.assertGreater(commands[109][2], 0)
        self.assertGreater(commands[107][2], 0)

    def test_wind_motor_reasserts_unchanged_running_state_every_hour(self):
        export_commands(self.folder,demo_ms=86400000)
        elapsed=0;hours=set()
        for row in read_commands(self.folder/'commands.txt'):
            if row[0]==81 and elapsed%3600000==0:
                self.assertEqual(row[1],255)
                hours.add(elapsed//3600000)
            elapsed+=row[-1]
        self.assertEqual(hours,set(range(24)))

    def test_local_soc_thresholds_ignore_forecast_limits_and_isolation_is_dark(self):
        topology=json.loads((ROOT/'config/sandbox.json').read_text(encoding='utf-8'))
        records={n:dict(P=100,status='NORMAL',soc_pct=50,voltage_v=380) for n in topology['nodes']}
        records['PV1']['P']=1000
        for soc,hue in ((50,96),(30.01,96),(30,64),(20,64),(19.99,0)):
            records['DESD4']['soc_pct']=soc
            for scale in (0,0.5,1):
                records['PV1']['power_scale']=scale
                command=_parameters(records,topology)[111]
                self.assertEqual(command[1],hue,(soc,scale))
                self.assertGreater(command[2],0)
        records['PV1']['status']='ISOLATED'
        self.assertEqual(_parameters(records,topology)[111][2:],(0,0,45))

    def test_rejects_missing_soc_instead_of_inventing_empty_battery(self):
        (self.folder/'DaySOCPercent_DESD2.csv').unlink()
        with self.assertRaises(FileNotFoundError):export_commands(self.folder)

    def test_rejects_historical_building_mapping(self):
        result=json.loads((self.folder/'run_result.json').read_text())
        result.pop('mapping_profile');write_json(self.folder/'run_result.json',result)
        with self.assertRaisesRegex(ValueError,'Historical|historical'):export_commands(self.folder)

    def test_voltage_bytes_are_bounded_and_offline_screen_is_explicit(self):
        topology=json.loads((ROOT/'config/sandbox.json').read_text(encoding='utf-8'))
        records={n:dict(P=100,status='NORMAL',soc_pct=50,voltage_v=1000) for n in topology['nodes']}
        commands=_parameters(records,topology)
        self.assertEqual(commands[51],(50,255,255,0,0))
        records['DESD1']['status']='OFFLINE'
        self.assertEqual(_parameters(records,topology)[51],(0,0,0,0,0))

    def test_report_names_resolve_to_the_physical_load_rows(self):
        expected={'Hospital':('LoadAgent2',2),'CommCenter':('LoadAgent4',4),
                  'ResArea1':('LoadAgent1',1),'ResArea2':('LoadAgent3',3)}
        for row in self.compiled['components']:
            if row['id'] in expected:self.assertEqual((row['agent'],row['forecast_row']),expected[row['id']])


if __name__=='__main__':unittest.main()
