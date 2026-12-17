#!/usr/bin/env python3
"""Resumable single-GPU NoCaps latency controller; uses each repo's existing Python."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
import traceback

from common import VERSION, collect, digest, file_sha, job_key, now, read, report, require, save, schedule, validate_attempt

BUNDLE = Path(__file__).resolve().parent
ACTIVE = None
STOPPING = False


def event(out, kind, **fields):
    row = {"time": now(), "event": kind, **fields}
    with (out / "progress.jsonl").open("a", encoding="utf-8", buffering=1) as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps(row, ensure_ascii=False), flush=True)


def environment(urp, repo, tmp, uuid):
    env = dict(os.environ)
    env.update(CUDA_VISIBLE_DEVICES=uuid, PYTHONPATH=str(repo),
               HF_HOME=str(urp / "hf_cache"), HF_HUB_OFFLINE="1", HF_DATASETS_OFFLINE="1",
               TRANSFORMERS_OFFLINE="1", PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
               TMPDIR=str(tmp), TMP=str(tmp), TEMP=str(tmp),
               PIP_CACHE_DIR=str(urp / ".runtime/pip_cache"), XDG_CACHE_HOME=str(urp / "hf_cache"),
               CUDA_CACHE_PATH=str(tmp / "cuda_cache"), OMP_NUM_THREADS="2", MKL_NUM_THREADS="2",
               OPENBLAS_NUM_THREADS="2", TOKENIZERS_PARALLELISM="false")
    env["JAVA_TOOL_OPTIONS"] = env.get("JAVA_TOOL_OPTIONS", "") + " -Djava.io.tmpdir=" + str(tmp)
    return env


def query_gpu(index):
    text = subprocess.check_output(["nvidia-smi", "-i", index,
            "--query-gpu=uuid,name", "--format=csv,noheader"], text=True).strip()
    require("\n" not in text, "Select one physical GPU")
    uuid, name = [x.strip() for x in text.split(",", 1)]
    require(uuid.startswith("GPU-"), "Invalid GPU UUID")
    return uuid, name


def gpu_snapshot(uuid):
    result = {"time": now()}
    for key, command in {
        "gpu": ["nvidia-smi", "-i", uuid, "--query-gpu=uuid,name,memory.used,utilization.gpu,temperature.gpu,clocks.sm,clocks.mem,power.draw", "--format=csv"],
        "processes": ["nvidia-smi", "-i", uuid, "--query-compute-apps=pid,process_name,used_memory", "--format=csv"],
    }.items():
        p = subprocess.run(command, text=True, capture_output=True)
        result[key] = {"exit_code": p.returncode, "stdout": p.stdout, "stderr": p.stderr}
    return result


def other_processes(uuid, allow=None):
    raw = subprocess.check_output(["nvidia-smi", "-i", uuid, "--query-compute-apps=pid", "--format=csv,noheader"], text=True)
    return [int(x.strip()) for x in raw.splitlines() if x.strip().isdigit() and int(x.strip()) != allow]


def code_fingerprint(urp):
    paths = list(BUNDLE.glob("*.py")) + list(BUNDLE.glob("*.sh"))
    for method in ("FasterVLM", "VisPruner"):
        repo = urp / method
        for f in ("llava/model/llava_arch.py", "llava/model/language_model/llava_llama.py",
                  "llava/model/builder.py", "llava/model/multimodal_encoder/clip_encoder.py", "llava/mm_utils.py",
                  "experiments/run_unpruned_baseline.py", "experiments/m3_nocaps.py" if method == "FasterVLM"
                  else "experiments/m3_vispruner_nocaps.py"):
            paths.append(repo / f)
    for name in ("config.json", "generation_config.json", "tokenizer_config.json"):
        p = urp / "models/llava-v1.5-7b" / name
        if p.exists():
            paths.append(p)
    return {str(p): file_sha(p) for p in sorted(paths)}


def space(path, minimum):
    info = shutil.disk_usage(path)
    require(info.free >= minimum * 1024**2, f"Insufficient space at {path}: {info.free/1024**2:.1f} MiB free; require {minimum} MiB")
    return {"path": str(path), "free_bytes": info.free, "total_bytes": info.total}


def terminate_child():
    global ACTIVE
    if ACTIVE is not None and ACTIVE.poll() is None:
        os.killpg(ACTIVE.pid, signal.SIGTERM)
        try:
            ACTIVE.wait(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(ACTIVE.pid, signal.SIGKILL)
            ACTIVE.wait()


def signal_handler(signum, _frame):
    global STOPPING
    STOPPING = True
    terminate_child()
    raise KeyboardInterrupt(f"Received signal {signum}")


def execute(command, log, env, cwd, timeout):
    global ACTIVE
    with log.open("w", encoding="utf-8") as stream:
        stream.write(json.dumps(command) + "\n")
        stream.flush()
        ACTIVE = subprocess.Popen(command, env=env, cwd=cwd, stdout=stream,
                                  stderr=subprocess.STDOUT, start_new_session=True)
        try:
            return ACTIVE.wait(timeout=timeout), ACTIVE.pid
        except subprocess.TimeoutExpired:
            terminate_child()
            raise TimeoutError(f"Round exceeded {timeout} seconds; see {log}")


def preflight(args, uuid, gpu_name):
    out, urp, tmp = args.output, args.urp, args.tmp_dir
    space(out, args.min_free_mib)
    space(tmp, args.min_free_mib)
    checks = {"host": socket.gethostname(), "time": now(), "gpu_uuid": uuid, "gpu_name": gpu_name,
              "space": [space(p, 0) for p in (Path('/tmp'), out, tmp)], "environments": {}}
    for method in ("FasterVLM", "VisPruner"):
        repo = urp / method
        py = repo / ".conda/bin/python"
        require(py.is_file(), str(py))
        env = environment(urp, repo, tmp, uuid)
        code = "import torch, transformers, pyarrow, bitsandbytes, json; from llava.model import builder; from importlib.metadata import version; print(json.dumps(dict(torch=torch.__version__, transformers=transformers.__version__, llava=builder.__file__, cuda=torch.cuda.is_available(), versions={n:version(n) for n in ('torch','transformers','bitsandbytes','accelerate','pyarrow')})))"
        p = subprocess.run([str(py), "-B", "-c", code], cwd=repo, env=env,
                           text=True, capture_output=True, timeout=180)
        checks["environments"][method] = {"exit_code": p.returncode, "stdout": p.stdout, "stderr": p.stderr}
        save(out / "preflight.json", checks)
        require(p.returncode == 0, f"Environment check failed: {method}; see preflight.json")
        require(str(repo) in p.stdout, f"Wrong llava installation for {method}")
    args.environment_versions = {m: json.loads(v["stdout"].splitlines()[-1])["versions"]
                                 for m, v in checks["environments"].items()}
    return checks


def init(args, uuid, gpu_name):
    out, urp, tmp = args.output, args.urp, args.tmp_dir
    fingerprint = code_fingerprint(urp)
    manifest_path = out / "manifest.json"
    if manifest_path.exists():
        require(args.resume, "Output already initialized; use --resume")
        manifest = read(manifest_path)
        require(manifest["code_sha256"] == fingerprint, "Relevant source code changed; choose a new output directory")
        require(manifest["gpu_uuid"] == uuid, "Resume must use the same GPU UUID")
        require(manifest["measure_count"] == (args.smoke_images or 200), "Smoke/formal sample count mismatch")
        require(manifest["attention_backend"] == args.attention_backend, "Attention backend changed")
        require(manifest["environment_versions"] == args.environment_versions, "Installed package versions changed")
        require(digest(read(out / "data/snapshot.json")) == manifest["snapshot_sha256"], "Changed data snapshot")
        return manifest
    data = out / "data"
    if data.exists() and not (data / "snapshot.json").exists():
        data.rename(out / ("data.incomplete_" + str(time.time_ns())))
    if not data.exists():
        env = environment(urp, urp / "FasterVLM", tmp, "")
        cmd = [str(urp / "FasterVLM/.conda/bin/python"), "-B", str(BUNDLE / "worker.py"),
               "--urp", str(urp), "--prepare", "--output", str(data)]
        rc, _ = execute(cmd, out / "prepare.log", env, urp / "FasterVLM", args.timeout)
        require(rc == 0, "Data preparation failed; see prepare.log")
    snapshot = read(data / "snapshot.json")
    manifest = {"protocol_version": VERSION, "created_at": now(), "host": socket.gethostname(),
                "gpu_uuid": uuid, "gpu_name": gpu_name, "model": "llava-v1.5-7b",
                "sample_seed": 20261119, "sample_ids": snapshot["sample_ids"],
                "ordered_ids_sha256": snapshot["ordered_ids_sha256"], "warmup_ids": snapshot["sample_ids"][:5],
                "measure_count": args.smoke_images or 200, "rounds": 1 if args.smoke_images else 3,
                "attention_backend": args.attention_backend, "snapshot_sha256": digest(snapshot),
                "environment_versions": args.environment_versions,
                "code_sha256": fingerprint, "schedule": schedule(1 if args.smoke_images else 3)}
    save(manifest_path, manifest)
    return manifest


def run(args):
    out, urp = args.output, args.urp
    uuid, gpu_name = query_gpu(args.gpu)
    require("RTX 3090" in gpu_name, "Use an RTX 3090 for comparison with the existing experiments")
    locks = [open(out / ".controller.lock", "a"), open(args.tmp_dir / ("nocaps_latency_" + uuid + ".lock"), "a")]
    for lock in locks:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    identity = {"pid": os.getpid(), "host": socket.gethostname(), "started_at": now(),
                "proc_start": Path(f"/proc/{os.getpid()}/stat").read_text().split()[21], "output": str(out)}
    save(out / "controller.json", identity)
    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)
    preflight(args, uuid, gpu_name)
    manifest = init(args, uuid, gpu_name)
    save(out / "gpu_initial.json", gpu_snapshot(uuid))
    report(out, manifest)
    try:
        for index, job in enumerate(manifest["schedule"]):
            directory = out / "runs" / job_key(job)
            directory.mkdir(parents=True, exist_ok=True)
            reused = False
            for previous in sorted(directory.glob("attempt*"), reverse=True):
                if not (previous / "complete.json").exists():
                    continue
                try:
                    validate_attempt(previous, job, manifest)
                    event(out, "skip_validated", job=job, attempt=str(previous))
                    reused = True
                    break
                except Exception as exc:
                    event(out, "invalid_previous", job=job, attempt=str(previous), reason=str(exc))
            if reused:
                continue
            attempts = list(directory.glob("attempt*"))
            number = max([int(p.name[7:]) for p in attempts] or [0]) + 1
            attempt = directory / f"attempt{number:03d}"
            attempt.mkdir()
            save(attempt / "job.json", job)
            log = attempt / "run.log"
            event(out, "start", job=job, order=index + 1, attempt=str(attempt), log=str(log), started_at=now())
            started = now()
            rc, pid = None, None
            try:
                space(out, args.min_free_mib)
                space(args.tmp_dir, args.min_free_mib)
                require(code_fingerprint(urp) == manifest["code_sha256"], "Relevant source changed during the run")
                wait_start = time.monotonic()
                while other_processes(uuid):
                    require(time.monotonic() - wait_start < args.gpu_wait_seconds, "Selected GPU is occupied by another process")
                    time.sleep(10)
                save(attempt / "gpu_before.json", gpu_snapshot(uuid))
                repo = urp / job["method"]
                env = environment(urp, repo, args.tmp_dir, uuid)
                cmd = [str(repo / ".conda/bin/python"), "-B", "-u", str(BUNDLE / "worker.py"),
                       "--urp", str(urp), "--output", str(out), "--job", str(attempt / "job.json"),
                       "--attempt", str(attempt)]
                rc, pid = execute(cmd, log, env, repo, args.timeout)
                save(attempt / "exit.json", {"exit_code": rc, "pid": pid, "started_at": started, "finished_at": now()})
                save(attempt / "gpu_after.json", gpu_snapshot(uuid))
                require(rc == 0, f"Worker exit code {rc}; see {log}")
                require(not other_processes(uuid), "Another GPU process appeared; round excluded from comparison")
                record = validate_attempt(attempt, job, manifest)
                save(attempt / "complete.json", {"validated_at": now(), "record": record})
                event(out, "complete", job=job, attempt=str(attempt), exit_code=rc, finished_at=now(), log=str(log))
            except KeyboardInterrupt:
                terminate_child()
                save(attempt / "exit.json", {"exit_code": 130, "started_at": started, "finished_at": now()})
                save(attempt / "failure.json", {"error": "Interrupted; kept partial output", "time": now()})
                event(out, "interrupted", job=job, attempt=str(attempt), exit_code=130, log=str(log))
                raise
            except Exception as exc:
                terminate_child()
                save(attempt / "exit.json", {"exit_code": rc if rc is not None else 1,
                     "started_at": started, "finished_at": now()})
                save(attempt / "failure.json", {"error": str(exc), "traceback": traceback.format_exc(), "time": now()})
                event(out, "failed", job=job, attempt=str(attempt), exit_code=rc if rc is not None else 1,
                      reason=str(exc), finished_at=now(), log=str(log))
            finally:
                report(out, manifest)
    finally:
        complete, pending = report(out, manifest)
        event(out, "controller_finished", complete=len(complete), pending=len(pending))
        for lock in locks:
            lock.close()
    return 0 if not pending else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--urp", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--gpu", default="0", help="Physical index or UUID, resolved once and pinned")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tmp-dir", type=Path, help="Default OUTPUT/tmp; avoids the system /tmp")
    parser.add_argument("--attention-backend", choices=("sdpa", "eager"), default="sdpa")
    parser.add_argument("--smoke-images", type=int, help="1..5 measured images, still 5 separate warmups; 12 smoke rounds")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--background", action="store_true", help="Detach with a new process session")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--summary-only", action="store_true")
    parser.add_argument("--timeout", type=int, default=3600, help="Seconds per round, including I/O/loading/scoring")
    parser.add_argument("--gpu-wait-seconds", type=int, default=600)
    parser.add_argument("--min-free-mib", type=int, default=512)
    args = parser.parse_args()
    args.output, args.urp = args.output.resolve(), args.urp.resolve()
    args.tmp_dir = (args.tmp_dir or args.output / "tmp").resolve()
    if args.smoke_images is not None and not 1 <= args.smoke_images <= 5:
        parser.error("--smoke-images must be 1..5")
    if args.stop:
        controller = read(args.output / "controller.json")
        require(controller["host"] == socket.gethostname(), "Stop on the original execution host")
        pid = controller["pid"]
        require(Path(f"/proc/{pid}/stat").read_text().split()[21] == controller["proc_start"], "PID has been reused")
        os.kill(pid, signal.SIGTERM)
        print(f"Sent stop to controller {pid}; it will terminate its active worker and save progress.")
        return 0
    if args.summary_only:
        done, pending = report(args.output, read(args.output / "manifest.json"))
        print(f"Validated {len(done)}; pending/failed {len(pending)}. {args.output / 'summary.md'}")
        return 0
    args.output.mkdir(parents=True, exist_ok=True)
    args.tmp_dir.mkdir(parents=True, exist_ok=True)
    if args.background:
        child_args = [x for x in sys.argv[1:] if x != "--background"]
        log = args.output / "launcher.log"
        with log.open("a", encoding="utf-8") as stream:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            p = subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), *child_args],
                                 stdout=stream, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 start_new_session=True, env=env)
        print(f"Detached controller PID={p.pid}; output={args.output}; log={log}")
        return 0
    return run(args)


if __name__ == "__main__":
    try:
        code = main()
    except KeyboardInterrupt:
        code = 130
    sys.exit(code)
