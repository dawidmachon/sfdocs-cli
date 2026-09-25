"""Output store for dumps: directory layout, manifest, resume."""
from __future__ import annotations

import json
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


class DumpStore:
    """Writes markdown files under root and tracks status in manifest.json."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.root / "manifest.json"
        self.manifest: dict[str, str] = {}
        if self.manifest_path.exists():
            self.manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        self.manifest = {k: (v if isinstance(v, str) else f"fail_{v}")
                         for k, v in self.manifest.items()}
        self._lock = threading.Lock()

    # -- status -------------------------------------------------------------

    def status(self, rel_path: str) -> str:
        return self.manifest.get(rel_path, "")

    def is_done(self, rel_path: str) -> bool:
        if self.manifest.get(rel_path, "").startswith("ok"):
            return True
        f = self.root / rel_path
        return f.exists() and f.stat().st_size > 0

    def mark(self, rel_path: str, status: str):
        with self._lock:
            self.manifest[rel_path] = status

    def flush(self):
        self.manifest_path.write_text(
            json.dumps(self.manifest, indent=0, sort_keys=True), encoding="utf-8")

    # -- writing ------------------------------------------------------------

    def write(self, rel_path: str, text: str) -> Path:
        dest = self.root / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8", newline="\n")
        return dest

    # -- parallel runner ------------------------------------------------------

    def run_jobs(self, jobs, label: str, workers: int = 8,
                 retry_passes: int = 2, cooldown: int = 60, progress_every: int = 100):
        """jobs: list of (rel_path, callable->status_str). Resumable + retry passes."""
        todo = [(sp, fn) for sp, fn in jobs if not self.is_done(sp)]
        print(f"[{label}] {len(jobs)} pages, {len(jobs) - len(todo)} already done, "
              f"{len(todo)} to fetch ({workers} workers)", flush=True)
        stats: Counter = Counter()
        if not todo:
            return stats

        def work(item):
            sp, fn = item
            try:
                status = fn()
            except Exception as e:  # noqa: BLE001
                status = "fail_" + repr(e)[:60]
            self.mark(sp, status)
            return status

        pending = todo
        for pass_no in range(1, retry_passes + 1):
            failed, done = [], 0
            with ThreadPoolExecutor(max_workers=workers) as ex:
                for status in ex.map(work, pending):
                    stats[status] += 1
                    done += 1
                    if not status.startswith(("ok", "no_", "skip")):
                        failed.append(None)
                    if done % progress_every == 0 or done == len(pending):
                        print(f"[{label}]   pass{pass_no} {done}/{len(pending)}  {dict(stats)}",
                              flush=True)
            pending_len = len(failed)
            if not pending_len:
                break
            if pass_no < retry_passes:
                print(f"[{label}]   {pending_len} failed -> cooling down {cooldown}s, retrying",
                      flush=True)
                time.sleep(cooldown)
            # rebuild failed list by re-checking manifest (work() already marked them)
            pending = [(sp, fn) for sp, fn in todo
                       if self.manifest.get(sp, "").startswith("fail")]
        self.flush()
        # final truth from the manifest (a page may fail pass 1 and succeed
        # pass 2 - live counters above intentionally show the journey)
        from collections import Counter as _C
        return _C(self.manifest.get(sp, "unknown") for sp, _ in todo)

    def summary(self) -> dict:
        return dict(Counter(v.split("_")[0] for v in self.manifest.values()))
