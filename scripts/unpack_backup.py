"""Validate archive paths and extract only ordinary files and directories."""
import sys
import tarfile
from pathlib import Path, PurePosixPath

archive, output, kind = sys.argv[1:]
expected = {"postgres.dump", "artifacts.tar.gz", "models.txt", "observation.txt", "SHA256SUMS"}
with tarfile.open(archive, "r:gz") as stream:
    members = stream.getmembers()
    if kind == "outer" and (len(members) != len(expected) or {member.name for member in members} != expected):
        raise SystemExit("Неполный архив")
    for member in members:
        target = PurePosixPath(member.name)
        if target.is_absolute() or ".." in target.parts or not (member.isfile() or member.isdir()):
            raise SystemExit(f"Недопустимый путь или тип файла: {member.name}")
        if kind == "outer" and not member.isfile():
            raise SystemExit("Ожидаются только обычные файлы")
        # Store with safe ownership and modes under the receiving user's umask.
        path = Path(output, target)
        if member.isdir():
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            with stream.extractfile(member) as source, path.open("xb") as destination:
                import shutil
                shutil.copyfileobj(source, destination)
