from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError

from hapa_media_node.config import Settings
from hapa_media_node.h3.api import install_routes
from hapa_media_node.h3.backends import BackendRegistry, GenerationContext, VpipeBackend
from hapa_media_node.h3.cli import build_parser, job_from_args
from hapa_media_node.h3.contract import H3Job
from hapa_media_node.h3.process import Cancelled, child_environment, run_owned
from hapa_media_node.h3.service import H3Service, ServiceError
from h3_fixtures import FixtureBackend


def settings(root):
    return Settings("v1", "fixture-node", "127.0.0.1", 18723, "fixture-secret", False,
                    root / "token", root, root / "assets.sqlite", root / "artifacts", "unused")


class ContractTests(unittest.TestCase):
    def test_doctor_reports_missing_or_damaged_installation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'not-created' / 'vpipe'
            backend = VpipeBackend(root, root/'missing')
            report = backend.doctor()
            self.assertFalse(report['ok'])
            self.assertEqual(report['models'], {'fl2va': False, 'ref2va': False})
            self.assertGreater(report['free_disk_bytes'], 0)
            root.mkdir(parents=True)
            for receipt in ('[]', '{"fl2va":null}', '{"fl2va":{"verified":true,"files":[{}]}}'):
                (root/'hapa-models.json').write_text(receipt)
                self.assertFalse(backend.doctor()['ok'])
                self.assertIsNone(backend.describe(H3Job(prompt='walk'))['model_revision'])

    def test_defaults_and_resolution(self):
        job = H3Job(prompt="walk").resolved(42)
        self.assertEqual((job.width, job.height, job.frames, job.steps, job.seed), (960, 544, 124, 8, 42))
        self.assertEqual(H3Job.model_validate_json(job.model_dump_json()), job)

    def test_rejects_lossy_or_ambiguous_requests(self):
        asset = {"asset_id": str(uuid.uuid4()), "kind": "image"}
        for bad in ({"prompt": " "}, {"frames": 120}, {"width": 961}, {"backend": "../bin/sh"},
                    {"extra": "ignored"}, {"seed": True}, {"first_frame": asset, "references": [asset]},
                    {"references": [dict(asset, kind="audio")]}, {"first_frame": dict(asset, kind="video")},
                    {"references": [asset] * 10}):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                H3Job.model_validate({"prompt": "walk"} | bad)

    def test_pipeline_ports_and_prompt_are_data(self):
        backend = VpipeBackend(Path('/unused'), Path('/unused/vpipe'), 'pinned')
        asset = {"asset_id": str(uuid.uuid4()), "kind": "image"}
        video = {"asset_id": str(uuid.uuid4()), "kind": "video"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            context = GenerationContext(root, root/'output.mp4', {asset['asset_id']:root/'start.png',video['asset_id']:root/'motion.mp4'},threading.Event(),lambda _:None,lambda _:None)
            for extra in ({}, {"audio":False}, {"first_frame":asset,"last_frame":asset}, {"last_frame":asset}, {"references":[asset,video]}):
                job=H3Job(prompt='$(touch /tmp/never) `uname` "literal"',**extra).resolved(5)
                graph=backend.pipeline(job,context)
                stages={s['id']:s for s in graph['stages']}
                self.assertEqual(stages['prompt']['config']['text'],job.prompt)
                self.assertEqual(len(stages['generate']['iports']),10)
                self.assertEqual(len(stages['save']['iports']),2 if job.audio else 1)
                self.assertEqual('decode-audio' in stages,job.audio)
                if job.mode=='reference':
                    self.assertEqual(stages['generate']['iports'][7],{'src':'conditioning','oport':1})
                    self.assertEqual(stages['conditioning']['config']['frames'],job.frames)
                    self.assertEqual(len(stages['conditioning']['config']['references']),2)
                elif job.last_frame:
                    self.assertEqual(stages['generate']['iports'][6]['src'],'last-latent')

    def test_cli_builds_same_contract(self):
        args=build_parser().parse_args(['generate','--prompt','walk','--preset','quality','--seed','17'])
        self.assertEqual(H3Job.model_validate(job_from_args(args,None)),H3Job(prompt='walk',preset='quality',seed=17))


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='hapa-h3-test-')
        self.root = Path(self.temp.name)
        self.service = H3Service(settings(self.root), BackendRegistry([FixtureBackend()]))
        self.service.start()

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def submit(self, **kwargs):
        return self.service.submit(H3Job(prompt='fixture',backend='fixture',preset='draft',**kwargs))

    def test_doctor_requires_live_worker(self):
        self.assertTrue(self.service.doctor()['worker_ready'])
        self.service.close()
        self.assertFalse(self.service.doctor()['worker_ready'])
        self.assertFalse(self.service.doctor()['ok'])

    def wait(self,ident):
        end=time.monotonic()+20
        while time.monotonic()<end:
            job=self.service.get(ident)
            if job['status'] in {'succeeded','failed','cancelled','interrupted'}: return job
            time.sleep(.03)
        self.fail('Job did not terminate')

    def test_real_container_artifact_and_lineage(self):
        job=self.wait(self.submit()['job_id'])
        self.assertEqual(job['status'],'succeeded',job)
        artifact=job['artifact']
        self.assertEqual((artifact['frames'],artifact['fps']),(39,24))
        self.assertTrue(artifact['audio'])
        self.assertEqual(artifact['request'],job['request'])
        self.assertEqual(artifact['execution']['evidence_kind'],'fixture')
        self.assertFalse(self.service.doctor()['generation_verified'])
        path,record=self.service.asset_path(artifact['asset_id'])
        self.assertTrue(path.is_file())
        self.assertEqual(record['metadata']['sha256'],artifact['sha256'])
        chained=self.wait(self.submit(references=[{'asset_id':artifact['asset_id'],'kind':'video'}], parent_job_id=job['job_id'])['job_id'])
        self.assertEqual(chained['status'],'succeeded',chained)
        self.assertEqual(chained['artifact']['lineage']['inputs'][0]['sha256'],artifact['sha256'])

    def test_idempotent_concurrent_submission_and_conflict(self):
        job=H3Job(prompt='wait',backend='fixture',preset='draft')
        results=[]
        threads=[threading.Thread(target=lambda: results.append(self.service.submit(job,'one'))) for _ in range(6)]
        for thread in threads: thread.start()
        for thread in threads: thread.join(5)
        self.assertEqual(len(results),6)
        self.assertEqual(len({j['job_id'] for j in results}),1)
        self.assertEqual(len({j['request']['seed'] for j in results}),1)
        with self.assertRaises(ServiceError) as error:
            self.service.submit(H3Job(prompt='different',backend='fixture'),'one')
        self.assertEqual(error.exception.status,409)
        self.service.cancel(results[0]['job_id'])

    def test_cancellation_queued_and_running(self):
        running=self.service.submit(H3Job(prompt='wait',backend='fixture'))
        end=time.monotonic()+5
        while self.service.get(running['job_id'])['status']=='queued' and time.monotonic()<end: time.sleep(.02)
        queued=self.submit()
        self.assertEqual(self.service.cancel(queued['job_id'])['status'],'cancelled')
        self.service.cancel(running['job_id'])
        self.assertEqual(self.wait(running['job_id'])['status'],'cancelled')
        self.assertIsNone(self.service.get(running['job_id'])['artifact'])

    def test_missing_or_failed_output_is_never_success(self):
        for prompt in ('fail','missing'):
            job=self.service.submit(H3Job(prompt=prompt,backend='fixture',preset='draft'))
            result=self.wait(job['job_id'])
            self.assertEqual(result['status'],'failed')
            self.assertIsNone(result['artifact'])

    def test_import_snapshot_dedup_and_tamper(self):
        image=self.root/'input.png';Image.new('RGB',(128,128),'red').save(image)
        asset=self.service.import_file(image,'image')
        self.assertEqual(asset['asset_id'],self.service.import_file(image,'image')['asset_id'])
        image.write_bytes(b'changed-source')
        body=H3Job(prompt='wait',backend='fixture',first_frame={k:asset[k] for k in ('asset_id','kind')})
        self.service.validate_inputs(body)
        path,_=self.service.asset_path(asset['asset_id']);path.chmod(0o600);path.write_bytes(b'changed-store')
        with self.assertRaises(ServiceError) as error:self.service.validate_inputs(body)
        self.assertEqual(error.exception.code,'input_changed')

    def test_one_worker_owns_store(self):
        other=H3Service(settings(self.root),BackendRegistry([FixtureBackend()]))
        with self.assertRaises(RuntimeError):other.start()
        other.close()

    def test_shutdown_cannot_claim_new_work(self):
        self.service.close()
        record=self.submit()
        self.assertIsNone(self.service.claim())
        self.assertEqual(self.service.get(record['job_id'])['status'],'queued')

    def test_dry_run_and_unavailable_backend_create_no_jobs(self):
        result=self.service.submit(H3Job(prompt='walk',backend='fixture'),dry_run=True)
        self.assertTrue(result['dry_run'])
        self.assertEqual(self.service.list()['total'],0)
        with self.assertRaises(ServiceError):self.service.submit(H3Job(prompt='walk',backend='missing'))
        self.assertEqual(self.service.list()['total'],0)

    def test_restart_interrupts_inflight_without_replay(self):
        self.service.close()
        record=self.service.submit(H3Job(prompt='wait',backend='fixture'))
        with self.service.connect() as db:
            db.execute("UPDATE jobs SET status='running',stage='generating' WHERE id=?",(record['job_id'],))
        self.service=H3Service(settings(self.root),BackendRegistry([FixtureBackend()]))
        self.service.start()
        result=self.service.get(record['job_id'])
        self.assertEqual(result['status'],'interrupted')
        self.assertEqual(result['error']['code'],'service_restarted')


class APITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='hapa-h3-api-')
        self.service=H3Service(settings(Path(self.temp.name)),BackendRegistry([FixtureBackend()]))
        self.app=FastAPI();self.app.state.h3=self.service;install_routes(self.app)
        self.client=TestClient(self.app,base_url='http://127.0.0.1:18723',client=('127.0.0.1',23456))
        self.auth={'Authorization':'Bearer fixture-secret'}
        self.browser={'Origin':'http://127.0.0.1:18723','Sec-Fetch-Site':'same-origin','X-Hapa-Intent':'first-party-ui'}

    def tearDown(self):
        self.client.close();self.service.close();self.temp.cleanup()

    def test_exact_origin_session_cookie_and_csrf(self):
        for headers in ({},dict(self.browser,Origin='https://evil.example'),dict(self.browser,Host='localhost:18723'),dict(self.browser,**{'Sec-Fetch-Site':'cross-site'})):
            self.assertEqual(self.client.post('/v1/media/h3/session',headers=headers).status_code,403)
        response=self.client.post('/v1/media/h3/session',headers=self.browser)
        self.assertEqual(response.status_code,200,response.text)
        self.assertIn('HttpOnly',response.headers['set-cookie']);self.assertIn('SameSite=strict',response.headers['set-cookie'])
        self.assertNotIn('fixture-secret',response.text)
        self.assertEqual(self.client.get('/v1/media/h3/schema').status_code,200)
        body={'prompt':'walk','backend':'fixture'}
        self.assertEqual(self.client.post('/v1/media/h3/jobs',json=body,headers=self.browser).status_code,403)
        response=self.client.post('/v1/media/h3/jobs',json=body,headers=self.browser|{'X-Hapa-CSRF':response.json()['csrf']})
        self.assertEqual(response.status_code,202,response.text)

    def test_auth_host_and_unknown_field_rejection(self):
        self.assertEqual(self.client.get('/v1/media/h3/jobs').status_code,401)
        self.assertEqual(self.client.get('/v1/media/h3/jobs?token=fixture-secret').status_code,401)
        self.assertEqual(self.client.get('/v1/media/h3/jobs',headers=self.auth|{'Host':'evil.example'}).status_code,403)
        result=self.client.post('/v1/media/h3/jobs',json={'prompt':'walk','shell':'echo hi'},headers=self.auth)
        self.assertEqual(result.status_code,422)
        self.assertEqual(self.service.list()['total'],0)

    def test_api_cli_body_and_shared_schema(self):
        args=build_parser().parse_args(['generate','--prompt','walk','--backend','fixture','--seed','42'])
        body=job_from_args(args,None)
        result=self.client.post('/v1/media/h3/jobs',json=body,headers=self.auth|{'Idempotency-Key':'api-cli-parity'})
        self.assertEqual(result.status_code,202,result.text)
        accepted=result.json()
        self.assertEqual(accepted['request'],H3Job.model_validate(body).resolved(42).model_dump(mode='json'))
        duplicate=self.client.post('/v1/media/h3/jobs',json=body,headers=self.auth|{'Idempotency-Key':'api-cli-parity'})
        self.assertEqual(duplicate.json()['job_id'],accepted['job_id'])
        self.assertEqual(self.client.get('/v1/media/h3/schema',headers=self.auth).json()['job_schema'],H3Job.model_json_schema())
        body=self.app.openapi()['paths']['/v1/media/h3/jobs']['post']['requestBody']['content']['application/json']['schema']
        self.assertNotIn('$ref',json.dumps(body))
        self.assertIn('asset_id',json.dumps(body))

    def test_bounded_request_and_upload(self):
        response=self.client.post('/v1/media/h3/jobs',content=b'x'*65537,headers=self.auth)
        self.assertEqual(response.status_code,413)
        response=self.client.post('/v1/media/h3/inputs?kind=image',content=b'invalid-image',headers=self.auth)
        self.assertEqual(response.status_code,400)
        data=io.BytesIO();Image.new('RGB',(64,64),'blue').save(data,format='PNG')
        response=self.client.post('/v1/media/h3/inputs?kind=image',content=data.getvalue(),headers=self.auth)
        self.assertEqual(response.status_code,201,response.text)
        ident=response.json()['asset_id']
        downloaded=self.client.get('/v1/media/h3/assets/'+ident+'/download',headers=self.auth)
        self.assertEqual(downloaded.content,data.getvalue())
        self.assertEqual(list(self.service.root.glob('upload-*')),[])


