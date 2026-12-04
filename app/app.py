"""Internship tracker: the Flask web app.

Start it from the project folder (MySQL and MongoDB must be running):

    .venv/bin/python app/app.py

then open http://127.0.0.1:5001
"""
from datetime import date, datetime, time, timezone

import pymysql
from flask import Flask, abort, flash, redirect, render_template, request, url_for

from db import log_event, mongo, mysql, query, query_one

app = Flask(__name__)
app.secret_key = "local-only"  # needed for flash messages; the app runs only on this computer

STATUSES = ["Applied", "Interview", "Offer", "Rejected"]
INTERVIEW_TYPES = ["Phone", "Technical", "Behavioral"]
# Note fields the notes form edits. Other fields (coding problems, salary details...)
# can exist on a note too; the form shows them but leaves them as they are.
NOTE_FORM_FIELDS = ["rating", "tags", "questions", "tips"]


@app.route("/")
def home():
    return redirect(url_for("postings"))


# ---------- Postings ----------

@app.route("/postings")
def postings():
    """All postings, with search and filters chosen by the user.
    Uses posting + company + skill + posting_skill + application."""
    search = request.args.get("q", "").strip()
    skill_id = request.args.get("skill", "")
    location = request.args.get("location", "")
    show = request.args.get("show", "all")  # all, open (not applied yet) or applied

    where, params = [], []
    if search:
        where.append("(p.title LIKE %s OR c.name LIKE %s)")
        params += [f"%{search}%", f"%{search}%"]
    if skill_id:
        where.append("EXISTS (SELECT 1 FROM posting_skill x WHERE x.posting_id = p.posting_id AND x.skill_id = %s)")
        params.append(skill_id)
    if location:
        where.append("p.location = %s")
        params.append(location)
    if show == "open":
        where.append("a.application_id IS NULL")
    elif show == "applied":
        where.append("a.application_id IS NOT NULL")

    rows = query(f"""
        SELECT p.posting_id, p.title, p.location, p.salary_per_hour, p.deadline,
               c.name AS company, a.application_id, a.status,
               GROUP_CONCAT(s.name ORDER BY s.name SEPARATOR ', ') AS skills
        FROM posting p
        JOIN company c ON c.company_id = p.company_id
        LEFT JOIN application a ON a.posting_id = p.posting_id
        LEFT JOIN posting_skill ps ON ps.posting_id = p.posting_id
        LEFT JOIN skill s ON s.skill_id = ps.skill_id
        {"WHERE " + " AND ".join(where) if where else ""}
        GROUP BY p.posting_id, c.name, a.application_id, a.status
        ORDER BY p.deadline IS NULL, p.deadline DESC""", params)

    return render_template(
        "postings.html", postings=rows, today=date.today(),
        skills=query("SELECT skill_id, name FROM skill ORDER BY name"),
        locations=[r["location"] for r in query("SELECT DISTINCT location FROM posting ORDER BY location")],
        filters={"q": search, "skill": skill_id, "location": location, "show": show},
    )


@app.post("/postings/<int:posting_id>/apply")
def apply(posting_id):
    """Create an application (MySQL) and start its timeline (MongoDB)."""
    try:
        with mysql() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO application (posting_id) VALUES (%s)", (posting_id,))
            application_id = cursor.lastrowid
            connection.commit()
    except pymysql.IntegrityError:
        flash("You have already applied to this posting.")
        return redirect(url_for("postings"))
    log_event(application_id, "applied")
    flash("Application added.")
    return redirect(url_for("application_detail", application_id=application_id))


# ---------- Applications ----------

@app.route("/applications")
def applications():
    """My applications, filtered by status and a date range.
    Uses application + posting + company + interview."""
    status = request.args.get("status", "")
    date_from = request.args.get("from", "")
    date_to = request.args.get("to", "")

    where, params = [], []
    if status in STATUSES:
        where.append("a.status = %s")
        params.append(status)
    if date_from:
        where.append("a.applied_on >= %s")
        params.append(date_from)
    if date_to:
        where.append("a.applied_on <= %s")
        params.append(date_to)

    rows = query(f"""
        SELECT a.application_id, a.applied_on, a.status, p.title, p.location, c.name AS company,
               COUNT(i.interview_id) AS interviews
        FROM application a
        JOIN posting p ON p.posting_id = a.posting_id
        JOIN company c ON c.company_id = p.company_id
        LEFT JOIN interview i ON i.application_id = a.application_id
        {"WHERE " + " AND ".join(where) if where else ""}
        GROUP BY a.application_id, p.title, p.location, c.name
        ORDER BY a.applied_on DESC""", params)

    return render_template("applications.html", applications=rows, statuses=STATUSES,
                           filters={"status": status, "from": date_from, "to": date_to})


