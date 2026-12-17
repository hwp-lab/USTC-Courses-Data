"""CPU regression checks for validation, pairing, scheduling and resumable attempts."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from common import digest, job_key, paired, read, report, save, schedule, split_generated_ids, statistics_for, validate_attempt


def fixture(attempt, job, manifest):
    attempt.mkdir(parents=True, exist_ok=True)
    generation = {"use_cache": True, "return_dict_in_generate": False, "do_sample": False, "num_beams": 1,
                  "min_new_tokens": 32 if job["mode"] == "fixed32" else 0, "eos_token_id": None, "bos_token_id": 1,
                  "max_new_tokens": 32 if job["mode"] == "fixed32" else 64}
    meta = dict(job=job, manifest_sha256=digest(manifest), gpu_uuid=manifest["gpu_uuid"],
                vision_dtype="torch.float16", quantization={"load_in_4bit": True, "quant_type": "nf4",
                "double_quant": True, "compute_dtype": "torch.float16"}, backend="sdpa",
                lm_attention_classes=["LlamaSdpaAttention"], generation=generation, batch_size=1,
                model_generation_eos_token_id=None, stopping_criteria=[],
                visual_pruning_disabled=job["keep"] == 576, model_loaded_allocated_mib=4000)
    save(attempt / "metadata.json", meta)
    def row(image_id, index):
        return dict(image_id=image_id, job=job, visual_tokens=job["keep"], observed_visual_tokens=job["keep"],
                    generated_tokens=32, raw_sequence_length=33, sequence_prefix_ids=[1], decoder_forward_calls=32,
                    cache_observed=True, vision_attention_output=job["keep"] != 576,
                    validation_errors=[], generate_seconds=1 + index / 10,
                    peak_allocated_mib=4500 + job["keep"], prediction="A scene.")
    rows = [row(image_id, i) for i, image_id in enumerate(manifest["sample_ids"][:manifest["measure_count"]])]
    (attempt / "predictions.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    (attempt / "warmup.jsonl").write_text("\n".join(json.dumps(row(i, 0)) for i in manifest["warmup_ids"]) + "\n")
    save(attempt / "summary.json", statistics_for(rows))
    save(attempt / "exit.json", {"exit_code": 0})
    save(attempt / "complete.json", {})


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)
        self.job = schedule(1)[6]
        self.manifest = dict(gpu_uuid="GPU-test", attention_backend="sdpa", gpu_name="RTX 3090",
                             sample_ids=list(range(200)), warmup_ids=list(range(5)), measure_count=3,
                             schedule=[self.job])
        self.attempt = self.out / "runs" / job_key(self.job) / "attempt001"
        fixture(self.attempt, self.job, self.manifest)

    def tearDown(self):
        self.tmp.cleanup()

    def test_complete_is_revalidated(self):
        validate_attempt(self.attempt, self.job, self.manifest)
        data = (self.attempt / "predictions.jsonl").read_text().splitlines()
        row = json.loads(data[0]); row["generated_tokens"] = 31
        data[0] = json.dumps(row)
        (self.attempt / "predictions.jsonl").write_text("\n".join(data) + "\n")
        with self.assertRaisesRegex(ValueError, "length"):
            validate_attempt(self.attempt, self.job, self.manifest)
        completed, pending = report(self.out, self.manifest)
        self.assertEqual((len(completed), len(pending)), (0, 1))
        self.assertTrue((self.attempt / "predictions.jsonl").exists())

    def test_synthetic_bos_is_not_counted_as_a_generated_token(self):
        generated, prefix = split_generated_ids([1] + list(range(100, 132)), 32, 1)
        self.assertEqual((len(generated), prefix), (32, [1]))
        self.assertEqual(split_generated_ids([10] * 32, 32, 1)[1], [])
        with self.assertRaisesRegex(ValueError, "BOS"):
            split_generated_ids([99] + [10] * 32, 32, 1)

    def test_wrong_ids_and_visual_count_are_rejected(self):
        path = self.attempt / "predictions.jsonl"
        rows = [json.loads(x) for x in path.read_text().splitlines()]
        rows.reverse()
        path.write_text("\n".join(json.dumps(x) for x in rows) + "\n")
        with self.assertRaisesRegex(ValueError, "order"):
            validate_attempt(self.attempt, self.job, self.manifest)
        rows.reverse(); rows[0]["visual_tokens"] = 29
        path.write_text("\n".join(json.dumps(x) for x in rows) + "\n")
        with self.assertRaisesRegex(ValueError, "Visual"):
            validate_attempt(self.attempt, self.job, self.manifest)

    def test_pairing_uses_same_method_mode_round(self):
        jobs = [dict(method="FasterVLM", keep=576, mode="fixed32", round=1),
                dict(method="FasterVLM", keep=288, mode="fixed32", round=1),
                dict(method="VisPruner", keep=288, mode="fixed32", round=1)]
        self.manifest["schedule"] = jobs
        for job in jobs:
            fixture(self.out / "runs" / job_key(job) / "attempt002", job, self.manifest)
        report(self.out, self.manifest)
        import csv
        with (self.out / "summary.csv").open(encoding="utf-8") as stream:
            records = list(csv.DictReader(stream))
        faster = next(r for r in records if r["method"] == "FasterVLM" and r["keep"] == "288")
        vis = next(r for r in records if r["method"] == "VisPruner")
        self.assertEqual(float(faster["median_speedup"]), 1)
        self.assertEqual(vis["median_speedup"], "")
        base = {"mean_seconds": 4, "median_seconds": 2, "p90_seconds": 5, "max_peak_allocated_mib": 5000}
        prune = {"mean_seconds": 2, "median_seconds": 1, "p90_seconds": 2.5, "max_peak_allocated_mib": 4000}
        values = paired(prune, base)
        self.assertEqual(values["median_speedup"], 2)
        self.assertEqual(values["median_latency_change_pct"], -50)
        self.assertAlmostEqual(values["memory_change_pct"], -20)

    def test_schedule_has_36_unique_rotated_jobs(self):
        jobs = schedule()
        self.assertEqual(len({job_key(j) for j in jobs}), 36)
        for method in ("FasterVLM", "VisPruner"):
            for keep in (576, 288, 58):
                slots = []
                for r in (1, 2, 3):
                    block = [j for j in jobs if j["round"] == r and j["mode"] == "natural"]
                    slots.append(next(i for i, j in enumerate(block) if (j["method"],j["keep"]) == (method, keep)))
                self.assertEqual(len(set(slots)), 3)

    @unittest.skipUnless(os.name == "posix", "Linux controller test")
    def test_controller_continues_retries_and_skips(self):
        import signal
        import run as controller
        out = self.out / "controller"
        out.mkdir(); (out / "tmp").mkdir()
        jobs = schedule(1)
        manifest = {**self.manifest, "schedule": jobs, "code_sha256": {}}
        args = SimpleNamespace(output=out, urp=self.out, gpu="0", tmp_dir=out / "tmp",
                               min_free_mib=0, timeout=10, gpu_wait_seconds=0)
        calls = []
        fail = [True]
        def execute(command, log, env, cwd, timeout):
            attempt = Path(command[command.index("--attempt") + 1])
            job = read(attempt / "job.json")
            calls.append(job)
            log.write_text("CPU simulated worker\n")
            if fail[0] and job == jobs[1]:
                return 7, 99999
            # The fixture simulates a successfully completed GPU worker only.
            fixture(attempt, job, manifest)
            return 0, 99999
        old_handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT)}
        try:
            with patch.object(controller, "query_gpu", return_value=("GPU-test", "RTX 3090")), \
                 patch.object(controller, "preflight"), patch.object(controller, "init", return_value=manifest), \
                 patch.object(controller, "gpu_snapshot", return_value={}), \
                 patch.object(controller, "other_processes", return_value=[]), \
                 patch.object(controller, "code_fingerprint", return_value={}), \
                 patch.object(controller, "space"), patch.object(controller, "execute", side_effect=execute):
                self.assertEqual(controller.run(args), 2)
                self.assertEqual(len(calls), 12)  # failure did not stop the other jobs
                failed = out / "runs" / job_key(jobs[1]) / "attempt001"
                self.assertTrue((failed / "failure.json").exists())
                fail[0] = False; calls.clear()
                self.assertEqual(controller.run(args), 0)
                self.assertEqual(len(calls), 1)
                self.assertTrue((failed.parent / "attempt002/complete.json").exists())
                self.assertTrue((failed / "failure.json").exists())
                calls.clear()
                self.assertEqual(controller.run(args), 0)
                self.assertEqual(len(calls), 0)
        finally:
            for sig, handler in old_handlers.items():
                signal.signal(sig, handler)


if __name__ == "__main__":
    unittest.main(verbosity=2)
