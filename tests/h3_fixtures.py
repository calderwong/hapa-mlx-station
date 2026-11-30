"""Fixture backend: tests exercise transport and artifacts, never claim H3 quality."""
import shutil
import time

from hapa_media_node.h3.process import Cancelled, run_owned


class FixtureBackend:
    name = "fixture"

    def doctor(self):
        return {"ok": True, "backend": self.name, "problems": []}

    def validate(self, job):
        pass

    def describe(self, job):
        return {"backend": self.name, "backend_revision": "test-v1", "evidence_kind": "fixture"}

    def generate(self, job, context):
        if job.prompt == "fail":
            raise RuntimeError("Intentional fixture failure")
        if job.prompt == "missing":
            return
        if job.prompt == "wait":
            while not context.cancel.wait(0.02):
                pass
            raise Cancelled()
        context.stage("fixture-encoding")
        args = [shutil.which("ffmpeg"), "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                f"testsrc2=size={job.width}x{job.height}:rate={job.fps}"]
        if job.audio:
            args += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=32000"]
        args += ["-t", str(job.frames / job.fps), "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p"]
        if job.audio:
            args += ["-c:a", "aac", "-ac", "2"]
        args += ["-movflags", "+faststart", "-y", str(context.output)]
        run_owned(args, cwd=context.directory, timeout=15, cancel=context.cancel, on_output=context.log)