@app.route("/applications/<int:application_id>")
def application_detail(application_id):
    """One application: details and interviews from MySQL, timeline from MongoDB."""
    application = query_one("""
        SELECT a.application_id, a.applied_on, a.status, p.posting_id, p.title, p.location,
               p.salary_per_hour, p.deadline, c.name AS company, c.industry, c.city,
               GROUP_CONCAT(s.name ORDER BY s.name SEPARATOR ', ') AS skills
        FROM application a
        JOIN posting p ON p.posting_id = a.posting_id
        JOIN company c ON c.company_id = p.company_id
        LEFT JOIN posting_skill ps ON ps.posting_id = p.posting_id
        LEFT JOIN skill s ON s.skill_id = ps.skill_id
        WHERE a.application_id = %s
        GROUP BY a.application_id""", (application_id,))
    if application is None:
        abort(404)

    interviews = query("""
        SELECT interview_id, scheduled_on, round_number, interview_type
        FROM interview WHERE application_id = %s ORDER BY round_number""", (application_id,))
    # Which of these interviews already have notes in MongoDB.
    noted = set(mongo.interview_notes.distinct(
        "interview_id", {"interview_id": {"$in": [i["interview_id"] for i in interviews]}}))

    # Access pattern 1: one application's timeline, newest first.
    # Served by the index {application_id: 1, ts: -1} on activity_log.
    timeline = list(mongo.activity_log.find({"application_id": application_id}).sort("ts", -1))

    return render_template("application_detail.html", app_row=application, interviews=interviews,
                           timeline=timeline, statuses=STATUSES, today=date.today(),
                           noted=noted, interview_types=INTERVIEW_TYPES)


@app.post("/applications/<int:application_id>/status")
def update_status(application_id):
    """Change an application's status (MySQL) and log the change (MongoDB)."""
    new_status = request.form.get("status")
    if new_status not in STATUSES:
        abort(400)
    current = query_one("SELECT status FROM application WHERE application_id = %s", (application_id,))
    if current is None:
        abort(404)
    if current["status"] != new_status:
        with mysql() as connection, connection.cursor() as cursor:
            cursor.execute("UPDATE application SET status = %s WHERE application_id = %s",
                           (new_status, application_id))
            connection.commit()
        log_event(application_id, "status_change", **{"from": current["status"], "to": new_status})
        flash(f"Status changed to {new_status}.")
    return redirect(url_for("application_detail", application_id=application_id))


@app.post("/applications/<int:application_id>/delete")
def delete_application(application_id):
    """Delete an application everywhere: MySQL (its interviews go with it) and MongoDB."""
    with mysql() as connection, connection.cursor() as cursor:
        deleted = cursor.execute("DELETE FROM application WHERE application_id = %s", (application_id,))
        connection.commit()
    if not deleted:
        abort(404)
    mongo.activity_log.delete_many({"application_id": application_id})
    mongo.interview_notes.delete_many({"application_id": application_id})
    flash("Application deleted.")
    return redirect(url_for("applications"))


# ---------- Interviews ----------

@app.post("/applications/<int:application_id>/interviews")
def add_interview(application_id):
    """Add the next interview round (MySQL) and log it (MongoDB).
    The first interview also moves the application from Applied to Interview."""
    interview_type = request.form.get("interview_type")
    if interview_type not in INTERVIEW_TYPES:
        abort(400)
    try:
        scheduled_on = date.fromisoformat(request.form.get("scheduled_on", ""))
    except ValueError:
        flash("Pick a date for the interview.")
        return redirect(url_for("application_detail", application_id=application_id))
    current = query_one("SELECT status FROM application WHERE application_id = %s", (application_id,))
    if current is None:
        abort(404)

    moved_to_interview = current["status"] == "Applied"
    with mysql() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT COALESCE(MAX(round_number), 0) + 1 AS next_round "
                       "FROM interview WHERE application_id = %s", (application_id,))
        round_number = cursor.fetchone()["next_round"]
        cursor.execute("INSERT INTO interview (application_id, scheduled_on, round_number, interview_type) "
                       "VALUES (%s, %s, %s, %s)", (application_id, scheduled_on, round_number, interview_type))
        interview_id = cursor.lastrowid
        if moved_to_interview:
            cursor.execute("UPDATE application SET status = 'Interview' WHERE application_id = %s",
                           (application_id,))
        connection.commit()

    log_event(application_id, "interview_scheduled", interview_id=interview_id, round=round_number,
              interview_type=interview_type, scheduled_on=datetime.combine(scheduled_on, time()))
    if moved_to_interview:
        log_event(application_id, "status_change", **{"from": "Applied", "to": "Interview"})
    flash(f"Round {round_number} added.")
    return redirect(url_for("application_detail", application_id=application_id))


