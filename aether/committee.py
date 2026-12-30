"""Run explicitly selected chat GGUFs on bounded, authenticated CPU workers."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from . import chat_limits, generation, models
from .genio import COMMITTEE_LIMIT, Call, GenerationError


def budget() -> tuple[int, int]:
    total, available = models._memory()
    available = max(0, min(available or 0, total or 0))
    # Reserve at least 512 MiB for the OS and UI, or 20% of free RAM.
    return available, max(0, min(available * 4 // 5, available - (512 << 20)))


class Committee:
    def __init__(self, hub):
        self.hub = hub
        self._guard = threading.Lock()
        self._workers = set()

    def plan(self, ids):
        if (
            not isinstance(ids, list)
            or not 1 <= len(ids) <= 512
            or any(not isinstance(i, str) or not models._SHA.fullmatch(i) for i in ids)
            or len(set(ids)) != len(ids)
        ):
            raise ValueError("Select distinct installed chat models.")
        limits = {}
        for uid in ids:
            item, path = self.hub._installed(uid)
            if item.category != "gguf" or item.kind != "chat":
                raise ValueError("Only standalone GGUF chat models can join a committee.")
            limits[uid] = self.hub.chat_limits(item, path)
        required = {uid: row["bytes"] for uid, row in limits.items()}
        available, safe = budget()
        current = self.hub.running()
        running = current["id"] if current else ""
        reuse = bool(current and current["status"] == "tested" and ids == [running])
        if reuse:
            limits[running] = current.get("limits") or chat_limits.DEFAULT
        cores = models.cpu_capacity()
        slots = min(cores, COMMITTEE_LIMIT)
        needed = sum(required.values())
        too_large = [uid for uid in ids if required[uid] > safe and not reuse]
        parallel = reuse or (len(ids) <= slots and needed <= safe)
        return {
            "available": available,
            "budget": safe,
            "needed": needed,
            "needs": required,
            "limits": {
                uid: {key: row[key] for key in ("context", "answer", "prompt")}
                for uid, row in limits.items()
            },
            "parallel": parallel,
            "sequential": not too_large,
            "tooLarge": too_large,
            "limit": slots,
            "cores": cores,
            "release": "" if reuse else running,
            "reuse": reuse,
        }

    def validate(self, ids, strategy, release):
        plan = self.plan(ids)
        if strategy not in ("parallel", "sequential"):
            raise ValueError("Choose how to run the local models.")
        if plan["release"] != release:
            raise ValueError("The active model changed. Check your selection again.")
        if not plan["sequential"]:
            raise ValueError(
                "One or more models exceed the available RAM budget. Free memory or remove those models."
            )
        if strategy == "parallel" and not plan["parallel"]:
            raise ValueError(
                "The selected models no longer fit together. Choose a consecutive run."
            )
        return plan

    def stop(self):
        with self._guard:
            active = list(self._workers)
        for worker in active:
            worker.stop()

    def run(self, ids, strategy, release, prompt, report, cancelled, *, structured=False):
        # Check again inside the worker before starting any native process.
        plan = self.validate(ids, strategy, release)
        models._cancel(cancelled)
        if plan["release"]:
            self.hub.stop()
        parallel = strategy == "parallel" and len(ids) > 1
        count = len(ids) if parallel else 1
        threads = max(1, min(8, plan["cores"] // count))
        done = 0
        lock = threading.Lock()

        def run_member(index, uid):
            nonlocal done
            slot = index + 1 if parallel else 1
            runtime = None
            result = {"id": uid}
            try:
                models._cancel(cancelled)
                if plan["reuse"]:
                    runtime = self.hub
                    slot = 0
                else:
                    if not parallel and plan["needs"][uid] > budget()[1]:
                        raise ValueError("Available RAM dropped before this model could start.")
                    runtime = models.ModelHub(self.hub.root, worker=slot, threads=threads)
                    with self._guard:
                        models._cancel(cancelled)
                        self._workers.add(runtime)
                    with lock:
                        report(done / len(ids), f"Checking local model {index + 1} of {len(ids)}")
                    runtime.start(uid, cancelled)
                models._cancel(cancelled)
                with lock:
                    report(done / len(ids), f"Local model {index + 1} of {len(ids)} is answering")
                call = Call("llama", runtime.local_key(), cancelled=cancelled, worker=slot)
                text = prompt[uid] if isinstance(prompt, dict) else prompt
                result.update(
                    generation._local_chat(
                        call,
                        "aether-local",
                        text,
                        [],
                        structured=structured,
                        limits=plan["limits"][uid],
                    )
                )
            except (GenerationError, ValueError, RuntimeError) as exc:
                result["error"] = str(exc)[:280] or "Local model could not answer."
            except Exception:
                result["error"] = "Local model could not answer. Check the model and runtime."
            finally:
                if runtime is not None and runtime is not self.hub:
                    runtime.stop()
                    with self._guard:
                        self._workers.discard(runtime)
            with lock:
                done += 1
                report(done / len(ids), f"Finished {done} of {len(ids)} local models")
            return result

        if parallel:
            with ThreadPoolExecutor(max_workers=count, thread_name_prefix="aether-member") as pool:
                pending = [pool.submit(run_member, idx, uid) for idx, uid in enumerate(ids)]
                answers = [item.result() for item in pending]
        else:
            answers = []
            for index, uid in enumerate(ids):
                models._cancel(cancelled)
                answers.append(run_member(index, uid))
        models._cancel(cancelled)
        return {"answers": answers}
