"""Resolve the Compose bind mount used for the current experiment."""
import json
from pathlib import Path
import sys

backend = json.load(sys.stdin)["services"]["backend"]
source = next(v["source"] for v in backend["volumes"] if v["target"] == "/project/artifacts")
root = Path.cwd().resolve()
directory = Path(source).resolve()
if directory == root or not directory.is_relative_to(root):
    raise SystemExit("Хранилище артефактов должно быть внутри проекта")
print(directory)
