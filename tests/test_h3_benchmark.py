"""Orchestrator mechanics only; these tests never run model inference."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('benchmark_h3', Path(__file__).resolve().parents[1]/'scripts/benchmark_h3.py')
benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchmark)


class Response:
    text = 'fixture log'
    def __init__(self, value):self.value=value
    def json(self):return self.value


class FakeClient:
    def __init__(self):
        self.http=self;self.posts=[];self.record=None
    def close(self):pass
    def upload(self,path,kind):return {'asset_id':'00000000-0000-4000-8000-000000000001','kind':kind}
    def export(self,artifact,path):path.write_bytes(b'fixture-video')
    def request(self,method,route,**kwargs):
        if route=='/doctor':return Response({'ok':True})
        if route.startswith('/jobs?'):return Response({'jobs':[]})
        if route.endswith('/log'):return Response(None)
        if method=='POST' and route=='/jobs':
            self.posts.append(kwargs['json'])
            self.record={'job_id':'00000000-0000-4000-8000-000000000002','request':kwargs['json'],
                'status':'succeeded','stage':'complete','created_at':'2026-09-12T00:00:00+00:00',
                'started_at':'2026-09-12T00:00:01+00:00','finished_at':'2026-09-12T00:01:01+00:00',
                'artifact':{'artifact_id':'00000000-0000-4000-8000-000000000003',
                    'asset_id':'00000000-0000-4000-8000-000000000003',
                    'sha256':hashlib.sha256(b'fixture-video').hexdigest(),'bytes':13}}
        return Response(self.record)


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.source=self.root/'source.png';self.source.write_bytes(b'fixture-input')
        self.plan=self.root/'plan.json';self.out=self.root/'out';self.client=FakeClient()
        self.manifest={'run_id':'unit-test','inputs':{'first':{'path':str(self.source),'kind':'image','sha256':benchmark.digest(self.source)}},
            'cases':[{'name':'one','first_frame':'first','request':{'prompt':'test','preset':'draft','seed':4}}]}
        self.plan.write_text(json.dumps(self.manifest))
    def run_benchmark(self,resume=False):
        argv=['benchmark','--manifest',str(self.plan),'--output-dir',str(self.out)]+(['--resume'] if resume else [])
        with patch.object(benchmark,'Client',return_value=self.client),patch('sys.argv',argv),patch('builtins.print'):
            benchmark.main()
    def test_resume_verifies_completed_result_without_second_submission(self):
        self.run_benchmark();self.run_benchmark(True)
        self.assertEqual(len(self.client.posts),1)
        row=json.loads((self.out/'results.json').read_text())['cases'][0]
        self.assertEqual(row['runtime_seconds'],60)
        self.assertEqual(row['queue_seconds'],1)
        self.assertEqual(row['request']['first_frame']['kind'],'image')
    def test_ambiguous_intent_is_never_replayed(self):
        self.out.mkdir();benchmark.write_json(self.out/'manifest.json',self.manifest)
        benchmark.write_json(self.out/'one.intent.json',{'request':'unknown'})
        with self.assertRaisesRegex(RuntimeError,'Unacknowledged submission'):
            self.run_benchmark(True)
        self.assertEqual(self.client.posts,[])
    def test_tampered_completed_export_is_rejected(self):
        self.run_benchmark();(self.out/'one.mp4').write_bytes(b'tampered')
        with self.assertRaisesRegex(RuntimeError,'checksum mismatch'):
            self.run_benchmark(True)
        self.assertEqual(len(self.client.posts),1)
    def test_reference_job_resolves_to_station_artifact_and_lineage(self):
        req=benchmark.resolved_request({'request':{'prompt':'test','seed':12},'references':[], 'reference_job':'parent'}, {},
            {'parent':{'job_id':'00000000-0000-4000-8000-000000000001','artifact':{'asset_id':'00000000-0000-4000-8000-000000000002'}}})
        self.assertEqual(req['references'][0]['kind'],'video')
        self.assertEqual(req['parent_job_id'],'00000000-0000-4000-8000-000000000001')


if __name__=='__main__':unittest.main()
