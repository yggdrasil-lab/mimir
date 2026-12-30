#!/usr/bin/env python3
"""Containerized privacy and asset build verification for Mimir Quartz 5."""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
IMAGE_TAG = os.environ.get("MIMIR_TEST_IMAGE", "mimir:t04-privacy-test")
MEMORY_LIMIT = os.environ.get("MIMIR_TEST_MEMORY", "512m")
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


@dataclass(frozen=True)
class BuildResult:
    returncode: int
    stdout: str
    stderr: str
    oom_killed: bool
    files: frozenset[str]


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _create_fixture_vault(root: Path) -> Path:
    sb = root / "second-brain"
    _write_text(
        sb / "04-references/index.md",
        "---\ntitle: Wiki Home\npublish: true\n---\n\nWelcome to [[Public-Note]].\n",
    )
    _write_text(
        sb / "04-references/concepts/Public-Note.md",
        "---\ntitle: Public Note\npublish: true\n---\n\nPublic diagram: ![[public-diagram.png]]\n",
    )
    _write_text(
        sb / "04-references/concepts/Private-Draft.md",
        "---\ntitle: Private Draft\npublish: false\n---\n\nReceipt: ![[private-receipt.png]]\n",
    )
    _write_text(
        sb / "04-references/concepts/Unmarked-Note.md",
        "---\ntitle: Unmarked Note\n---\n\nNo publish flag.\n",
    )
    _write_text(
        sb / "04-references/people/Alex-Tan.md",
        "---\ntitle: Alex Tan\npublish: true\n---\n\nSynthetic person 1001.\n",
    )
    _write_text(
        sb / "04-references/systems/index.md",
        "---\ntitle: Docs Home\n---\n\n![Shot](../../../assets/screenshots/Iris/desktop/01-test.png)\n",
    )
    _write_text(
        sb / "04-references/systems/Iris/Historical/old-note.md",
        "---\ntitle: Old Historical Note\n---\n\nLegacy historical content.\n",
    )
    _write_text(
        sb / "04-references/systems/Gaia/Tasks - Old.md",
        "---\ntitle: Old Tasks Note\n---\n\nLegacy tasks checklist.\n",
    )
    _write_bytes(sb / "assets/public-diagram.png", TINY_PNG)
    _write_bytes(sb / "assets/private-receipt.png", TINY_PNG)
    _write_bytes(sb / "assets/orphan-unreferenced.png", TINY_PNG)
    _write_bytes(sb / "assets/screenshots/Iris/desktop/01-test.png", TINY_PNG)
    return sb


