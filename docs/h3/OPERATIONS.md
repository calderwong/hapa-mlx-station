# H3 local operations

The installed capability uses the station source and Python environment, the existing station token and artifact registry, and a separate H3 job database. The per-user runtime lives at `~/.hapa/media/h3/`; its `installation.json` records exact local paths. Models are under `vpipe/models/`, with SHA-256 preparation receipts in `vpipe/hapa-models.json`. These files stay outside Git.

The installer creates `~/.local/bin/hapa` and `~/Library/LaunchAgents/ai.hapa.media.h3.plist`. Ensure `~/.local/bin` is in the shell PATH. The service binds only `127.0.0.1:8723`, starts at user login, and is supervised by launchd. A failed service exit has a 30-second relaunch throttle. Launchd does not retry individual jobs; startup marks unfinished running work interrupted.

## Daily use

Run `hapa media h3 doctor` before a batch. It reports backend/model readiness, the live worker, FFmpeg tools, disk space and whether a real generation has completed. A model receipt proves preparation; `generation_verified` is separate execution evidence. Inspect individual modes and settings in [acceptance](ACCEPTANCE.md).

`hapa media h3 jobs`, `status JOB_ID`, `log JOB_ID` and `cancel JOB_ID` provide the same state as the UI. A cancellation becomes terminal after the backend process is gone. CLI wait timeout leaves the job inspectable; a page closing does not cancel work. Failed/interrupted jobs require an explicit new submission or `reuse JOB_ID`.

View service supervision with `launchctl print gui/$UID/ai.hapa.media.h3`. Service logs live in the runtime root; bounded per-job backend logs and manifests remain in the station's `data/h3/JOB_ID/`. The service's polling access log is disabled in the installed launcher; lifecycle and error messages remain available.

To stop the service, first finish or cancel active jobs, then run `launchctl bootout gui/$UID ~/Library/LaunchAgents/ai.hapa.media.h3.plist`. To start it again, run `launchctl bootstrap gui/$UID ~/Library/LaunchAgents/ai.hapa.media.h3.plist`. Inspect existing process ownership before restarting after a hard kill: an active backend intentionally retains the worker lease.

## Storage and recovery

Keep 10 GiB free for job admission. Model preparation needs missing checkpoint bytes plus 30 GiB reserve; both prepared BF16 partitions share encoder/VAEs and total about 177 GiB of checkpoint data. VPIPE memory settings are weight-management budgets, not hard OS ceilings. The operator owns retention of media, inputs, job logs and service logs.

Back up the station databases using SQLite's backup mechanism, or stop the service before copying the databases and media together. Do not copy a live SQLite main file while ignoring its WAL. Preserve asset IDs, input/output hashes and model preparation receipts.

Publication spans the filesystem and two SQLite stores. Verification and normal publication are serialized, and only a successful job exposes a completed artifact. A power loss between artifact registration and the job's final commit can leave an orphaned verified asset while the job becomes interrupted. Inspect the job directory and asset metadata before explicitly rerunning; automatic replay or destructive cleanup is intentionally absent.

## Installation from prepared inputs

Build and prepare the pinned upstream runtime as described in [the operator guide](README.md). Stop the preparation process and the station before relocating the runtime. `scripts/install_h3_local.py --station STATION_ROOT --runtime PREPARED_RUNTIME_PARENT --backend-build VPIPE_BUILD_DIR --backend-revision REVISION` validates inputs and moves the prepared runtime on the same filesystem. It refuses unrelated CLI wrappers, existing service manifests and occupied destinations.

After copying the binary, replace its build-directory rpath with `@loader_path/../lib` using `install_name_tool`, then apply an ad-hoc signature with `codesign --force --sign -`. Confirm `--version`, `--gpu-info` and `otool -L` against the installed binary before bootstrapping the LaunchAgent. This local signing step does not produce a notarized distribution. The resulting installation is recorded in the acceptance file.

Keep the backend and model revisions pinned for existing work. A job accepted under one execution descriptor refuses to run if that descriptor changes before dispatch. Backend updates need fresh mode acceptance; a new binary alone does not establish compatibility or output quality.

## Connection lifetime and external media — November 17, 2026

SQLite's connection context manager commits/rolls back; it does **not** close
its file handle. Both station and H3 helpers now close in `finally`, including
failed transactions. An idle service had exhausted its 256-handle allowance,
leaving a listener that reset HTTP connections while both worker threads had
died. Check the actual worker/doctor, not just the listening port. Do not hide
this failure by raising the file limit or repeatedly restarting the service.
The regression disables garbage collection and verifies 300 connection cycles
and transaction rollback. A restart must wait for the previous process to exit;
an immediate `bootstrap` after `bootout` can race shutdown.

For a mounted full-media store, configure `HAPA_H3_MEDIA_ROOT` and
`HAPA_H3_MEDIA_MOUNT` in the existing owner service. Provision and verify the
store before startup. New imported media, backend work media and final videos
go under that root; queue databases and bounded job logs remain local. Old
station artifacts remain resolvable. If the configured mount is absent, media
admission fails closed, without creating an SSD substitute. This does not
migrate or delete historical media. H3's download route serves the new store;
consumers should use the artifact's advertised route, not construct the legacy
station URL. Directory placement is implemented; a fleet-wide byte-reservation
manager and automatic retention are **not** implemented. Declare whole-run
caps, check growth between jobs, and retain accepted results on interruption.
