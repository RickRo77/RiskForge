import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_gitignore_protects_secrets():
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in ("config/project.yaml", ".env", "secrets.txt"):
        assert pattern in gitignore


def test_no_sensitive_files_tracked_in_git():
    result = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True)
    tracked = set(result.stdout.splitlines())
    for forbidden in ("config/project.yaml", ".env", "secrets.txt"):
        assert forbidden not in tracked


def test_dockerfiles_run_as_non_root():
    for name in ("coordinator.Dockerfile", "worker.Dockerfile", "analyzer.Dockerfile"):
        content = (ROOT / "docker" / name).read_text(encoding="utf-8")
        assert "USER 10001:10001" in content
