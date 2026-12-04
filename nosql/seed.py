"""Fill MongoDB with sample interview notes and activity logs.

Run after the MySQL sample data (sql/01_schema.sql, then sql/02_seed.sql):
it reads applications and interviews from MySQL so both databases agree.
Safe to run again: it empties both collections first.

    .venv/bin/python nosql/seed.py
"""
import os
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

import pymysql
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def at(day, hour):
    """A UTC datetime on the given date at the given hour."""
    return datetime.combine(day, time(hour), tzinfo=timezone.utc)


# Notes for past interviews, keyed by MySQL interview_id. The fields differ from
# note to note on purpose: that is why notes live in MongoDB and not in a table.
NOTES = {
    1: {"rating": 3, "tags": ["recruiter-screen", "behavioral"],
        "questions": ["Why risk analysis?", "Walk me through your resume"],
        "tips": "Have a clear story for why finance."},
    2: {"rating": 4, "tags": ["recruiter-screen", "statistics"],
        "questions": ["What is a p-value?", "Favorite class and why"]},
    3: {"rating": 2, "tags": ["python", "statistics", "data-structures"],
        "coding_problem": {"title": "Rolling average of stock prices", "language": "Python", "solved": False},
        "tips": "Practice sliding-window problems."},
    4: {"rating": 5, "tags": ["recruiter-screen", "aws"],
        "questions": ["Have you used any cloud services?"],
        "interviewers": ["Recruiter"]},
    5: {"rating": 4, "tags": ["python", "aws", "system-design"],
        "coding_problem": {"title": "Design a URL shortener", "language": "Python", "solved": True},
        "questions": ["How would you scale the database?"]},
    6: {"rating": 5, "tags": ["behavioral"],
        "questions": ["Tell me about a team conflict", "A time you missed a deadline"],
        "salary_discussed": {"hourly": 46, "housing_stipend": True}},
    7: {"rating": 2, "tags": ["data-structures", "c++"],
        "coding_problem": {"title": "Shortest path on a grid", "language": "C++", "solved": False},
        "tips": "Review BFS and Dijkstra."},
    8: {"rating": 4, "tags": ["recruiter-screen", "sql"],
        "questions": ["Rate your SQL from 1 to 10"]},
    9: {"rating": 5, "tags": ["behavioral", "sql", "resume"],
        "questions": ["Explain a dashboard you built", "Who was your audience?"],
        "interviewers": ["Analytics manager", "Senior analyst"]},
    10: {"rating": 4, "tags": ["recruiter-screen", "behavioral"],
         "questions": ["Why New York?"]},
    12: {"rating": 3, "tags": ["react", "take-home"],
         "take_home": {"task": "Build a filterable product list", "hours_spent": 5},
         "tips": "They cared about accessibility."},
    13: {"rating": 3, "tags": ["recruiter-screen", "sql"],
         "questions": ["What is an index?", "When would you denormalize?"]},
    14: {"rating": 4, "tags": ["recruiter-screen", "behavioral"],
         "questions": ["What project are you proudest of?"]},
    15: {"rating": 4, "tags": ["sql", "data-structures", "python"],
         "coding_problem": {"title": "Top 3 customers per region", "language": "SQL", "solved": True},
         "tips": "Window functions came up again."},
    16: {"rating": 4, "tags": ["recruiter-screen", "python", "statistics"],
         "questions": ["Explain overfitting to a non-technical person"]},
}


def read_mysql():
    connection = pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "tracker_app"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE", "internship_tracker"),
        cursorclass=pymysql.cursors.DictCursor,
    )
    with connection, connection.cursor() as cursor:
        cursor.execute("""
            SELECT a.application_id, a.applied_on, a.status, p.company_id
            FROM application a JOIN posting p ON p.posting_id = a.posting_id
            ORDER BY a.application_id""")
        applications = cursor.fetchall()
        cursor.execute("""
            SELECT interview_id, application_id, scheduled_on, round_number, interview_type
            FROM interview ORDER BY application_id, round_number""")
        interviews = cursor.fetchall()
    return applications, interviews


def build_documents(applications, interviews):
    today = datetime.now(timezone.utc)
    notes, events = [], []
    by_application = {}
    for interview in interviews:
        by_application.setdefault(interview["application_id"], []).append(interview)

    for app in applications:
        app_id, applied = app["application_id"], app["applied_on"]
        rounds = by_application.get(app_id, [])
        events.append({"application_id": app_id, "ts": at(applied, 9), "type": "applied"})

        status = "Applied"
        for interview in rounds:
            scheduled_at = max(at(applied, 12) + timedelta(days=1),
                               at(interview["scheduled_on"], 12) - timedelta(days=7))
            events.append({
                "application_id": app_id, "ts": scheduled_at, "type": "interview_scheduled",
                "interview_id": interview["interview_id"], "round": interview["round_number"],
                "interview_type": interview["interview_type"],
                "scheduled_on": at(interview["scheduled_on"], 0),
            })
            if status == "Applied":
                events.append({"application_id": app_id, "ts": scheduled_at + timedelta(minutes=1),
                               "type": "status_change", "from": "Applied", "to": "Interview"})
                status = "Interview"

            note = NOTES.get(interview["interview_id"])
            if note:
                written_at = at(interview["scheduled_on"], 20)
                notes.append({"interview_id": interview["interview_id"], "application_id": app_id,
                              "company_id": app["company_id"], "written_at": written_at, **note})
                events.append({"application_id": app_id, "ts": written_at, "type": "note_added",
                               "interview_id": interview["interview_id"]})

        if app["status"] in ("Offer", "Rejected"):
            last_day = rounds[-1]["scheduled_on"] if rounds else applied + timedelta(days=9)
            events.append({"application_id": app_id, "ts": at(last_day, 15) + timedelta(days=5),
                           "type": "status_change", "from": status, "to": app["status"]})
        elif app["status"] == "Applied" and at(applied, 9) + timedelta(days=14) < today:
            # No answer after two weeks: I followed up.
            events.append({"application_id": app_id, "ts": at(applied, 10) + timedelta(days=14),
                           "type": "follow_up", "channel": "email"})
    return notes, events


def main():
    applications, interviews = read_mysql()
    if not applications:
        raise SystemExit("MySQL has no applications. Run sql/01_schema.sql and sql/02_seed.sql first.")
    notes, events = build_documents(applications, interviews)

    with MongoClient(os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")) as client:
        db = client[os.getenv("MONGO_DATABASE", "internship_tracker")]
        db.interview_notes.delete_many({})
        db.activity_log.delete_many({})
        db.interview_notes.insert_many(notes)
        db.activity_log.insert_many(events)
        print(f"interview_notes: {db.interview_notes.count_documents({})} documents")
        print(f"activity_log:    {db.activity_log.count_documents({})} documents")


if __name__ == "__main__":
    main()
