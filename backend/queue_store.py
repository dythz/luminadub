"""Atomic queue journal. Active tasks are restored as pending after a crash."""
import json
import os
import re
from pathlib import Path


class QueueStore:
    def __init__(self, root, filename=".queue.json"):
        self.root = Path(root).resolve()
        self.path = self.root / filename

    def save(self, jobs):
        self.root.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as handle:
            json.dump({"schema": 1, "jobs": jobs}, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        temp.replace(self.path)

    def load(self):
        if not self.path.exists():
            return []
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if data.get("schema") != 1 or not isinstance(data.get("jobs"), list):
            raise ValueError("Fila salva inválida")
        result, seen = [], set()
        for job in data["jobs"]:
            if not isinstance(job, dict) or not isinstance(job.get("config_overrides", {}), dict) or not isinstance(job.get("session_id"), str) or not 1 <= len(job["session_id"]) <= 256:
                raise ValueError("Item inválido na fila salva")
            pid = job.get("project_id", "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", pid) or pid in seen:
                continue
            folder = (self.root / pid).resolve()
            if not folder.is_relative_to(self.root) or not folder.is_dir() or (folder / "cancelled.json").exists():
                continue
            task = job.get("config_overrides", {}).get("_studio_task", {})
            if task:
                from studio import validate_task
                validate_task(task)
            if task.get("id") and (folder / (".studio-cancel-" + str(task["id"]) + ".json")).exists():
                continue
            # A terminal event may have been persisted to state just before a crash.
            if not job.get("config_overrides", {}).get("_studio_task"):
                state = folder / "state.json"
                try:
                    if "merge" in json.loads(state.read_text(encoding="utf-8")).get("completed_stages", []):
                        continue
                except (OSError, ValueError):
                    pass
            seen.add(pid)
            result.append(job)
        return result
