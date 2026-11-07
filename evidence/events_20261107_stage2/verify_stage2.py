from pathlib import Path
import sys,json,threading,hashlib
V=Path('weekly/v5_sandbox_preflight').resolve();sys.path.insert(0,str(V/'python'));sys.path.insert(0,str(V/'tests'))
from test_display_integration import DisplayIntegrationTests
from bridge import ScenarioServer,submit
from sandbox import export_commands
O=V/'evidence/events_20261107_stage2';p=DisplayIntegrationTests().plan()
(V/'config/display_feeder_example.json').write_text(json.dumps(p,ensure_ascii=False,indent=2),encoding='utf-8')
def forbidden(*args):raise AssertionError('Validation must not run MATLAB')
with ScenarioServer(('127.0.0.1',0),O/'validation_jobs',forbidden) as server:
 t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
 try:responses=list(submit(p,'validate',server.server_address[1]));assert responses[-1]['status']=='validated';(O/'tcp_validation.json').write_text(json.dumps(responses,ensure_ascii=False,indent=2),encoding='utf-8')
 finally:server.shutdown();t.join()
job=V/'runs/9654070f402b47db8524834f7dd64a66';export_commands(job,output_dir=O/'baseline_reexport')
assert (job/'commands.txt').read_bytes()==(O/'baseline_reexport/commands.txt').read_bytes()
files=['python/scenario.py','python/sandbox.py','python/event_plan.py','tests/test_display_integration.py']
(O/'modified_manifest.json').write_text(json.dumps([dict(path=n,sha256=hashlib.sha256((V/n).read_bytes()).hexdigest()) for n in files],indent=2))
print('TCP validate passed; historical real CSV reexport byte-identical')
