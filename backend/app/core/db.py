from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings


class MainBase(DeclarativeBase):
    pass


class DhakaBase(DeclarativeBase):
    pass


@lru_cache
def engine(target: str):
    database = {"main": settings().main_db, "dhaka": settings().dhaka_db}[target]
    return create_engine(database, pool_pre_ping=True, hide_parameters=True, connect_args={"connect_timeout": 3})


@lru_cache
def sessions(target: str):
    return sessionmaker(engine(target), expire_on_commit=False)


def main_session():
    with sessions("main")() as session:
        yield session
