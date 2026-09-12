#!/usr/bin/env python3
"""Real H3 acceptance: text, keyframes, image+video references and editor handoff.

This runs the actual configured backend. It has no fixture mode and performs
no inference retries. Mode proofs are small; the text case uses balanced defaults.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hapa_media_node.h3.cli import Client
from hapa_media_node.h3.contract import H3Job
from hapa_media_node.h3.process import capture


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--base-url',default='http://127.0.0.1:8723')
    parser.add_argument('--resume-completed',action='store_true',help='Reuse only completed, matching, checksum-verified cases; never replay a failed or unknown submission')
    args=parser.parse_args()
    root=args.output_dir.expanduser().resolve()
    root.mkdir(parents=True,exist_ok=True)
    client=Client(args.base_url)
    results=[]
    active=None
    def emit(value):
        print(json.dumps(value),flush=True)
    def model_ready(partition):
        deadline=time.monotonic()+3600
        while time.monotonic()<deadline:
            health=client.request('GET','/doctor').json()
            if any(b.get('models',{}).get(partition) for b in health['backends']):return
            time.sleep(10)
        raise TimeoutError('Model preparation did not finish within the acceptance wait window')
    def generate(name,request):
        nonlocal active
        result_file=root/(name+'.result.json')
        path=root/(name+'.mp4')
        if result_file.exists():
            if not args.resume_completed:raise RuntimeError('Existing acceptance result; use --resume-completed after inspection')
            previous=json.loads(result_file.read_text())
            record=client.request('GET','/jobs/'+previous['job_id']).json()
            if record['status']!='succeeded' or record['request']!=request.resolved(record['request']['seed']).model_dump(mode='json'):
                raise RuntimeError('Existing case is not a successful matching request; inspect before retrying')
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=record['artifact']['sha256']:
                raise RuntimeError('Existing exported artifact does not match the completed case')
            results.append({'name':name,'job_id':record['job_id'],'artifact_id':record['artifact']['artifact_id'],'sha256':record['artifact']['sha256'],'path':str(path),'request':record['request']})
            emit({'case':name,'status':'reused-completed','job_id':record['job_id']})
            return record,path
        if (root/(name+'.submission.json')).exists():
            raise RuntimeError('An existing submission has no terminal result; inspect it instead of resubmitting')
        model_ready('ref2va' if request.mode=='reference' else 'fl2va')
        body=request.model_dump(mode='json')
        key=str(uuid.uuid4())
        record=client.request('POST','/jobs',json=body,headers={'Idempotency-Key':key}).json()
        active=record['job_id']
        (root/(name+'.submission.json')).write_text(json.dumps({'job_id':active,'idempotency_key':key,'request':body},indent=2))
        emit({'case':name,'job_id':active,'status':record['status']})
        previous=None;deadline=time.monotonic()+14430
        while record['status'] not in {'succeeded','failed','cancelled','interrupted'}:
            state=(record['status'],record['stage'])
            if state!=previous:emit({'case':name,'status':state[0],'stage':state[1]});previous=state
            if time.monotonic()>deadline:raise TimeoutError('Acceptance exceeded its job time budget')
            time.sleep(2)
            record=client.request('GET','/jobs/'+active).json()
            (root/(name+'.status.json')).write_text(json.dumps(record,indent=2))
        (root/(name+'.result.json')).write_text(json.dumps(record,indent=2))
        if record['status']!='succeeded':raise RuntimeError(json.dumps(record.get('error') or record))
        client.export(record['artifact'],path)
        results.append({'name':name,'job_id':active,'artifact_id':record['artifact']['artifact_id'],'sha256':record['artifact']['sha256'],'path':str(path),'request':record['request']})
        (root/'acceptance.json').write_text(json.dumps({'ok':len(results)==3,'evidence_kind':'real-model-inference','cases':results},indent=2))
        emit({'case':name,'status':'succeeded','artifact_id':record['artifact']['artifact_id']})
        active=None
        return record,path
    try:
        text,path=generate('text-balanced',H3Job(prompt='A cinematic, naturalistic shot of a woman walking slowly along a windy Puget Sound beach at sunset. The camera tracks beside her. Her coat and hair move in the breeze. Small waves wash onto dark pebbles. Warm sunset light reflects from the water. The sound is gentle surf and wind, with no music.',preset='balanced',seed=42))
        first,last=root/'start.png',root/'end.png'
        ffmpeg=shutil.which('ffmpeg')
        for image,index in ((first,0),(last,text['artifact']['frames']-1)):
            if not image.is_file():
                capture([ffmpeg,'-nostdin','-v','error','-i',str(path),'-vf',f'select=eq(n\\,{index})','-frames:v','1',str(image)],cwd=root)
                if not image.is_file():raise RuntimeError('Frame extraction returned no image')
        a,b=client.upload(first,'image'),client.upload(last,'image')
        generate('keyframes',H3Job(prompt='She turns toward the water while the wind moves her hair. The waves continue softly.',preset='quality',width=512,height=288,frames=39,steps=4,seed=43,first_frame=a,last_frame=b,parent_job_id=text['job_id']))
        v={'asset_id':text['artifact']['asset_id'],'kind':'video'}
        generate('references',H3Job(prompt='Preserve the woman from <Picture 1> and the gentle camera movement from <Video 1>. She walks along the beach in warm sunset light. Wind and surf remain audible.',preset='quality',width=512,height=288,frames=39,steps=4,seed=44,references=[a,v],parent_job_id=text['job_id']))
        handoff=client.request('GET','/jobs/'+text['job_id']+'/handoff').json()
        (root/'text-balanced.hapa-media.json').write_text(json.dumps(handoff,indent=2))
        emit({'ok':True,'cases':len(results),'report':str(root/'acceptance.json')})
    finally:
        if active:
            try:client.request('POST','/jobs/'+active+'/cancel')
            except Exception:pass
        client.http.close()


if __name__=='__main__':main()
