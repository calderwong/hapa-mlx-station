#!/usr/bin/env python3
"""Sequential, resumable real H3 benchmark through the canonical local API.

One acknowledged job at a time; no inference retries or backend configuration
changes. A pre-dispatch intent makes ambiguous submissions fail closed. Resume
only observes an acknowledged job or verifies an already completed artifact.
"""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hapa_media_node.h3.cli import Client
from hapa_media_node.h3.contract import H3Job

TERMINAL = {'succeeded', 'failed', 'cancelled', 'interrupted'}


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    os.replace(temporary, path)


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def resolved_request(case, inputs, completed):
    body = dict(case['request'])
    for field in ('first_frame', 'last_frame'):
        if field in case:
            body[field] = inputs[case[field]]['input']
    body['references'] = [inputs[key]['input'] for key in case.get('references', [])]
    if case.get('reference_job'):
        parent = completed[case['reference_job']]
        body['references'].append({'asset_id': parent['artifact']['asset_id'], 'kind': 'video'})
        body['parent_job_id'] = parent['job_id']
    request = H3Job.model_validate(body)
    if request.seed is None:
        raise ValueError('Benchmark seeds must be explicit')
    return request.resolved(request.seed).model_dump(mode='json')


def seconds_between(start, end):
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()


def main():
    if os.environ.get('HAPA_H3_ROLE') == 'backend':
        raise RuntimeError('A backend cannot enter the benchmark orchestrator')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--base-url', default='http://127.0.0.1:8723')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--through', help='Stop after this named case, for bounded adaptive passes')
    parser.add_argument('--job-timeout', type=float, default=14430)
    args = parser.parse_args()
    root = args.output_dir.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(args.manifest.read_text())
    cases = manifest['cases']
    names = [c['name'] for c in cases]
    if len(names) != len(set(names)) or len(names) > 24:
        raise ValueError('Benchmark requires unique case names and at most 24 jobs')
    if args.through and args.through not in names:
        raise ValueError('Unknown --through case')
    for name in names:
        if not name or any(ch not in 'abcdefghijklmnopqrstuvwxyz0123456789-_' for ch in name):
            raise ValueError('Unsafe case name')
    frozen = root / 'manifest.json'
    if frozen.exists():
        if not args.resume or json.loads(frozen.read_text()) != manifest:
            raise RuntimeError('Existing run requires --resume and the identical manifest')
    else:
        write_json(frozen, manifest)
    client = Client(args.base_url)
    active = None
    def emit(**value):
        print(json.dumps(value), flush=True)
    def stop(signum, frame):
        raise KeyboardInterrupt(f'signal {signum}')
    signal.signal(signal.SIGTERM, stop)
    inputs, completed, summary = {}, {}, []
    try:
        doctor = client.request('GET', '/doctor').json()
        if not doctor['ok']:
            raise RuntimeError('Doctor is not ready')
        write_json(root / 'doctor-start.json', doctor)
        for key, source in manifest['inputs'].items():
            path = Path(source['path']).expanduser().resolve(strict=True)
            if digest(path) != source['sha256']:
                raise RuntimeError('Source image changed: ' + key)
            inputs[key] = {'source': source, 'input': client.upload(path, source['kind'])}
        write_json(root / 'inputs.json', inputs)
        for index, case in enumerate(cases):
            name = case['name']
            request = resolved_request(case, inputs, completed)
            submission = root / (name + '.submission.json')
            intent = root / (name + '.intent.json')
            if submission.exists():
                acknowledged = json.loads(submission.read_text())
                record = client.request('GET', '/jobs/' + acknowledged['job_id']).json()
                if record['request'] != request:
                    raise RuntimeError('Acknowledged case request changed')
            else:
                if intent.exists():
                    raise RuntimeError('Unacknowledged submission intent: inspect server before any retry')
                jobs = client.request('GET', '/jobs?limit=100').json()['jobs']
                if any(j['status'] not in TERMINAL for j in jobs):
                    raise RuntimeError('Another job is active; stop before starting a benchmark case')
                if not client.request('GET', '/doctor').json()['ok']:
                    raise RuntimeError('Backend became unavailable')
                key = manifest['run_id'] + ':' + name
                write_json(intent, {'request': request, 'idempotency_key': key, 'created_at': datetime.now().astimezone().isoformat()})
                record = client.request('POST', '/jobs', json=request, headers={'Idempotency-Key': key}).json()
                write_json(submission, {'job_id': record['job_id'], 'request': request, 'idempotency_key': key})
            active = record['job_id']
            emit(case=name, index=index+1, total=len(cases), job_id=active, status=record['status'])
            deadline = time.monotonic() + args.job_timeout
            last_log = None
            next_report = 0
            while record['status'] not in TERMINAL:
                if time.monotonic() > deadline:
                    raise TimeoutError('Benchmark job exceeded its bounded observation time')
                if time.monotonic() >= next_report:
                    log = client.request('GET', '/jobs/' + active + '/log').text
                    (root / (name + '.log.txt')).write_text(log)
                    tail = log.splitlines()[-3:]
                    if tail != last_log:
                        emit(case=name, status=record['status'], stage=record['stage'], tail=tail)
                        last_log = tail
                    next_report = time.monotonic() + 30
                write_json(root / (name + '.status.json'), record)
                time.sleep(3)
                record = client.request('GET', '/jobs/' + active).json()
            write_json(root / (name + '.result.json'), record)
            (root / (name + '.log.txt')).write_text(client.request('GET', '/jobs/' + active + '/log').text)
            if record['status'] != 'succeeded':
                raise RuntimeError(f'Case {name} ended {record["status"]}: {record.get("error")}')
            video = root / (name + '.mp4')
            if video.exists():
                if digest(video) != record['artifact']['sha256']:
                    raise RuntimeError('Existing export checksum mismatch')
            else:
                client.export(record['artifact'], video)
            completed[name] = record
            active = None
            runtime = seconds_between(record['started_at'], record['finished_at'])
            duration = request['frames'] / request['fps']
            summary.append({'name': name, 'job_id': record['job_id'], 'request': request, 'execution': record.get('execution', {}),
                'artifact_id': record['artifact']['artifact_id'], 'sha256': record['artifact']['sha256'],
                'runtime_seconds': runtime, 'queue_seconds': seconds_between(record['created_at'], record['started_at']),
                'video_seconds': duration, 'seconds_per_video_second': runtime / duration,
                'bytes': record['artifact']['bytes'], 'file': video.name, 'load_average_after': os.getloadavg()})
            write_json(root / 'results.json', {'run_id': manifest['run_id'], 'evidence_kind': 'real-model-inference',
                'completed': len(summary), 'planned': len(cases), 'cases': summary})
            emit(case=name, status='succeeded', runtime_seconds=round(runtime, 2), video_seconds=round(duration, 3))
            if args.through == name:
                break
        write_json(root / 'doctor-end.json', client.request('GET', '/doctor').json())
    finally:
        if active:
            try:
                client.request('POST', '/jobs/' + active + '/cancel')
                for _ in range(20):
                    if client.request('GET', '/jobs/' + active).json()['status'] in TERMINAL:
                        break
                    time.sleep(1)
                else:
                    emit(cleanup='cancellation not yet terminal; inspect service', job_id=active)
            except Exception as error:
                emit(cleanup='inspect acknowledged job', job_id=active, error=str(error))
        client.http.close()


if __name__ == '__main__':
    main()
