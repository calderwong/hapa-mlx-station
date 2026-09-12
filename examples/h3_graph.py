"""An agent/graph consumer using the exact CLI client and canonical job model.

Run with the station Python environment. Downloads a checksum-verified clip into
an editor-owned package and writes a portable, frame-based composition manifest.
No bearer authority is exported into the package.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hapa_media_node.h3.cli import Client
from hapa_media_node.h3.contract import H3Job


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--job-id',required=True,type=uuid.UUID)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--base-url',default='http://127.0.0.1:8723')
    args=parser.parse_args()
    client=Client(args.base_url)
    try:
        handoff=client.request('GET',f'/jobs/{args.job_id}/handoff').json()
        artifact=handoff['artifact']
        target=args.output.expanduser().resolve()
        target.mkdir(parents=True,exist_ok=True)
        filename=artifact['asset_id']+'.mp4'
        client.export(artifact,target/filename)
        composition={
            'contract_version':'hapa.media.composition.v1',
            'fps':artifact['fps'],'width':artifact['width'],'height':artifact['height'],
            'duration_in_frames':artifact['frames'],
            'clips':[{'src':filename,'start_frame':0,'duration_in_frames':artifact['frames'],
                      'artifact_id':artifact['asset_id'],'sha256':artifact['sha256']}],
            'source_artifact':artifact,
        }
        manifest=target/'composition.hapa.json'
        with manifest.open('x') as output:json.dump(composition,output,indent=2)
        print(json.dumps({'ok':True,'manifest':str(manifest),'artifact_id':artifact['asset_id']}))
    finally:client.http.close()


if __name__=='__main__':main()