# ---------- Interview notes (MongoDB) ----------

@app.route("/interviews/<int:interview_id>/notes", methods=["GET", "POST"])
def interview_notes(interview_id):
    """Read or write the notes for one interview. The interview itself is in MySQL;
    the notes are a MongoDB document whose fields can differ from note to note."""
    interview = query_one("""
        SELECT i.interview_id, i.scheduled_on, i.round_number, i.interview_type,
               a.application_id, p.title, c.company_id, c.name AS company
        FROM interview i
        JOIN application a ON a.application_id = i.application_id
        JOIN posting p ON p.posting_id = a.posting_id
        JOIN company c ON c.company_id = p.company_id
        WHERE i.interview_id = %s""", (interview_id,))
    if interview is None:
        abort(404)
    note = mongo.interview_notes.find_one({"interview_id": interview_id})

    if request.method == "POST":
        form = request.form
        values = {}
        if form.get("rating") in {"1", "2", "3", "4", "5"}:
            values["rating"] = int(form["rating"])
        tags = sorted({t.strip().lower() for t in form.get("tags", "").split(",") if t.strip()})
        if tags:
            values["tags"] = tags
        questions = [q.strip() for q in form.get("questions", "").splitlines() if q.strip()]
        if questions:
            values["questions"] = questions
        if form.get("tips", "").strip():
            values["tips"] = form["tips"].strip()

        # Only fields with a value are stored; a field left empty is removed.
        update = {"$set": {**values, "application_id": interview["application_id"],
                           "company_id": interview["company_id"],
                           "written_at": datetime.now(timezone.utc)}}
        emptied = [field for field in NOTE_FORM_FIELDS if field not in values]
        if emptied:
            update["$unset"] = {field: "" for field in emptied}
        mongo.interview_notes.update_one({"interview_id": interview_id}, update, upsert=True)

        log_event(interview["application_id"], "note_added" if note is None else "note_updated",
                  interview_id=interview_id)
        flash("Notes saved.")
        return redirect(url_for("interview_notes", interview_id=interview_id))

    hidden = {"_id", "interview_id", "application_id", "company_id", "written_at", *NOTE_FORM_FIELDS}
    other_fields = {k: v for k, v in (note or {}).items() if k not in hidden}
    return render_template("interview_notes.html", interview=interview, note=note or {},
                           other_fields=other_fields)


@app.route("/notes")
def notes():
    """All interview notes, optionally only those with one tag, newest first.
    Notes come from MongoDB; posting and company names are added from MySQL."""
    tag = request.args.get("tag", "")
    # Access pattern 2: notes with a given tag, newest first.
    # Served by the index {tags: 1, written_at: -1} on interview_notes.
    found = list(mongo.interview_notes.find({"tags": tag} if tag else {}).sort("written_at", -1))

    details = {}
    if found:
        ids = [n["interview_id"] for n in found]
        rows = query(f"""
            SELECT i.interview_id, i.round_number, i.interview_type, a.application_id,
                   p.title, c.name AS company
            FROM interview i
            JOIN application a ON a.application_id = i.application_id
            JOIN posting p ON p.posting_id = a.posting_id
            JOIN company c ON c.company_id = p.company_id
            WHERE i.interview_id IN ({", ".join(["%s"] * len(ids))})""", ids)
        details = {r["interview_id"]: r for r in rows}

    return render_template("notes.html", notes=found, details=details, tag=tag,
                           tags=sorted(mongo.interview_notes.distinct("tags")))


# ---------- Template helpers ----------

@app.template_filter("event_text")
def event_text(event):
    """A readable sentence for one timeline event."""
    kind = event["type"]
    if kind == "applied":
        return "Applied"
    if kind == "status_change":
        return f"Status changed from {event['from']} to {event['to']}"
    if kind == "interview_scheduled":
        return (f"Round {event['round']} {event['interview_type'].lower()} interview scheduled "
                f"for {event['scheduled_on']:%b %d}")
    if kind == "note_added":
        return "Interview notes written"
    if kind == "note_updated":
        return "Interview notes updated"
    if kind == "follow_up":
        return f"Followed up by {event.get('channel', 'email')}"
    return kind.replace("_", " ").capitalize()


if __name__ == "__main__":
    app.run(debug=True, port=5001)  # 5001 because macOS uses port 5000 for AirPlay
