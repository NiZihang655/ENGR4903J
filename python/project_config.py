"""All environment choices live in config/environment.json; internal paths are relative."""
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
FINAL_STATEFLOW_JOB = "b5771b1e0bc6e0e0e1bb1c3c2cd8f507"
BUNDLED_EVENT_JOB = "d5_island_feedback_20261209_final"
BUNDLED_EVENT_INPUT = "native_hourly_9da582bd99"


def version():
    return json.loads((ROOT/'version.json').read_text(encoding='utf-8'))['version']


def settings():
    example = ROOT/'config/environment.example.json'
    value = json.loads(example.read_text(encoding='utf-8-sig'))
    configured = ROOT/'config/environment.json'
    if configured.is_file():
        value.update(json.loads(configured.read_text(encoding='utf-8-sig')))
    local=ROOT/'config/environment.local.json'
    if local.is_file():value.update(json.loads(local.read_text(encoding='utf-8-sig')))
    return value


def matlab_root():
    configured = settings().get('matlab_root')
    if configured:
        root = Path(configured).expanduser()
    else:
        exe = shutil.which('matlab')
        if not exe:
            raise FileNotFoundError('MATLAB not on PATH; set config/environment.json matlab_root')
        root = Path(exe).resolve().parents[1]
    if not (root/'extern/engines/python/dist').is_dir():
        raise FileNotFoundError(f'MATLAB Engine distribution missing: {root}')
    return root


def labview_exe():
    configured = settings().get('labview_exe')
    exe = Path(configured) if configured else Path(os.environ.get('ProgramFiles','C:/Program Files'))/'National Instruments/LabVIEW 2026/LabVIEW.exe'
    if not exe.is_file():
        raise FileNotFoundError('Set installed LabVIEW path in config/environment.json')
    return exe
