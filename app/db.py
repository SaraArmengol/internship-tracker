"""Connections to MySQL and MongoDB, shared by every page of the app."""
import os
from datetime import datetime, timezone
from pathlib import Path

import pymysql
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

_mongo_client = MongoClient(os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"))
mongo = _mongo_client[os.getenv("MONGO_DATABASE", "internship_tracker")]


def mysql():
    """A new MySQL connection. Rows come back as dictionaries."""
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "tracker_app"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "internship_tracker"),
        cursorclass=pymysql.cursors.DictCursor,
    )


def query(sql, params=()):
    """Run a SELECT and return all rows."""
    with mysql() as connection, connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def query_one(sql, params=()):
    """Run a SELECT and return the first row, or None."""
    rows = query(sql, params)
    return rows[0] if rows else None


def log_event(application_id, event_type, **fields):
    """Add an event to an application's timeline in MongoDB."""
    mongo.activity_log.insert_one({
        "application_id": application_id,
        "ts": datetime.now(timezone.utc),
        "type": event_type,
        **fields,
    })
