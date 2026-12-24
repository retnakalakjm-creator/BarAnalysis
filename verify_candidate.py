"""Offline, isolated root-suite verification. Run with --help for options."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parent

def verify_manifest():
    m = json.loads((ROOT / 'PACKAGE_MANIFEST.json').read_text(encoding='utf-8'))
    for name, entry in m['files'].items():
        p = ROOT / name
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != entry['sha256']:
            raise SystemExit('Missing or changed package file: ' + name)
    return m

def backup(source, dest):
    source = Path(source).resolve(strict=True)
    with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as src:
        with sqlite3.connect(dest) as dst:
            src.backup(dst)

def worker(module):
    # Block network access before importing application or tests.
    import socket
    def blocked(*args, **kwargs):
        raise RuntimeError('Network disabled for offline verification')
    socket.socket.connect = blocked
    socket.socket.connect_ex = blocked
    socket.create_connection = blocked
    suite = unittest.defaultTestLoader.loadTestsFromName(module)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print('SV_RESULT=' + json.dumps(dict(run=result.testsRun, failures=len(result.failures),
          errors=len(result.errors), skipped=len(result.skipped),
          unexpected_successes=len(result.unexpectedSuccesses))), flush=True)
    return 0 if result.wasSuccessful() else 1

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--check', action='store_true', help='verify package hashes only')
    ap.add_argument('--sbin-db', help='optional retained SBIN test database; copied using SQLite backup')
    ap.add_argument('--review-dir', help='optional retained six-story review folder, copied locally')
    ap.add_argument('--output', default='SV05B2_Results', help='new results directory')
    ap.add_argument('--worker', help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.worker:
        return worker(args.worker)
    manifest = verify_manifest()
    print('Package hashes verified:', len(manifest['files']), flush=True)
    if args.check:
        return 0
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=False)
    results = []
    with tempfile.TemporaryDirectory(prefix='bar_sv05b2_') as tmp:
        work = Path(tmp) / 'candidate'
        shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '.git'))
        env = os.environ.copy()
        for key in list(env):
            if key.endswith(('_API_KEY', '_TOKEN', '_SECRET')) or key in ('VSA_DB','G3_TEST_DB','G3_TEST_REVIEW_DIR'):
                env.pop(key, None)
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        if args.sbin_db:
            db = Path(tmp) / 'sbin.sqlite'
            backup(args.sbin_db, db)
            env['VSA_DB'] = str(db)
        if args.review_dir:
            review = Path(tmp) / 'review'
            shutil.copytree(Path(args.review_dir).resolve(strict=True), review)
            env['G3_TEST_REVIEW_DIR'] = str(review)
            db = review / 'application_working_copy.sqlite'
            if db.is_file():
                env['G3_TEST_DB'] = str(db)
        modules = sorted(p.stem for p in work.glob('test_*.py'))
        for module in modules:
            print('Running', module, flush=True)
            started = time.monotonic()
            proc = subprocess.run([sys.executable, str(work / 'verify_candidate.py'), '--worker', module],
                                  cwd=work, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, errors='replace')
            (out / (module + '.log')).write_text(proc.stdout, encoding='utf-8')
            stats = {}
            for line in proc.stdout.splitlines():
                if line.startswith('SV_RESULT='):
                    stats = json.loads(line[len('SV_RESULT='):])
            results.append(dict(module=module, exit_code=proc.returncode,
                                seconds=round(time.monotonic()-started, 2), **stats))
    summary = dict(reference_commit=manifest['reference_commit'],
                   candidate_app_sha256=manifest['files']['app.py']['sha256'],
                   scope='retained candidate root test modules; offline; not pinned GitHub revision',
                   optional_sbin=bool(args.sbin_db), optional_review=bool(args.review_dir),
                   totals={k:sum(r.get(k,0) for r in results) for k in
                           ('run','failures','errors','skipped','unexpected_successes')},
                   modules=results)
    (out / 'summary.json').write_text(json.dumps(summary, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(summary['totals'], indent=2))
    print('Results:', out)
    return int(any(r['exit_code'] != 0 or 'run' not in r for r in results))

if __name__ == '__main__':
    sys.exit(main())
