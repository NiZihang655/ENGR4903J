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
 def test_export_preserves_short_events(self):
  c=scenario.compile_scenario(self.plan())
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);(p/'compiled.json').write_text(json.dumps(c));(p/'run_result.json').write_text(json.dumps(dict(mapping_profile='report16_v1',ready_start_sim_seconds=0)))
   def trace(folder,name,ready):return [(i*60,i*60,80 if 'SOC' in name else 300) for i in range(1441)]
   with patch.object(sandbox,'build_result_payload'),patch.object(sandbox,'_read_trace',side_effect=trace),patch.object(sandbox,'sha',return_value='test-fixture'):
    sandbox.export_commands(p,output_dir=p/'output',demo_ms=60000)
   ledger=json.loads((p/'output/display_ledger.json').read_text(encoding='utf-8'));self.assertTrue({36900,36960,37020}.issubset({x['effective_start_seconds'] for x in ledger['intervals']}))
   rows=sandbox.read_commands(p/'output/commands.txt');seq=[x[2:4] for x in rows if x[0]==106]
   self.assertTrue(any(x[0]==32 for x in seq));self.assertTrue(any(x==(0,255) for x in seq));self.assertTrue(any(x==(0,0) for x in seq));self.assertEqual(sum(x[-1] for x in rows),60000)

