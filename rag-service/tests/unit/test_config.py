from pathlib import Path

from app.config import ENV_FILE_OPTION, env_file_paths


def test_env_file_paths_uses_explicit_env_file(monkeypatch, tmp_path: Path) -> None:
    first = tmp_path / "first.env"
    second = tmp_path / "second.env"
    monkeypatch.setenv(ENV_FILE_OPTION, f"{first}:{second}")

    assert env_file_paths() == (first, second)


def test_env_file_paths_searches_defaults(monkeypatch) -> None:
    monkeypatch.delenv(ENV_FILE_OPTION, raising=False)

    paths = env_file_paths()

    assert Path.cwd() / ".env" in paths
    assert len(paths) == len(set(paths))

