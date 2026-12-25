import hashlib,json,tempfile,threading,unittest,uuid
from pathlib import Path
from pydantic import ValidationError
from hapa_media_node.h3.contract import H3Job
from hapa_media_node.h3.backends import VpipeBackend,GenerationContext
from hapa_media_node.h3.cli import build_parser,job_from_args

class AccelerationTests(unittest.TestCase):
    def test_mode_and_sampler_guards(self):
        ref={'asset_id':str(uuid.uuid4()),'kind':'image'}
        for fields in ({'acceleration':'ref-turbo4'}, {'acceleration':'ref-turbo4','references':[ref],'steps':8}, {'attention':'anything'}, {'reference_image_short_edge':777}):
            with self.assertRaises(ValidationError):H3Job(prompt='scene',**fields)
        job=H3Job(prompt='scene',references=[ref],acceleration='ref-turbo4',frames=226).resolved(7)
        self.assertEqual(job.steps,4)
        self.assertEqual(job.frames/24,226/24)

    def test_adapter_identity_and_graph(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/'adapter.safetensors';p.write_bytes(b'fixture')
            record={'path':str(p),'sha256':hashlib.sha256(b'fixture').hexdigest(),'size':7,'verified':True,'partition':'ref2va','steps':4,'revision':'pinned','video_shift':6.0,'audio_shift':3.0}
            (root/'hapa-acceleration.json').write_text(json.dumps({'profiles':{'ref-turbo4':record}}))
            ref={'asset_id':str(uuid.uuid4()),'kind':'image'}
            audio={'asset_id':str(uuid.uuid4()),'kind':'audio'}
            job=H3Job(prompt='scene',references=[ref,audio],acceleration='ref-turbo4',attention='sol-conservative',reference_image_short_edge=768).resolved(7)
            backend=VpipeBackend(root,root/'vpipe','new')
            self.assertEqual(backend.acceleration_profile(job,True)['sha256'],record['sha256'])
            ctx=GenerationContext(root,root/'out.mp4',{ref['asset_id']:root/'frame.png',audio['asset_id']:root/'song.wav'},threading.Event(),lambda _:None,lambda _:None)
            graph={s['id']:s for s in backend.pipeline(job,ctx)['stages']}
            self.assertEqual(graph['h3']['config']['video_shift'],6)
            self.assertEqual(graph['h3']['config']['lora'],str(p))
            self.assertEqual(graph['generate']['config']['sol_dense_steps'],2)
            self.assertEqual(graph['conditioning']['config']['reference_image_short_edge'],768)
            self.assertEqual(len(graph['conditioning']['config']['references']),2)
            p.write_bytes(b'changed')
            with self.assertRaises(ValueError):backend.acceleration_profile(job,True)
            p.unlink()
            with self.assertRaises(ValueError):backend.describe(job)

    def test_pi_first_last_and_pruned_identity(self):
        frame={'asset_id':str(uuid.uuid4()),'kind':'image'}
        for name,steps in [('pi-h3-2step-dwd',2),('pi-h3-4step-dwd',4)]:
            with self.assertRaises(ValidationError):
                H3Job(prompt='loop',references=[frame],acceleration=name)
            with self.assertRaises(ValidationError):
                H3Job(prompt='loop',acceleration=name,steps=8)
            job=H3Job(prompt='loop',first_frame=frame,last_frame=frame,acceleration=name,audio=False).resolved(7)
            self.assertEqual(job.steps,steps)
            args=build_parser().parse_args(['generate','--prompt','loop','--acceleration',name,'--no-audio'])
            self.assertEqual(job_from_args(args,None)['acceleration'],name)
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);adapter=root/'adapter';base=root/'pruned'
                adapter.write_bytes(b'adapter');base.write_bytes(b'base')
                def record(p):
                    return {'path':str(p),'size':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'revision':'pinned','verified':True}
                profile=record(adapter)|{'base':record(base),'steps':steps,'partition':'fl2va','video_shift':12.0,'audio_shift':3.0}
                (root/'hapa-acceleration.json').write_text(json.dumps({'profiles':{name:profile}}))
                backend=VpipeBackend(root,root/'vpipe','native-pi')
                backend.acceleration_profile(job,True)
                ctx=GenerationContext(root,root/'out.mp4',{frame['asset_id']:root/'card.png'},threading.Event(),lambda _:None,lambda _:None)
                graph={s['id']:s for s in backend.pipeline(job,ctx)['stages']}
                self.assertEqual(graph['model']['config']['hf_dir'],'Comfy-Org/MiniMax-H3-FL2VA')
                self.assertEqual(graph['generate']['config']['dit_dir'],str(base))
                self.assertEqual(graph['generate']['iports'][5]['src'],'first-latent')
                self.assertEqual(graph['generate']['iports'][6]['src'],'last-latent')
                self.assertNotIn('decode-audio',graph)
                self.assertEqual(backend.describe(job)['precision'],'int8-convrot+bf16-adapter')
                base.write_bytes(b'evil')
                with self.assertRaises(ValueError):backend.acceleration_profile(job,True)
                base.unlink()
                with self.assertRaises(ValueError):backend.describe(job)

    def test_cli_parity(self):
        args=build_parser().parse_args(['generate','--prompt','scene','--attention','sol-conservative','--reference-image-short-edge','768'])
        job=H3Job.model_validate(job_from_args(args,None))
        self.assertEqual(job.attention,'sol-conservative');self.assertEqual(job.reference_image_short_edge,768)

if __name__=='__main__':unittest.main()
