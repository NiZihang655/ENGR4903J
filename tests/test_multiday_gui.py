import unittest
from unittest.mock import patch

import numpy as np
from multiday_gui import forecast_pair, summary


class WorkbenchTests(unittest.TestCase):
    def test_hospital_plot_reads_each_selected_snapshot(self):
        matrices={"shared":np.arange(96).reshape(4,24),"D3":np.arange(96).reshape(4,24)+10}
        with patch("multiday_gui.inputs.source",side_effect=lambda scene,scope:scope), \
             patch("multiday_gui.loadmat",side_effect=lambda path:{"Load_profile":matrices[path]}):
            pair=forecast_pair({},"D3","Hospital")
        np.testing.assert_array_equal(pair["shared"],np.arange(24,48))
        np.testing.assert_array_equal(pair["D3"],np.arange(34,58))

    def test_event_description_preserves_boolean_and_signed_power(self):
        self.assertIn("Off",summary(["D3 07:00","load","Hospital","eligible","false"]))
        self.assertIn("-400",summary(["D3 07:00","storage","DESD3","power_w","-400"]))
