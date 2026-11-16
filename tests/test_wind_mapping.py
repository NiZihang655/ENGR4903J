import json
import unittest
from device_mapping import map_wind_turbine
from project_config import ROOT


class WindMappingTests(unittest.TestCase):
    def setUp(self):
        self.cfg=json.loads((ROOT/'config/sandbox.json').read_text(encoding='utf-8'))['nodes']['WT1']

    def test_zero_noise_and_disconnection_stop_motor(self):
        for power in (-1,0,0.25,1):
            self.assertEqual(map_wind_turbine(dict(P=power),self.cfg).speed,0)
        for status in ('OFFLINE','ISOLATED','FAULT'):
            self.assertEqual(map_wind_turbine(dict(P=1000,status=status),self.cfg).speed,0)

    def test_output_is_monotone_bounded_and_saturates(self):
        cfg={**self.cfg,'motor_pwm_min':120,'motor_pwm_max':200}
        speeds=[map_wind_turbine(dict(P=p),cfg).speed for p in (1.01,10,100,500,1050,2000)]
        self.assertEqual(speeds,sorted(speeds))
        self.assertTrue(all(120 <= value <= 200 for value in speeds))
        self.assertGreater(len(set(speeds)),3)
        self.assertEqual(speeds[-2:],[200,200])

    def test_site_selected_default_is_255_for_every_positive_output(self):
        self.assertEqual((self.cfg['motor_pwm_min'],self.cfg['motor_pwm_max']),(255,255))
        for power in (1.01,10,100,500,1050,2000):
            self.assertEqual(map_wind_turbine(dict(P=power),self.cfg).speed,255)
        for wind in (0.1,6,12,20):
            self.assertEqual(map_wind_turbine(dict(wind_speed_ms=wind),self.cfg).speed,255)

    def test_configurable_range_and_measured_wind(self):
        cfg={**self.cfg,'motor_pwm_min':100,'motor_pwm_max':160}
        self.assertEqual(map_wind_turbine(dict(P=1050),cfg).speed,160)
        self.assertEqual(map_wind_turbine(dict(wind_speed_ms=0),cfg).speed,0)
        self.assertEqual(map_wind_turbine(dict(wind_speed_ms=6),cfg).speed,130)
        self.assertEqual(map_wind_turbine(dict(wind_speed_ms=20),cfg).speed,160)

    def test_invalid_calibration_or_nonfinite_inputs_are_rejected(self):
        for change in ({'motor_pwm_min':0},{'motor_pwm_max':256},
                       {'motor_pwm_min':201,'motor_pwm_max':200},{'motor_pwm_min':True},
                       {'motor_deadband_w':-1},{'rated_wind_speed_ms':0}):
            with self.assertRaises(ValueError):
                map_wind_turbine(dict(P=500),{**self.cfg,**change})
        for record in (dict(P=float('nan')),dict(wind_speed_ms=float('inf'))):
            with self.assertRaises(ValueError):
                map_wind_turbine(record,self.cfg)
