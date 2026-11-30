"""Application environment configuration."""

import os

from dotenv import load_dotenv

load_dotenv()

MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = os.getenv("MYSQL_PORT", "3306")
MYSQL_DB = os.getenv("MYSQL_DB", "netpulse_db")
MYSQL_USER = os.getenv("MYSQL_USER", "netpulse_user")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "change_me")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}",
)

REPOSITORY_BACKEND = os.getenv("REPOSITORY_BACKEND", "mysql").strip().lower()
if REPOSITORY_BACKEND not in {"mysql", "mongodb"}:
    raise ValueError("REPOSITORY_BACKEND must be 'mysql' or 'mongodb'")

MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
MONGODB_DB_NAME = os.getenv("MONGODB_DB_NAME", "netpulse_db")
DEVICES_COLLECTION = os.getenv("DEVICES_COLLECTION", "devices")
ALERTS_COLLECTION = os.getenv("ALERTS_COLLECTION", "alerts")
