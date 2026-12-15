"""Authenticated local snapshots of fully opened projects."""

import gzip
from hashlib import file_digest, sha256
import hmac
import io
import os
from pathlib import Path
import pickle
import stat
import sys
from tempfile import gettempdir
import zlib

from .project import atomic_write


_DIGEST_SIZE = sha256().digest_size
_MAX_BYTES = 256 * 1024 * 1024


def _is_local(path, kind):
    info = path.lstat()
    return (kind(info.st_mode)
            and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            and (os.name == "nt" or (info.st_uid == os.getuid() and not info.st_mode & 0o077)))


def _cache_directory():
    temp = Path(gettempdir()).resolve()
    if os.name == "nt":
        app_data = os.environ.get("LOCALAPPDATA")
        if not app_data or not temp.is_relative_to(Path(app_data).resolve()):
            raise OSError("Project startup cache requires the user's local temp directory")
    name = "gba-tool-projects" if os.name == "nt" else f"gba-tool-projects-{os.getuid()}"
    directory = temp / name
    directory.mkdir(mode=0o700, exist_ok=True)
    if not _is_local(directory, stat.S_ISDIR):
        raise OSError("Project startup cache directory is not private")
    return directory


def _secret(directory):
    path = directory / "key"
    if not path.exists():
        try:
            atomic_write(path, os.urandom(_DIGEST_SIZE))
        except FileExistsError:
            pass  # Another editor initialized the same cache.
    if not _is_local(path, stat.S_ISREG):
        raise OSError("Project startup cache key is not private")
    with path.open("rb") as stream:
        key = stream.read(_DIGEST_SIZE + 1)
    if len(key) != _DIGEST_SIZE:
        raise OSError("Invalid project startup cache key")
    return key


def _tool_digest():
    package = Path(__file__).resolve().parent
    root = package.parents[1]
    artifacts = root / "artifacts"
    files = (*package.rglob("*"), *(root / "references").rglob("*"),
             *artifacts.glob("*.json"), *(artifacts / "build-inputs").rglob("*"))
    digest = sha256(sys.version.encode())
    for path in sorted(files):
        if path.is_file() and "__pycache__" not in path.parts:
            digest.update(os.fsencode(path.relative_to(root)) + b"\0")
            with path.open("rb") as stream:
                digest.update(file_digest(stream, "sha256").digest())
    return digest.digest()


class ProjectOpenCache:
    def __init__(self, path, secret, identity):
        self.path = path
        self.secret = secret
        self.identity = identity

    @classmethod
    def create(cls, directory, source_digest, journal_digest):
        try:
            # macOS exposes the same temp folder under /var and /private/var.
            project = sha256(os.fsencode(os.path.normcase(Path(directory).resolve()))).digest()
            folder = _cache_directory()
            identity = project + source_digest + journal_digest + _tool_digest()
            return cls(folder / f"{project.hex()}.bin", _secret(folder), identity)
        except (OSError, ValueError):
            return None

    def _signature(self, body):
        mac = hmac.new(self.secret, self.identity, "sha256")
        mac.update(body)
        return mac.digest()

    def load(self):
        try:
            if not _is_local(self.path, stat.S_ISREG):
                return None
            with self.path.open("rb") as stream:
                size = os.fstat(stream.fileno()).st_size
                if not 2 * _DIGEST_SIZE < size <= _MAX_BYTES:
                    return None
                signature = stream.read(_DIGEST_SIZE)
                body = stream.read(size - _DIGEST_SIZE)
            if (len(body) != size - _DIGEST_SIZE
                    or not hmac.compare_digest(signature, self._signature(body))):
                return None
            # Only snapshots written by this local editor are deserialized.
            buffer = io.BytesIO(body)
            buffer.seek(_DIGEST_SIZE)
            with gzip.GzipFile(fileobj=buffer) as stream:
                project = pickle.load(stream)
            if sha256(project.rom.data).digest() == body[:_DIGEST_SIZE]:
                return project
        except (OSError, pickle.PickleError, EOFError, ImportError, AttributeError, ValueError,
                RecursionError, zlib.error):
            pass
        return None

    def save(self, project, working_digest):
        try:
            buffer = io.BytesIO()
            buffer.write(working_digest)
            with gzip.GzipFile(fileobj=buffer, mode="wb", compresslevel=1, mtime=0) as stream:
                pickle.dump(project, stream, protocol=pickle.HIGHEST_PROTOCOL)
            body = buffer.getvalue()
            if len(body) <= _MAX_BYTES - _DIGEST_SIZE:
                atomic_write(self.path, self._signature(body) + body, replace=True)
        except (OSError, pickle.PickleError, TypeError, AttributeError, ValueError, RecursionError):
            pass
