"""The app's smoke test and the command line run without a browser."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_app_smoke():
    out = subprocess.run([sys.executable, "app.py", "--smoke"], cwd=ROOT, capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=300)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "smoke test: OK" in out.stdout


def test_cli_builds_files(tmp_path):
    out = subprocess.run([sys.executable, "-m", "ringforge", "examples/channel.ring",
                          "--step", "0.2", "--out", str(tmp_path)],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert out.returncode == 0, out.stderr
    for name in ("channel_metal.stl", "channel_stones.stl", "channel.glb", "channel.png",
                 "channel.ring"):
        assert (tmp_path / name).exists()
    assert "watertight: yes" in out.stdout


def test_cli_reports_recipe_errors(tmp_path):
    bad = tmp_path / "bad.ring"
    bad.write_text("ring widht=3\n")
    out = subprocess.run([sys.executable, "-m", "ringforge", str(bad), "--out", str(tmp_path)],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert out.returncode == 1 and "line 1" in out.stderr
