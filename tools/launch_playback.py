"""Bind a verified TXT to a disposable native player; never start hardware playback."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import sys
import uuid
from xml.sax.saxutils import escape

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from project_config import labview_exe


def bind_player(commands, job_id):
    import win32com.client.dynamic
    commands=Path(commands).resolve()
    commands.relative_to(ROOT)
    if not commands.is_file():raise FileNotFoundError(commands)
    folder=ROOT/'runs/playback'/uuid.uuid4().hex
    shutil.copytree(ROOT/'labview',folder)
    player=folder/('Command_Player_'+folder.name[:10]+'.vi')
    (folder/'Controller.vi').rename(player)
    # LabVIEW resolves loaded VIs by name within an application instance.
    # A folder copy alone still resolves dynamic panel names to the running UI.
    panel_names=('Day_Control_Panel.vi','timeline_config.vi','topology_config.vi',
                 'translation_control_panel.vi','monitoring_center.vi',
                 'raspberry_pi_control_panel.vi','system_config.vi')
    renamed={name:Path(name).stem+'_'+folder.name[:10]+'.vi' for name in panel_names}
    for old,new in renamed.items():(folder/old).rename(folder/new)
    app=win32com.client.dynamic.Dispatch('LabVIEW.Application')
    app._FlagAsMethod('GetVIReference','BringToFront')
    vi=app.GetVIReference(str(player),'',False,0)
    vi._FlagAsMethod('ExportVIStringsUTF8','ImportVIStrings','SaveInstrument','SetControlValue','Run','Abort','GetControlValue')
    assert Path(vi.Path).resolve()==player.resolve(),vi.Path
    assert vi.ExecState==1,'Player must be stopped before binding a file.'
    before=folder/'strings_before.txt';patched=folder/'strings_bound.txt';after=folder/'strings_after.txt'
    vi.ExportVIStringsUTF8(str(before),False,str(folder/'export.log'),True,True)
    components=(commands.drive.rstrip(':'),*commands.parts[1:])
    xml_path=escape('<SEP>'.join(components)).replace('&lt;SEP&gt;','<SEP>')
    text=before.read_text(encoding='utf-8-sig')
    for old,new in renamed.items():
        tokens=[f'<STRING>{old}</STRING>',f'<STEXT>{old}</STEXT>']
        if sum(text.count(t) for t in tokens)!=1:raise RuntimeError(f'Unexpected dynamic panel layout: {old}')
        for tag in ('STRING','STEXT'):text=text.replace(f'<{tag}>{old}</{tag}>',f'<{tag}>{new}</{tag}>')
    count=0
    def bind(match):
        nonlocal count
        block=match.group(0)
        block,n=re.subn(r'<PATH type="absolute">.*?</PATH>',
                        lambda _:f'<PATH type="absolute">{xml_path}</PATH>',block,flags=re.S)
        count+=n
        return block
    text=re.sub(r'<CONTROL\b[^>]*type="Path Constant" name="file \(use dialog\)"[^>]*>.*?</CONTROL>',bind,text,flags=re.S)
    if count!=2:raise RuntimeError(f'Unexpected player path layout: {count}; no VI saved.')
    patched.write_text(text,encoding='utf-8')
    vi.ImportVIStrings(str(patched),False,str(folder/'import.log'))
    vi.SetControlValue('5-Day Rainstorm-to-Flood',False)
    vi.SetControlValue('Tab Control',1)  # Day Simulation after removal of Global System.
    vi.SaveInstrument(str(player),False,False)
    vi.ExportVIStringsUTF8(str(after),False,str(folder/'verify.log'),True,True)
    assert after.read_text(encoding='utf-8-sig').count(f'<PATH type="absolute">{xml_path}</PATH>')==2
    report=dict(job_id=job_id,commands_file=str(commands),command_sha256=hashlib.sha256(commands.read_bytes()).hexdigest(),
                player=str(player),bound_paths=count,dynamic_panels=renamed,
                started=False,hardware_sent=False)
    (folder/'binding.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    vi.FPWinOpen=True
    app.BringToFront()
    return app,vi,report


def main():
    import argparse
    from preflight import integrity,read_commands
    parser=argparse.ArgumentParser();parser.add_argument('--seconds',choices=['60','600'],default='600');args=parser.parse_args()
    integrity()
    commands=ROOT/'playback'/str(int(args.seconds)*1000)/'commands.txt'
    if not read_commands(commands):raise ValueError('Empty commands rejected')
    app,vi,report=bind_player(commands,'07adfccd6d3045d99c0df919205a7ca3')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    print('BOUND ONLY. No Run or UDP. Read docs/现场手册.md before hardware operation.')
if __name__=='__main__':main()
