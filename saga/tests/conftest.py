import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from saga.models import Base


@pytest.fixture
def sessions(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'sagas.db'}")
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()