def _run_cmd(args: list[str], timeout: int = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def _build_image() -> None:
    proc = _run_cmd(["docker", "build", "-t", IMAGE_TAG, str(REPO_ROOT)], timeout=600)
    if proc.returncode != 0:
        raise RuntimeError(f"docker build failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")


def _mount_args(sb: Path, mode: str) -> list[str]:
    if mode == "wiki":
        return [
            "-v", f"{sb / '04-references'}:/usr/src/app/content/04-references:ro",
            "-v", f"{sb / 'assets'}:/usr/src/app/content/assets:ro",
        ]
    return [
        "-v", f"{sb / '04-references/systems'}:/usr/src/app/content/04-references/systems:ro",
        "-v", f"{sb / 'assets/screenshots'}:/usr/src/app/content/assets/screenshots:ro",
    ]


def _run_mode_build(sb: Path, out_dir: Path, mode: str) -> BuildResult:
    create_args = [
        "docker", "create", f"--memory={MEMORY_LIMIT}",
        "-e", f"QUARTZ_MODE={mode}",
        "-e", f"BASE_URL={mode}.example.test",
        "-e", f"PAGE_TITLE=Mimir | {mode.title()}",
        *_mount_args(sb, mode),
        IMAGE_TAG, "build-only", "/tmp/quartz-out",
    ]
    created = _run_cmd(create_args, timeout=30)
    if created.returncode != 0:
        raise RuntimeError(f"docker create failed ({mode}): {created.stderr}")
    cid = created.stdout.strip()
    try:
        started = _run_cmd(["docker", "start", "-a", cid], timeout=240)
        inspected = _run_cmd(["docker", "inspect", "--format", "{{json .State.OOMKilled}}", cid], timeout=15)
        oom = json.loads(inspected.stdout.strip()) if inspected.returncode == 0 else False
        files: set[str] = set()
        if started.returncode == 0:
            copied = _run_cmd(["docker", "cp", f"{cid}:/tmp/quartz-out/.", str(out_dir)], timeout=60)
            if copied.returncode != 0:
                raise RuntimeError(f"docker cp failed ({mode}): {copied.stderr}")
            files = {p.relative_to(out_dir).as_posix() for p in out_dir.rglob("*") if p.is_file()}
        return BuildResult(started.returncode, started.stdout, started.stderr, bool(oom), frozenset(files))
    finally:
        _run_cmd(["docker", "rm", "-f", cid], timeout=15)


def _has_filename(files: frozenset[str], target: str) -> bool:
    needle = target.lower()
    return any(Path(rel).name.lower() == needle for rel in files)


def _has_path_fragment(files: frozenset[str], fragment: str) -> bool:
    needle = fragment.lower()
    return any(needle in rel.lower() for rel in files)


class TestMimirQuartz5Privacy(unittest.TestCase):
    _tmpdir: tempfile.TemporaryDirectory[str]
    _sb: Path

    @classmethod
    def setUpClass(cls) -> None:
        if os.environ.get("MIMIR_SKIP_DOCKER_BUILD") != "1":
            _build_image()
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="mimir-t04-fixture-")
        cls._sb = _create_fixture_vault(Path(cls._tmpdir.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def _build_in_temp(self, mode: str) -> tuple[BuildResult, Path]:
        out_dir = Path(self._tmpdir.name) / f"out-{mode}"
        if out_dir.exists():
            shutil.rmtree(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        return _run_mode_build(self._sb, out_dir, mode), out_dir

    def test_wiki_explicit_publish_and_privacy(self) -> None:
        res, out_dir = self._build_in_temp("wiki")
        self.assertFalse(res.oom_killed, f"wiki build OOMKilled at {MEMORY_LIMIT}")
        self.assertEqual(res.returncode, 0, f"wiki build failed:\n{res.stdout}\n{res.stderr}")
        self.assertIn("index.html", res.files)
        self.assertTrue(_has_filename(res.files, "Public-Note.html"), f"missing Public-Note.html: {sorted(res.files)}")
        self.assertTrue(_has_filename(res.files, "public-diagram.png"), f"missing public-diagram.png: {sorted(res.files)}")
        for forbidden in (
            "Private-Draft",
            "Unmarked-Note",
            "Alex-Tan",
            "private-receipt.png",
            "orphan-unreferenced.png",
            "assets/screenshots",
        ):
            self.assertFalse(_has_path_fragment(res.files, forbidden), f"LEAKED {forbidden} in {sorted(res.files)}")
        index_html = (out_dir / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("plausible", index_html.lower())

    def test_docs_includes_screenshots(self) -> None:
        res, out_dir = self._build_in_temp("docs")
        self.assertFalse(res.oom_killed, f"docs build OOMKilled at {MEMORY_LIMIT}")
        self.assertEqual(res.returncode, 0, f"docs build failed:\n{res.stdout}\n{res.stderr}")
        self.assertIn("index.html", res.files)
        self.assertTrue(
            _has_path_fragment(res.files, "assets/screenshots/iris/desktop/01-test.png"),
            f"missing screenshot asset in {sorted(res.files)}",
        )
        index_html = (out_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("assets/screenshots/iris/desktop/01-test.png", index_html.lower())
        for forbidden in ("old-note", "historical", "tasks-"):
            self.assertFalse(_has_path_fragment(res.files, forbidden), f"LEAKED {forbidden} in {sorted(res.files)}")
        self.assertNotIn("plausible", index_html.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
