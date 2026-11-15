"""SOC boundary contract and saved-result identity for the external algorithm."""
from pathlib import Path
import copy,json,sys,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from scenario import compile_scenario,ScenarioError

class LatestSOCProfileTests(unittest.TestCase):
    def setUp(self):
        self.scenario=json.loads((ROOT/'config/rainstorm_soc50_latest_20261109.json').read_text(encoding='utf-8'))
        self.config={'storage_profile':'rated_soc_terminal50_v2','algorithm_identity':'test-model-A'}

    def test_two_minute_demo_has_one_local_outage_and_two_minute_default(self):
        from project_config import settings
        demo=json.loads((ROOT/'config/demo_two_minutes.json').read_text(encoding='utf8'))
        compiled=compile_scenario(demo)
        edges=[e for e in compiled['scenario']['events'] if e['object_type']=='electrical_edge']
        self.assertEqual([(e['hour'],e['object_id'],e['value']) for e in edges],[(10,'E_ResArea2',False),(15,'E_ResArea2',True)])
        self.assertEqual(settings()['demo_duration_ms'],120000)

    def test_rated_capacity_and_limits(self):
        with patch('project_config.settings',return_value=self.config):
            s=compile_scenario(self.scenario)['storage_initialization']
        self.assertEqual(s['E_init_Wh'],[6000,4500,8000,5000])
        self.assertEqual(s['E_target_Wh'],s['E_init_Wh'])
        self.assertEqual(s['E_min_Wh'],[2400,1800,3200,2000])
        self.assertEqual(s['E_max_Wh'],[9600,7200,12800,8000])

    def test_emergency_profile_reserves_ten_percent_of_each_capacity(self):
        # The published default config must select the new contract.
        storage=compile_scenario(self.scenario)['storage_initialization']
        self.assertEqual(storage['contract'],'rated_soc_floor10_v3')
        self.assertEqual(storage['E_min_Wh'],[1200,900,1600,1000])

    def test_reject_old_script_soc(self):
        self.scenario['initial_table'][0][3]='30'
        with patch('project_config.settings',return_value=self.config):
            with self.assertRaisesRegex(ScenarioError,'50%'):
                compile_scenario(self.scenario)

    def test_result_identity_changes_with_algorithm(self):
        with patch('project_config.settings',return_value=self.config):
            first=compile_scenario(self.scenario)['scenario_sha256']
        with patch('project_config.settings',return_value={**self.config,'algorithm_identity':'test-model-B'}):
            second=compile_scenario(self.scenario)['scenario_sha256']
        self.assertNotEqual(first,second)

    def test_legacy_contract_still_available_without_profile(self):
        with patch('project_config.settings',return_value={}):
            self.assertEqual(compile_scenario(self.scenario)['storage_initialization']['contract'],'initial_soc_v1')

if __name__=='__main__':unittest.main()
