"""Regression test for the operational rebuild entry point.

The CLI used to assume the API had already created the write schema. That made
`python -m app.rebuild` fail on a fresh checkout with "no such table:
write_customers". A recovery tool must work even when nothing was started yet.
"""

from __future__ import annotations

from sqlalchemy import create_engine, inspect

from app.config import get_settings
from app.rebuild import main


def test_rebuild_cli_initializes_fresh_databases(
    tmp_path, monkeypatch, capsys
) -> None:
    write_path = tmp_path / "write.db"
    read_path = tmp_path / "read.db"
    write_url = f"sqlite:///{write_path}"
    read_url = f"sqlite:///{read_path}"

    monkeypatch.setenv("WRITE_DATABASE_URL", write_url)
    monkeypatch.setenv("READ_DATABASE_URL", read_url)
    monkeypatch.setenv("PROJECTIONS_ENABLED", "true")
    get_settings.cache_clear()
    try:
        main()
    finally:
        get_settings.cache_clear()

    output = capsys.readouterr().out
    assert "Rebuilt read model from 0 write aggregate(s)." in output
    assert write_url in output
    assert read_url in output

    for url, prefix in ((write_url, "write_"), (read_url, "read_")):
        engine = create_engine(url)
        try:
            tables = set(inspect(engine).get_table_names())
        finally:
            engine.dispose()
        assert any(table.startswith(prefix) for table in tables)
