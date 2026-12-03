import os
import json
import subprocess
import sys

from sqlalchemy import create_engine, inspect


def test_saga_migration_upgrade_and_downgrade(tmp_path):
    url = f"sqlite:///{tmp_path / 'migration.db'}"
    environment = {**os.environ, "SAGA_DATABASE_URL": url}
    command = [sys.executable, "-m", "alembic", "-c", "saga/alembic.ini"]
    subprocess.run([*command, "upgrade", "head"], env=environment, check=True)
    engine = create_engine(url)
    assert {"saga_executions", "saga_targets", "saga_outbox"} <= set(inspect(engine).get_table_names())
    result = subprocess.run(
        [sys.executable, "-m", "saga.cli", "start", "r1", "10.0.0.1", "correlation-1"],
        env=environment, check=True, capture_output=True, text=True,
    )
    assert json.loads(result.stdout.splitlines()[-1])["status"] == "COMPLETED"
    subprocess.run([*command, "downgrade", "base"], env=environment, check=True)
    assert "saga_executions" not in inspect(engine).get_table_names()
    engine.dispose()