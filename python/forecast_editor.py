"""Manage editable forecasts and immutable snapshots for native day jobs."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import uuid

from scenario import ScenarioError, write_json
from project_config import settings

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'runtime' / 'forecast_editor'
SELECTED = FOLDER / 'selected.json'
EDITOR = FOLDER / 'editor.mat'
BASELINE = FOLDER / 'baseline.mat'
SNAPSHOTS = FOLDER / 'snapshots'


def selected_digest():
    if not SELECTED.exists():
        return None
    return json.loads(SELECTED.read_text(encoding='utf-8'))['sha256']


def snapshot(digest):
    path = SNAPSHOTS / (digest + '.mat')
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ScenarioError('Selected forecast is missing or has changed. Load the profile again.')
    return path


def edit(runner, progress):
    runner._ensure_engine(progress)
    FOLDER.mkdir(parents=True, exist_ok=True)
    if not EDITOR.exists():
        source = snapshot(selected_digest()) if selected_digest() else Path(
            settings().get('model_source') or ROOT / 'simulink') / 'Output' / 'forecasted_data_1h.mat'
        shutil.copyfile(source, BASELINE)
        runner.engine.forecast_editor_data('export', str(BASELINE), str(EDITOR), '', nargout=0)
    matlab = runner.matlab_root / 'bin' / 'matlab.exe'
    file_arg = str(EDITOR).replace("'", "''")
    command = "signalEditor(DataSource='" + file_arg + "');"
    subprocess.Popen([str(matlab), '-desktop', '-r', command], cwd=FOLDER,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {'status': 'profile_editor_opening', 'terminal': True, 'simulation_executed': False,
            'detail': 'Edit and save in Signal Editor, then submit load_profile.', 'editor_file': str(EDITOR)}


def load(runner, progress):
    if not EDITOR.is_file() or not BASELINE.is_file():
        raise ScenarioError('Open the profile editor first.')
    runner._ensure_engine(progress)
    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    temporary = SNAPSHOTS / (uuid.uuid4().hex + '.mat')
    try:
        runner.engine.forecast_editor_data('import', str(EDITOR), str(temporary), str(BASELINE), nargout=0)
        # MATLAB v5 files include a creation timestamp in the descriptive header.
        # Normalize only that text so identical inputs have a stable identity.
        with temporary.open('r+b') as stream:
            header = stream.read(128)
            if len(header) != 128 or not header.startswith(b'MATLAB 5.0 MAT-file'):
                raise ValueError('Expected a MATLAB v5 forecast file')
            stream.seek(0)
            stream.write(b'MATLAB 5.0 MAT-file, ENGR4903 forecast'.ljust(116, b' '))
        digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
        destination = SNAPSHOTS / (digest + '.mat')
        if destination.exists():
            temporary.unlink()
        else:
            temporary.replace(destination)
        write_json(SELECTED, {'sha256': digest})
    finally:
        if temporary.exists():
            temporary.unlink()
    return {'status': 'profile_loaded', 'terminal': True, 'simulation_executed': False,
            'forecast_sha256': digest, 'detail': 'The saved profile will be used for the next day simulation.'}


def use_default():
    FOLDER.mkdir(parents=True, exist_ok=True)
    if SELECTED.exists():
        SELECTED.unlink()
    return {'status': 'profile_default', 'terminal': True, 'simulation_executed': False,
            'detail': 'The default forecast will be used for the next day simulation.'}
