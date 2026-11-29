"""Prepare multiday inputs; edit scenario JSON to add or remove hourly events."""
import argparse
import json
import msvcrt
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'python'))
import multiday_inputs as inputs
from project_config import matlab_root
from scenario import strict_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', type=Path, help='scenario draft JSON')
    actions = parser.add_subparsers(dest='action', required=True)
    new = actions.add_parser('new')
    new.add_argument('days', type=int)
    new.add_argument('--template', action='store_true')
    resize = actions.add_parser('resize')
    resize.add_argument('days', type=int)
    resize.add_argument('--apply', action='store_true')
    for name in ('edit', 'inherit'):
        actions.add_parser(name).add_argument('scope', help='shared, D1, D2, ...')
    actions.add_parser('load').add_argument('session', type=Path)
    actions.add_parser('freeze')
    args = parser.parse_args()
    path = args.scene
    original = None if args.action == 'new' else path.read_bytes()
    scene = strict_json(original.decode('utf-8-sig')) if original is not None else None
    if scene is not None:
        inputs.validate(scene)
    if args.action == 'new':
        result = inputs.new_scene(args.days, args.template)
    elif args.action == 'resize':
        result = inputs.resize(scene, args.days, args.apply)
        if not args.apply:
            return result
    elif args.action == 'freeze':
        job = ROOT/'runs'/uuid.uuid4().hex
        inputs.freeze(scene, job)
        return {'inputs': str(job/'input_receipt.json')}
    elif args.action == 'inherit':
        result = inputs.set_profile(scene, args.scope, None)
    else:
        from service import LatestRunner
        runner = LatestRunner(matlab_root())
        try:
            if args.action == 'edit':
                return inputs.open_editor(scene, args.scope, runner)
            result = inputs.load_editor(scene, args.session, runner)
        finally:
            if runner.engine is not None:
                runner.engine.quit()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        # Serialize compare-and-replace between CLI writers. Windows releases
        # the byte-range lock on close, including process termination.
        with path.with_name(path.name+'.lock').open('a+b') as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            if original is None:
                tmp.rename(path)
            else:
                if path.read_bytes() != original:
                    raise ValueError('Draft changed during the operation; retry with the latest draft.')
                tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return {'scene':str(path),'days':result['days']}


if __name__ == '__main__':
    print(json.dumps(main(), ensure_ascii=False, indent=2))
