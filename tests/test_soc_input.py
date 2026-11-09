"""SOC input contract checks; synthetic interfaces, not physical-run evidence."""
import copy,math,unittest
from unittest.mock import patch
from scenario import compile_scenario,ScenarioError,STORAGE_DEFAULT_SOC,STORAGE_DEFAULT_WH,STORAGE_MAX_WH,scenario_from_tables


def scenario(values=None):
 s=dict(schema_version=1,scenario_id='soc_comparison',horizon_hours=24,initial={},events=[])
 if values is not None:s['initial']['storage']=[dict(id=f'DESD{i}',soc_percent=x) for i,x in enumerate(values,1)]
 return s


class SOCInputTests(unittest.TestCase):
 def setUp(self):
  # These tests cover the legacy contract, independently of local production settings.
  legacy=patch('project_config.settings',return_value={})
  legacy.start();self.addCleanup(legacy.stop)
 def test_legacy_exact_and_explicit_equivalence(self):
  a=compile_scenario(scenario());b=compile_scenario(scenario(STORAGE_DEFAULT_SOC))
  self.assertEqual(a['storage_initialization']['E_init_Wh'],list(STORAGE_DEFAULT_WH))
  self.assertEqual(a['storage_initialization']['E_init_Wh'],b['storage_initialization']['E_init_Wh'])
  self.assertNotEqual(a['scenario_sha256'],b['scenario_sha256'])
 def test_boundaries_all_capacities(self):
  for v in (0,50,100):
   got=compile_scenario(scenario([v]*4))['storage_initialization']
   self.assertEqual(got['E_init_Wh'],[e*v/100 for e in STORAGE_MAX_WH])
 def test_bad_values(self):
  for v in (-1,101,True,False,None,'50',float('nan'),float('inf')):
   with self.subTest(value=v),self.assertRaises(ScenarioError):compile_scenario(scenario([v,20,20,20]))
 def test_missing_duplicate_unknown(self):
  for action in ('missing','duplicate','unknown','extra'):
   s=scenario([20]*4)
   if action=='missing':s['initial']['storage'].pop()
   if action=='duplicate':s['initial']['storage'][1]['id']='DESD1'
   if action=='unknown':s['initial']['storage'][1]['id']='DESD5'
   if action=='extra':s['initial']['storage'][1]['units']='kWh'
   with self.subTest(action=action),self.assertRaises(ScenarioError):compile_scenario(s)
 def test_identity_depends_on_soc_but_not_entry_order(self):
  s=scenario([20]*4);a=compile_scenario(s);s['initial']['storage'].reverse()
  self.assertEqual(a['scenario_sha256'],compile_scenario(s)['scenario_sha256'])
  self.assertNotEqual(a['scenario_sha256'],compile_scenario(scenario([80]*4))['scenario_sha256'])
 def test_native_table_format(self):
  s=dict(schema_version=1,scenario_id='native_soc',horizon_hours=24,input_format='table_v1',initial_table=[['storage',f'DESD{i}','soc_percent','50'] for i in range(1,5)],event_table=[])
  self.assertEqual(compile_scenario(s)['storage_initialization']['E_init_Wh'],[6000,4500,8000,5000])
  s['initial_table'][0][-1]='true'
  with self.assertRaises(ScenarioError):compile_scenario(s)
 def test_initial_soc_not_an_event(self):
  s=scenario([20]*4);s['events']=[dict(hour=1,object_type='storage',object_id='DESD1',property='soc_percent',value=50)]
  with self.assertRaises(ScenarioError):compile_scenario(s)
