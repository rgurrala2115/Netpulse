"""Command-line entry point for onboarding and compensation recovery."""

import argparse
import json
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import DATABASE_URL
from saga.models import SagaExecution
from saga.orchestrator import TargetOnboardingSaga


def main():
    parser = argparse.ArgumentParser(description="Manage standalone onboarding sagas")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start")
    start.add_argument("target_id")
    start.add_argument("ip_address")
    start.add_argument("correlation_id")
    for name in ("status", "resume"):
        command = commands.add_parser(name)
        command.add_argument("saga_id")
    args = parser.parse_args()
    engine = create_engine(os.getenv("SAGA_DATABASE_URL", DATABASE_URL), pool_pre_ping=True)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    orchestrator = TargetOnboardingSaga(sessions)
    try:
        if args.command == "start":
            saga_id = orchestrator.start(
                {"target_id": args.target_id, "ip_address": args.ip_address}, args.correlation_id,
            )
        else:
            saga_id = args.saga_id
            if args.command == "resume":
                orchestrator.resume_failed_compensation(saga_id)
        with sessions() as session:
            execution = session.get(SagaExecution, saga_id)
            if execution is None:
                parser.error("saga not found")
            print(json.dumps({
                "saga_id": saga_id, "status": execution.status,
                "current_step": execution.current_step, "error_reason": execution.error_reason,
            }))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()