"""Check that Python can reach both databases. Reads settings; changes nothing."""
import os
import sys
from pathlib import Path

try:
    import pymysql
    from dotenv import load_dotenv
    from pymongo import MongoClient
except ImportError as error:
    sys.exit(f"Missing package: {error.name}. Run: python -m pip install -r requirements.txt")

load_dotenv(Path(__file__).with_name(".env"))


def check_mysql():
    connection = pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "tracker_app"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "internship_tracker"),
        connect_timeout=5,
    )
    with connection, connection.cursor() as cursor:
        cursor.execute("SELECT VERSION()")
        return cursor.fetchone()[0]


def check_mongodb():
    uri = os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
    with MongoClient(uri, serverSelectionTimeoutMS=3000) as client:
        return client.server_info()["version"]


failed = False
for name, check in (("MySQL", check_mysql), ("MongoDB", check_mongodb)):
    try:
        print(f"OK    {name} {check()}")
    except Exception as error:
        failed = True
        print(f"FAIL  {name}: {error}")
sys.exit(1 if failed else 0)
