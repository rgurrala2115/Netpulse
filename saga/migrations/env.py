import os

from alembic import context
from sqlalchemy import create_engine, pool

from app.config import DATABASE_URL
from saga.models import Base

database_url = os.getenv("SAGA_DATABASE_URL", DATABASE_URL)


def run_migrations_offline():
    context.configure(
        url=database_url, target_metadata=Base.metadata,
        literal_binds=True, version_table="saga_alembic_version",
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    engine = create_engine(database_url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=Base.metadata,
            version_table="saga_alembic_version",
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()