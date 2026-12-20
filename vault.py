"""Filesystem operations rooted at a single trusted vault directory."""

import hashlib
import json
import os
import secrets
import stat
from contextlib import contextmanager
from pathlib import Path
from threading import RLock

TEXT = {".md", ".canvas", ".base"}
DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY


def revision(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Vault:
    def __init__(self, root, excluded=(), limit=8 * 1024 * 1024):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir() or self.root == Path("/"):
            raise ValueError("Choose a vault directory")
        self.excluded = {p.strip("/").casefold() for p in excluded if p}
        self.limit = limit
        # A single writer also serializes operations spanning multiple paths.
        self.lock = RLock()

    def parts(self, path):
        parts = path.split("/")
        for index, name in enumerate(parts):
            if (
                not name
                or name.startswith(".")
                or name.endswith((" ", "."))
                or any(c in '\\:*?"<>|' or ord(c) < 32 for c in name)
                or "/".join(parts[: index + 1]).casefold() in self.excluded
            ):
                raise ValueError("Restricted or invalid vault path")
        return parts

    @contextmanager
    def parent(self, path, create=False):
        *parents, name = self.parts(path)
        fd = os.open(self.root, DIRECTORY)
        try:
            for folder in parents:
                if create:
                    try:
                        os.mkdir(folder, dir_fd=fd)
                    except FileExistsError:
                        pass
                child = os.open(folder, DIRECTORY, dir_fd=fd)
                os.close(fd)
                fd = child
            yield fd, name
        finally:
            os.close(fd)

    def read(self, path):
        with (
            self.parent(path) as (fd, name),
            os.fdopen(
                os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd),
                "rb",
            ) as file,
        ):
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Only individual regular files are supported")
            data = file.read(self.limit + 1)
            if len(data) > self.limit:
                raise ValueError("File exceeds configured size limit")
            return data

    def check(self, path, expected):
        if revision(self.read(path)) != expected:
            raise ValueError("Revision changed. Read the current file before editing.")

    def write(self, path, data, expected=None):
        if len(data) > self.limit:
            raise ValueError("File exceeds configured size limit")
        if path.lower().endswith(".canvas"):
            canvas = json.loads(data)
            if not isinstance(canvas, dict) or not all(
                isinstance(canvas.get(k, []), list) for k in ("nodes", "edges")
            ):
                raise ValueError("Invalid Canvas structure")
        with self.lock, self.parent(path, create=expected is None) as (fd, name):
            temp = ".mcp-" + secrets.token_hex(16)
            with os.fdopen(
                os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd),
                "wb",
            ) as file:
                try:
                    file.write(data)
                    file.flush()
                    os.fsync(file.fileno())
                    if expected is None:
                        try:
                            os.link(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
                        except FileExistsError:
                            if self.read(path) != data:
                                raise ValueError("Destination exists") from None
                    else:
                        self.check(path, expected)
                        os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
                    os.fsync(fd)
                finally:
                    try:
                        os.unlink(temp, dir_fd=fd)
                    except FileNotFoundError:
                        pass
        return {"path": path, "revision": revision(data), "wikilink": f"[[{path}]]"}

    def entries(self, folder="", recursive=True):
        if folder:
            self.parts(folder)
        with self.parent(folder + "/list" if folder else "list") as (fd, _):
            for name in sorted(os.listdir(fd)):
                path = f"{folder}/{name}" if folder else name
                try:
                    self.parts(path)
                    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                except (ValueError, FileNotFoundError):
                    continue
                if stat.S_ISDIR(info.st_mode):
                    yield path + "/"
                    if recursive:
                        yield from self.entries(path)
                elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                    yield path

    def move(self, path, destination, expected):
        with self.lock, self.parent(path) as (src, name):
            self.check(path, expected)
            with self.parent(destination, create=True) as (dst, target):
                os.link(
                    name, target, src_dir_fd=src, dst_dir_fd=dst, follow_symlinks=False
                )
                try:
                    os.unlink(name, dir_fd=src)
                except OSError:
                    os.unlink(target, dir_fd=dst)
                    raise
        return {"path": destination, "revision": expected}
