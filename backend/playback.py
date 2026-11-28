"""Playback state lives beside the environment, independent of localhost ports."""
import json
import math
import os
import re
import time
from pathlib import Path
from threading import Lock


class PlaybackStore:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = Lock()

    def _read(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def all(self):
        with self.lock:
            return self._read()

    def remove_many(self, ids):
        with self.lock:
            state = self._read()
            for pid in ids:
                state.pop(pid, None)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
            os.replace(temp, self.path)

    def update(self, pid, data):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", pid):
            raise ValueError("Invalid project")
        if not isinstance(data, dict):
            raise ValueError("Invalid playback state")
        values = {}
        for key in ("position", "duration"):
            if key in data:
                value = data[key]
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 604800:
                    raise ValueError("Invalid playback time")
                values[key] = round(value, 3)
        if "completed" in data:
            if not isinstance(data["completed"], bool):
                raise ValueError("Invalid completion")
            values["completed"] = data["completed"]
        with self.lock:
            all_state = self._read()
            state = {"position": 0, "duration": 0, "completed": False, **all_state.get(pid, {}), **values, "updated": time.time()}
            if state["duration"]:
                state["position"] = min(state["position"], state["duration"])
            all_state[pid] = state
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(".tmp")
            with temp.open("w", encoding="utf-8") as output:
                json.dump(all_state, output, ensure_ascii=False)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temp, self.path)
            return state
