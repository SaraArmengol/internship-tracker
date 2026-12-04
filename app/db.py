"""Connections to MySQL and MongoDB, used by every page of the app."""
import os
from datetime import datetime, timezone

import pymysql
from dotenv import load_dotenv
from pymongo import MongoClient

# Read the settings (host, user, password...) from the .env file in the project folder.
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

# MongoDB: one client for the whole app.
mongo_client = MongoClient(os.getenv("MONGO_URI"))
mongo = mongo_client[os.getenv("MONGO_DATABASE")]


def mysql():
    """Open a new MySQL connection. Rows come back as dictionaries, e.g. row["title"]."""
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST"),
        port=int(os.getenv("MYSQL_PORT")),
        user=os.getenv("MYSQL_USER"),
        password=os.getenv("MYSQL_PASSWORD"),
        database=os.getenv("MYSQL_DATABASE"),
        cursorclass=pymysql.cursors.DictCursor,
    )


def query(sql, params=()):
    """Run a SELECT and return all the rows."""
    connection = mysql()
    cursor = connection.cursor()
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    connection.close()
    return rows


def query_one(sql, params=()):
    """Run a SELECT and return only the first row (or None if there is none)."""
    rows = query(sql, params)
    if rows:
        return rows[0]
    return None


def insert(sql, params=()):
    """Run an INSERT, save it, and return the id of the new row."""
    connection = mysql()
    cursor = connection.cursor()
    cursor.execute(sql, params)
    connection.commit()
    new_id = cursor.lastrowid
    connection.close()
    return new_id


def change(sql, params=()):
    """Run an UPDATE or DELETE, save it, and return how many rows it changed."""
    connection = mysql()
    cursor = connection.cursor()
    rows_changed = cursor.execute(sql, params)
    connection.commit()
    connection.close()
    return rows_changed


def log_event(application_id, event):
    """Add one event to an application's timeline in MongoDB.
    event is a dictionary, e.g. {"type": "applied"}."""
    event["application_id"] = application_id
    event["ts"] = datetime.now(timezone.utc)
    mongo.activity_log.insert_one(event)
