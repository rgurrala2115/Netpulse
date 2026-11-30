"""MongoDB client and database lifecycle helpers."""

from functools import lru_cache

from pymongo import MongoClient
from pymongo.database import Database

from app.config import MONGODB_DB_NAME, MONGODB_URI


@lru_cache(maxsize=1)
def get_mongo_client() -> MongoClient:
	return MongoClient(MONGODB_URI, tz_aware=True, serverSelectionTimeoutMS=5000)


def get_db() -> Database:
	return get_mongo_client()[MONGODB_DB_NAME]


def close_mongo_client() -> None:
	if get_mongo_client.cache_info().currsize:
		get_mongo_client().close()
		get_mongo_client.cache_clear()