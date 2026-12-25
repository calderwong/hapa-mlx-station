# Qwen 2.1 process boundary review

Status: static reviewed; runtime cleanup is verified separately by tests.

The existing station queue owns one worker by default. Each Qwen job invokes one
absolute executable from a separately prepared MFLUX environment. There is no
shell, inherited Python execution flag, automatic model download, or process
retry. Maximum new process depth is one; self-verification is bounded to three
additional generations in that same process. A backend role sentinel prevents
the station wrapper from recursively launching itself. Existing worker-scaling
behavior is unchanged; acceptance runs use one worker.

`qwen21.run_generate` reuses H3's `run_owned` lifecycle owner. Its environment is
an explicit HOME/TMPDIR/locale/PATH allowlist plus offline Hugging Face flags,
no implicit token, and the backend role. It passes an argument array to Popen,
starts a dedicated process group, closes stdin, limits logs to 16 MiB and wall
time to 3600 seconds, then sends group TERM/KILL and waits in `finally`.
H3's default environment is unchanged when the new optional argument is absent.

The official API benchmark runs one resident model and sequential cases in one
foreground process (at most 64), without a server, shell or child orchestration.
MLX native compute threads and tqdm's monitor belong to that process. Downloads
are a separate explicit preparation action, never a job side effect.

Tests use file/module entrypoints, temporary databases and fake tokens. Existing
port-manager tests use eight multiprocessing `spawn` children plus Python's
resource tracker with join/terminate cleanup; existing H3 tests use a bounded
fixture process and prove exit after cancellation. The new API contract tests
disable image worker startup. No test releases existing queued work.

Before retrying any stalled process, inspect its PID/tree and temporary files.
Completion requires zero surviving benchmark/fixture processes. Preserve errors
and log tails in the task and benchmark records; execution is not visual acceptance.
