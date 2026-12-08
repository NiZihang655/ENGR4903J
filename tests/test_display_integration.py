import unittest,json,tempfile,sys
from pathlib import Path
from unittest.mock import patch
import scenario,sandbox
ROOT=Path(__file__).resolve().parents[1]
class DisplayIntegrationTests(unittest.TestCase):
 def plan(self):
  return dict(schema_version=1,scenario_id='display_test',horizon_hours=24,input_format='table_v1',initial_table=[],event_table=[['10:15','display_feeder','F106','capacity','{"value":0.5,"reason":"受限演示"}'],['10:16','display_feeder','F106','fault','{"value":true,"reason":"故障提示演示"}'],['10:17','display_feeder','F106','connected','{"value":false,"reason":"隔离演示"}']])
 def test_compile_and_contract(self):
  c=scenario.compile_scenario(self.plan());self.assertEqual(c['scenario']['display_events'][0]['minute'],615)
  p=self.plan();p['event_table'][0][0]='24:00'
  with self.assertRaises(scenario.ScenarioError):scenario.compile_scenario(p)
  p=self.plan();p['event_table'][0][2]='GRID'
  with self.assertRaises(scenario.ScenarioError):scenario.compile_scenario(p)
 def test_capacity_and_fault_annotations_do_not_override_high_soc(self):
  c=scenario.compile_scenario(self.plan())
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);(p/'compiled.json').write_text(json.dumps(c));(p/'run_result.json').write_text(json.dumps(dict(mapping_profile='report16_v1',ready_start_sim_seconds=0)))
   def trace(folder,name,ready):
    value=50 if 'SOC' in name else 120 if name=='DayPowerW_DESD3' else 300
    return [(i*60,i*60,value) for i in range(1441)]
   with patch.object(sandbox,'build_result_payload'),patch.object(sandbox,'_read_trace',side_effect=trace),patch.object(sandbox,'sha',return_value='test-fixture'):
    sandbox.export_commands(p,output_dir=p/'output',demo_ms=120000)
   intervals=json.loads((p/'output/display_ledger.json').read_text(encoding='utf-8'))['intervals']
   outputs={row['effective_start_seconds']:row['feeder_output']['F106'] for row in intervals}
   for minute in (615,616):
    self.assertEqual(outputs[minute*60]['hue'],96)
    self.assertGreater(outputs[minute*60]['brightness'],0)
   self.assertEqual(outputs[617*60]['brightness'],0)
 def test_export_preserves_short_events(self):
  c=scenario.compile_scenario(self.plan())
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);(p/'compiled.json').write_text(json.dumps(c));(p/'run_result.json').write_text(json.dumps(dict(mapping_profile='report16_v1',ready_start_sim_seconds=0)))
   def trace(folder,name,ready):
    def value(i):
     if name=='DaySOCPercent_DESD3':
      return {615:30,616:20,617:19.99,618:10,619:10,620:20,621:30.01}.get(i,50)
     if 'SOC' in name:return 50
     if name=='DayPowerW_DESD3':return -120 if i>=619 else 120
     return 300
    return [(i*60,i*60,value(i)) for i in range(1441)]
   with patch.object(sandbox,'build_result_payload'),patch.object(sandbox,'_read_trace',side_effect=trace),patch.object(sandbox,'sha',return_value='test-fixture'):
    sandbox.export_commands(p,output_dir=p/'output',demo_ms=60000)
   ledger=json.loads((p/'output/display_ledger.json').read_text(encoding='utf-8'));self.assertTrue({36900,36960,37020}.issubset({x['effective_start_seconds'] for x in ledger['intervals']}))
   rows=sandbox.read_commands(p/'output/commands.txt')
   times={};elapsed=0
   for dev,direction,hue,brightness,length,speed,wait in rows:
    times.setdefault(dev,{})[elapsed]=(hue if brightness else None)
    elapsed+=wait
   def shown(dev,minute):
    instant=round(minute/1440*60000)
    return times[dev][max(t for t in times[dev] if t<=instant)]
   self.assertEqual(elapsed,60000)
   self.assertEqual([shown(107,m) for m in range(614,622)],[96,64,64,0,None,0,64,96])
   self.assertEqual([shown(106,m) for m in (615,616,617,620)],[64,64,None,None])
   self.assertEqual(shown(112,617),96)
   self.assertEqual(shown(115,617),96)  # The single-day fixture has nonzero grid exchange.
   self.assertEqual(shown(114,617),shown(115,617))
   self.assertEqual(shown(109,617),96)  # Ordinary line stays green despite low SOC elsewhere.

