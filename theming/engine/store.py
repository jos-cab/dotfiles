"""Immutable, content-addressed generations and the `current` link."""
import hashlib
import json
import os
import shutil
from pathlib import Path

from .fsutil import link_atomic, sync_dir, write_atomic

MANIFEST = "manifest.json"


def generation_id(files):
    canonical = json.dumps(files, sort_keys=True, ensure_ascii=True).encode()
    return hashlib.sha256(canonical).hexdigest()[:16]


class Store:
    def __init__(self, paths):
        self.paths = paths

    def current_id(self):
        try:
            return Path(os.readlink(self.paths.current)).name
        except OSError:
            return None

    def read(self, generation):
        root = self.paths.generations / generation
        return {str(p.relative_to(root)): p.read_text(encoding="utf-8")
                for p in sorted(root.rglob("*")) if p.is_file()}

    def manifest(self, generation):
        try:
            text = (self.paths.generations / generation / MANIFEST).read_text(encoding="utf-8")
            return json.loads(text)
        except (OSError, ValueError):
            return {}

    def intact(self, generation, files):
        """Is the stored copy complete and unmodified?"""
        try:
            return self.read(generation) == files
        except (OSError, UnicodeDecodeError):
            return False

    def commit(self, files):
        """Store the files and return their id. Never edits an existing generation."""
        generation = generation_id(files)
        final = self.paths.generations / generation
        if self.intact(generation, files):
            return generation
        self.paths.generations.mkdir(parents=True, exist_ok=True)
        staging = self.paths.generations / ".staging"  # safe: callers hold the lock
        shutil.rmtree(staging, ignore_errors=True)  # our own leftover from a crash
        for name, text in files.items():
            write_atomic(staging / name, text)
        if os.path.lexists(final):  # edited by hand: keep that copy, restore the right content
            number = 1
            while (aside := final.with_name(f"{generation}.modified-{number}")).exists():
                number += 1
            os.rename(final, aside)
        os.rename(staging, final)
        sync_dir(self.paths.generations)
        return generation

    def select(self, generation):
        if generation is None:
            self.paths.current.unlink(missing_ok=True)
        else:
            link_atomic(self.paths.current, f"generations/{generation}")
