from pathlib import Path
import json,sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'python'))
from day_end import day_end_summary

class DayEndTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.folder=Path(self.temp.name)
        self.storage=dict(order=['DESD1','DESD2','DESD3','DESD4'],E_capacity_Wh=[12000,9000,16000,10000],
                          E_target_Wh=[6000,4500,8000,5000])
    def tearDown(self):self.temp.cleanup()
    def test_actual_end_value_and_percentage_point_difference(self):
        r=day_end_summary(self.folder,self.storage,[50]*4,[50.12,49.9,50,50.05])['storage']
        self.assertEqual(r[0]['final_soc_percent'],50.12)
        self.assertAlmostEqual(r[0]['deviation_pp'],0.12)
        self.assertAlmostEqual(r[1]['deviation_pp'],-0.1)
        self.assertAlmostEqual(r[0]['energy_end_Wh'],6014.4)
    def test_unknown_target_is_not_reported_as_passed_or_zero(self):
        del self.storage['E_target_Wh']
        r=day_end_summary(self.folder,self.storage,[50]*4,[50]*4)['storage'][0]
        self.assertIsNone(r['target_soc_percent']);self.assertIsNone(r['deviation_pp'])
    def test_planned_end_does_not_replace_physical_measurement(self):
        (self.folder/'terminal_soc_verification.json').write_text(json.dumps({'planned_final_soc_percent':[50]*4}))
        r=day_end_summary(self.folder,self.storage,[50]*4,[50.1]*4)['storage'][0]
        self.assertEqual(r['planned_final_soc_percent'],50)
        self.assertEqual(r['final_soc_percent'],50.1)
    def test_nonfinite_measurement_is_rejected(self):
        with self.assertRaises(ValueError):
            day_end_summary(self.folder,self.storage,[50]*4,[float('nan'),50,50,50])

if __name__=='__main__':unittest.main()
