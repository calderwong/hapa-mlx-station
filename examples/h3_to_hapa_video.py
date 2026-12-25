"""Consume an H3 artifact through Hapa Video's existing command spine.

The receiver uses its deterministic FFmpeg assembly backend. This proves local
artifact consumption; it is not Mugen inference or a claim about other editors.
Run once per fresh output directory. No H3 generation or inference retries occur.
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import shutil
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hapa_media_node.h3.cli import Client
from hapa_media_node.h3.process import capture
from hapa_media_node.h3.service import digest_file, probe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--job-id', required=True, type=uuid.UUID)
    parser.add_argument('--hapa-video-root', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--base-url', default='http://127.0.0.1:8723')
    args = parser.parse_args()
    receiver = args.hapa_video_root.expanduser().resolve(strict=True)
    if not (receiver/'python/hapa_video_node/router.py').is_file():
        raise ValueError('Hapa Video command spine was not found at the supplied root')
    sys.path.insert(0, str(receiver/'python'))
    from hapa_video_node.config import load_settings
    from hapa_video_node.persistence import VideoStore
    from hapa_video_node.router import VideoRouter
    from hapa_video_node.worker import TaskWorker
    root = args.output.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=False)
    client = Client(args.base_url)
    try:
        handoff = client.request('GET', f'/jobs/{args.job_id}/handoff').json()
        artifact = handoff['artifact']
        if not artifact['audio']:
            raise ValueError('This assembly example uses the generated clip soundtrack')
        clips = root/'clips'
        clips.mkdir()
        video = clips/(artifact['asset_id']+'.mp4')
        client.export(artifact, video)
        (root/'source.hapa-media.json').write_text(json.dumps(handoff, indent=2))
    finally:
        client.http.close()
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        raise RuntimeError('FFmpeg and ffprobe are required for actual assembly')
    audio = root/'source.wav'
    capture([ffmpeg, '-nostdin', '-v', 'error', '-i', str(video), '-vn', '-c:a', 'pcm_s16le', str(audio)], cwd=root)
    settings = replace(load_settings(receiver), storage_dir=root/'receiver', artifact_dir=root/'receiver/artifacts',
                       db_path=root/'receiver/jobs.sqlite3', runtime_file=root/'receiver/runtime.json',
                       token_file=root/'receiver/unused-token', mugen_bin=None, automv_bin=None,
                       drama_url=None, drama_token=None, cymatica_dir=None, ffmpeg_bin=ffmpeg, ffprobe_bin=ffprobe)
    settings.ensure_dirs()
    store = VideoStore(settings.db_path)
    command = {'api_version':'v1', 'command_id':str(uuid.uuid4()), 'actor':'graph:hapa-media-h3',
               'kind':'generate.music_video', 'mode':'compose',
               'payload':{'audio_path':str(audio), 'clips_folder':str(clips), 'backend':'stub',
                          'mint_card':False, 'target_duration_seconds':artifact['frames']/artifact['fps'],
                          'output_name':'h3-assembled.mp4'},
               'provenance':{'source_artifact':artifact, 'operation':'deterministic-video-assembly'}, 'options':{}}
    accepted = VideoRouter(settings, store).dispatch(command)
    # Exactly one claim in an isolated receiver store; no daemon thread or retries.
    TaskWorker(settings, store).process_once()
    task = store.get_task(accepted['task_id'])
    (root/'receiver-task.json').write_text(json.dumps(task, indent=2))
    if task['status'] != 'succeeded':
        raise RuntimeError(task.get('error') or 'Receiver did not complete')
    output = Path(task['result']['output_path'])
    metadata = probe(output)  # Reject the receiver's non-video fallback sentinel.
    capture([ffmpeg, '-nostdin', '-v', 'error', '-xerror', '-i', str(output), '-f', 'null', '-'], cwd=root)
    receipt = {'ok':True, 'evidence_kind':'real-h3-to-deterministic-assembly', 'receiver':'hapa-video',
               'receiver_backend':'stub (FFmpeg assembly verified)', 'source_artifact_id':artifact['asset_id'],
               'source_sha256':artifact['sha256'], 'task_id':accepted['task_id'],
               'output':str(output), 'sha256':digest_file(output), 'probe':metadata}
    (root/'receipt.json').write_text(json.dumps(receipt, indent=2))
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