class ProcessTests(unittest.TestCase):
    def test_allowlisted_environment(self):
        with patch.dict(os.environ,{'NODE_OPTIONS':'--eval dangerous','PYTHONPATH':'/untrusted','VPIPE_PLUGINS':'/bad','SECRET':'private'}):
            env=child_environment()
        for key in ('NODE_OPTIONS','PYTHONPATH','VPIPE_PLUGINS','SECRET'):self.assertNotIn(key,env)
        self.assertEqual(env['HAPA_H3_ROLE'],'backend')

    def test_cancel_and_force_kill_observed_exit(self):
        with tempfile.TemporaryDirectory(prefix='hapa-h3-process-') as temp:
            root=Path(temp);pidfile=root/'pid';cancel=threading.Event();errors=[]
            def run():
                try:run_owned([sys.executable,str(Path(__file__).with_name('h3_process_fixture.py')),str(pidfile),'--stubborn'],cwd=root,timeout=10,cancel=cancel,on_output=lambda _:None)
                except Exception as error:errors.append(error)
            thread=threading.Thread(target=run);thread.start()
            end=time.monotonic()+5
            while not pidfile.is_file() and time.monotonic()<end:time.sleep(.02)
            self.assertTrue(pidfile.is_file())
            pid=int(pidfile.read_text());cancel.set();thread.join(12)
            self.assertFalse(thread.is_alive());self.assertIsInstance(errors[0],Cancelled)
            with self.assertRaises(ProcessLookupError):os.kill(pid,0)


class StationIntegrationTests(unittest.TestCase):
    def test_full_station_lifecycle_discovery_and_h3_auth(self):
        from hapa_media_node.app import create_app
        with tempfile.TemporaryDirectory(prefix='hapa-h3-station-') as directory:
            cfg=settings(Path(directory))
            with patch('hapa_media_node.app.load_settings',return_value=cfg):
                app=create_app()
                with TestClient(app,base_url='http://127.0.0.1:18723',client=('127.0.0.1',22222)) as client:
                    self.assertEqual(client.get('/health').json()['media_h3']['ui_url'],'/media/h3')
                    self.assertEqual(client.get('/media/h3').status_code,200)
                    caps=client.get('/capabilities',headers={'Authorization':'Bearer fixture-secret'}).json()
                    self.assertIn('image',caps['modalities'])
                    self.assertEqual(caps['modalities']['video']['jobs_url'],'/v1/media/h3/jobs')
                    self.assertEqual(client.get('/v1/media/h3/jobs').status_code,401)
                self.assertFalse(app.state.h3.worker.is_alive())
                self.assertEqual(app.state.worker.get_worker_stats()['alive_workers'],0)


if __name__=='__main__':unittest.main()
