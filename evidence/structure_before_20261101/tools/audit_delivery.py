"""Read source contracts and check a relocated Python/config copy without MATLAB."""
from pathlib import Path
from zipfile import ZipFile
import ast
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]


def main():
    report=dict(kind='STATIC_AND_PORTABLE_COPY_AUDIT',native_simulation_verified=False)
    for p in [*(ROOT/'python').glob('*.py'),*(ROOT/'tools').glob('*.py'),*(ROOT/'tests').glob('*.py')]:
        ast.parse(p.read_text(encoding='utf-8-sig'),filename=str(p))
    report['python_syntax']='passed'
    model=ROOT/'simulink/simulator_uncertainty.slx'
    contracts=[]
    with ZipFile(model) as z:
        for index,system in enumerate((4538,4556,4574,4592),1):
            text=z.read(f'simulink/systems/system_{system}.xml').decode('utf-8')
            for value in (f'E_init({index})',f'E_max({index})',f'100/(E_max({index})-E_min({index}))','-1/3600','Name="SOC_percent"'):
                assert value in text,(system,value)
            contracts.append(dict(node=f'DESD{index}',energy='Wh',power='W',soc='percent',system_xml=system))
    report['model_units']=contracts;report['model_sha256']=hashlib.sha256(model.read_bytes()).hexdigest()
    missing=[]
    project=ET.parse(ROOT/'labview/Day_ControlCenter.lvproj')
    for entry in project.iter('Item'):
        url=entry.get('URL')
        if url and not url.startswith('/') and not (ROOT/'labview'/url).exists():missing.append(url)
    report['labview_project_local_files_missing']=missing
    assert not missing
    assets=('ip-2D-final.png','ip-2D.png','blankBlock.png','greyBlock.png')
    report['labview_image_assets']={name:(ROOT/'labview'/name).is_file() for name in assets}
    assert all(report['labview_image_assets'].values())
    with tempfile.TemporaryDirectory(prefix='portable copy ',dir=ROOT/'runs') as temp:
        copy=Path(temp)
        for folder in ('python','tools','config','scenarios'):
            shutil.copytree(ROOT/folder,copy/folder)
        shutil.copy2(ROOT/'version.json',copy/'version.json')
        (copy/'logs').mkdir();(copy/'runs').mkdir()
        value=subprocess.run([sys.executable,'-B',str(copy/'tools/cli.py'),'doctor'],cwd=ROOT/'logs',capture_output=True,check=True)
        state=json.loads(value.stdout)
        assert state['project']==str(copy)
        report['relocated_path_with_spaces_and_different_cwd']='passed'
    (ROOT/'docs/static_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
