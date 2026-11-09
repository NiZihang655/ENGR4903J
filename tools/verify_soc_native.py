"""Current fixed-50% SOC acceptance. Legacy 20%/80% UI phases are retired."""
from pathlib import Path
import runpy

if __name__=='__main__':
    runpy.run_path(str(Path(__file__).with_name('verify_results_panel.py')),run_name='__main__')
