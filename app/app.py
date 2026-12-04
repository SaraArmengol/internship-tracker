"""Internship tracker: the Flask web app.

Start it from the project folder (MySQL and MongoDB must be running):

    .venv/bin/python app/app.py

then open http://127.0.0.1:5001
"""
from datetime import date, datetime, timezone

import plotly.graph_objects as go
import pymysql
from flask import Flask, abort, flash, redirect, render_template, request

from db import change, insert, log_event, mongo, query, query_one

app = Flask(__name__)
app.secret_key = "local-only"  # needed for flash messages; the app only runs on this computer

STATUSES = ["Applied", "Interview", "Offer", "Rejected"]
INTERVIEW_TYPES = ["Phone", "Technical", "Behavioral"]

# When the user leaves a date filter empty, we use these dates, which mean "all time".
FIRST_DAY = "2000-01-01"
LAST_DAY = "2100-12-31"


@app.route("/")
def home():
    return redirect("/dashboard")


# =====================================================================
# Postings
# =====================================================================

@app.route("/postings")
def postings():
    """All postings, with a search box and filters.
    Tables: posting, company, application, posting_skill, skill."""
    # What the user picked in the filter form ("" means "not picked").
    search = request.args.get("q", "")
    skill_id = request.args.get("skill", "")
    location = request.args.get("location", "")
    not_applied = request.args.get("not_applied", "")

    # Each line of the WHERE checks one filter.
    # "%s = ''" is true when that filter is empty, so the line lets every posting through.
    rows = query("""
        SELECT p.posting_id, p.title, p.location, p.salary_per_hour, p.deadline,
               c.name AS company, a.application_id, a.status,
               GROUP_CONCAT(s.name ORDER BY s.name SEPARATOR ', ') AS skills
        FROM posting p
        JOIN company c ON c.company_id = p.company_id
        LEFT JOIN application a ON a.posting_id = p.posting_id
        LEFT JOIN posting_skill ps ON ps.posting_id = p.posting_id
        LEFT JOIN skill s ON s.skill_id = ps.skill_id
        WHERE (%s = '' OR p.title LIKE %s OR c.name LIKE %s)
          AND (%s = '' OR p.location = %s)
          AND (%s = '' OR p.posting_id IN (SELECT posting_id FROM posting_skill WHERE skill_id = %s))
          AND (%s = '' OR a.application_id IS NULL)
        GROUP BY p.posting_id, c.name, a.application_id, a.status
        ORDER BY p.deadline IS NULL, p.deadline DESC""",
        (search, "%" + search + "%", "%" + search + "%",
         location, location,
         skill_id, skill_id,
         not_applied))

    # The dropdown choices also come from the database.
    skills = query("SELECT skill_id, name FROM skill ORDER BY name")
    locations = query("SELECT DISTINCT location FROM posting ORDER BY location")

    return render_template("postings.html", postings=rows, skills=skills, locations=locations,
                           today=date.today(), search=search, skill_id=skill_id,
                           location=location, not_applied=not_applied)


@app.route("/postings/<int:posting_id>/apply", methods=["POST"])
def apply(posting_id):
    """Apply to a posting: a new row in MySQL and a first timeline event in MongoDB."""
    try:
        application_id = insert("INSERT INTO application (posting_id) VALUES (%s)", (posting_id,))
    except pymysql.IntegrityError:
        # The table allows only one application per posting.
        flash("You have already applied to this posting.")
        return redirect("/postings")

    log_event(application_id, {"type": "applied"})
    flash("Application added.")
    return redirect(f"/applications/{application_id}")


# =====================================================================
# Applications
# =====================================================================

@app.route("/applications")
def applications():
    """My applications, filtered by status and by a date range.
    Tables: application, posting, company, interview."""
    status = request.args.get("status", "")
    date_from = request.args.get("from", "")
    date_to = request.args.get("to", "")

    rows = query("""
        SELECT a.application_id, a.applied_on, a.status, p.title, p.location,
               c.name AS company, COUNT(i.interview_id) AS interviews
        FROM application a
        JOIN posting p ON p.posting_id = a.posting_id
        JOIN company c ON c.company_id = p.company_id
        LEFT JOIN interview i ON i.application_id = a.application_id
        WHERE (%s = '' OR a.status = %s)
          AND a.applied_on BETWEEN %s AND %s
        GROUP BY a.application_id, p.title, p.location, c.name
        ORDER BY a.applied_on DESC""",
        (status, status, date_from or FIRST_DAY, date_to or LAST_DAY))

    return render_template("applications.html", applications=rows, statuses=STATUSES,
                           status=status, date_from=date_from, date_to=date_to)


@app.route("/applications/<int:application_id>")
def application_detail(application_id):
    """One application: details and interviews from MySQL, timeline from MongoDB."""
    application = query_one("""
        SELECT a.application_id, a.applied_on, a.status, p.title, p.location,
               p.salary_per_hour, p.deadline, c.name AS company, c.industry
        FROM application a
        JOIN posting p ON p.posting_id = a.posting_id
        JOIN company c ON c.company_id = p.company_id
        WHERE a.application_id = %s""", (application_id,))
    if application is None:
        abort(404)

    skills = query("""
        SELECT s.name
        FROM application a
        JOIN posting_skill ps ON ps.posting_id = a.posting_id
        JOIN skill s ON s.skill_id = ps.skill_id
        WHERE a.application_id = %s
        ORDER BY s.name""", (application_id,))

    interviews = query("""
        SELECT interview_id, scheduled_on, round_number, interview_type
        FROM interview
        WHERE application_id = %s
        ORDER BY round_number""", (application_id,))

    # Which interviews already have notes in MongoDB.
    interviews_with_notes = []
    for note in mongo.interview_notes.find({"application_id": application_id}):
        interviews_with_notes.append(note["interview_id"])

    # MongoDB access pattern 1: one application's timeline, newest first.
    # The index {application_id: 1, ts: -1} on activity_log makes this fast.
    timeline = mongo.activity_log.find({"application_id": application_id}).sort("ts", -1)

    return render_template("application_detail.html", app_row=application, skills=skills,
                           interviews=interviews, interviews_with_notes=interviews_with_notes,
                           timeline=list(timeline), statuses=STATUSES,
                           interview_types=INTERVIEW_TYPES, today=date.today())


@app.route("/applications/<int:application_id>/status", methods=["POST"])
def update_status(application_id):
    """Change an application's status in MySQL and record the change in MongoDB."""
    new_status = request.form["status"]
    if new_status not in STATUSES:
        abort(400)

    old = query_one("SELECT status FROM application WHERE application_id = %s", (application_id,))
    if old is None:
        abort(404)

    if old["status"] != new_status:
        change("UPDATE application SET status = %s WHERE application_id = %s",
               (new_status, application_id))
        log_event(application_id, {"type": "status_change", "from": old["status"], "to": new_status})
        flash("Status changed to " + new_status + ".")

    return redirect(f"/applications/{application_id}")


@app.route("/applications/<int:application_id>/delete", methods=["POST"])
def delete_application(application_id):
    """Delete an application from MySQL (its interviews go with it, ON DELETE CASCADE)
    and its timeline and notes from MongoDB, so the two databases stay in sync."""
    deleted = change("DELETE FROM application WHERE application_id = %s", (application_id,))
    if deleted == 0:
        abort(404)

    mongo.activity_log.delete_many({"application_id": application_id})
    mongo.interview_notes.delete_many({"application_id": application_id})
    flash("Application deleted.")
    return redirect("/applications")


# =====================================================================
# Interviews
# =====================================================================

@app.route("/applications/<int:application_id>/interviews", methods=["POST"])
def add_interview(application_id):
    """Add the next interview round. The first interview also changes the status
    from Applied to Interview."""
    interview_type = request.form["interview_type"]
    if interview_type not in INTERVIEW_TYPES:
        abort(400)
    try:
        scheduled_on = datetime.strptime(request.form["scheduled_on"], "%Y-%m-%d")
    except ValueError:
        flash("Pick a date for the interview.")
        return redirect(f"/applications/{application_id}")

    application = query_one("SELECT status FROM application WHERE application_id = %s",
                            (application_id,))
    if application is None:
        abort(404)

    # The new round number is the number of interviews so far, plus one.
    count = query_one("SELECT COUNT(*) AS n FROM interview WHERE application_id = %s",
                      (application_id,))
    round_number = count["n"] + 1

    interview_id = insert("""
        INSERT INTO interview (application_id, scheduled_on, round_number, interview_type)
        VALUES (%s, %s, %s, %s)""", (application_id, scheduled_on, round_number, interview_type))
    log_event(application_id, {"type": "interview_scheduled", "interview_id": interview_id,
                               "round": round_number, "interview_type": interview_type,
                               "scheduled_on": scheduled_on})

    if application["status"] == "Applied":
        change("UPDATE application SET status = 'Interview' WHERE application_id = %s",
               (application_id,))
        log_event(application_id, {"type": "status_change", "from": "Applied", "to": "Interview"})

    flash("Round " + str(round_number) + " added.")
    return redirect(f"/applications/{application_id}")


# =====================================================================
# Interview notes (MongoDB)
# =====================================================================

@app.route("/interviews/<int:interview_id>/notes", methods=["GET", "POST"])
def interview_notes(interview_id):
    """Show and save the notes for one interview.
    The interview is a row in MySQL; its notes are a document in MongoDB."""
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

    old_note = mongo.interview_notes.find_one({"interview_id": interview_id})

    if request.method == "POST":
        # Tags: "SQL, behavioral" -> ["sql", "behavioral"]
        tags = []
        for tag in request.form["tags"].split(","):
            tag = tag.strip().lower()
            if tag != "" and tag not in tags:
                tags.append(tag)

        # Questions: one per line in the text box.
        questions = []
        for line in request.form["questions"].splitlines():
            if line.strip() != "":
                questions.append(line.strip())

        rating = None
        if request.form["rating"] != "":
            rating = int(request.form["rating"])

        # Update the note if it exists, or create it if not ("upsert").
        # $set only changes these fields, so extra fields a note already has
        # (like a coding problem) are kept.
        mongo.interview_notes.update_one(
            {"interview_id": interview_id},
            {"$set": {
                "application_id": interview["application_id"],
                "company_id": interview["company_id"],
                "written_at": datetime.now(timezone.utc),
                "rating": rating,
                "tags": tags,
                "questions": questions,
                "tips": request.form["tips"].strip(),
            }},
            upsert=True)

        if old_note is None:
            log_event(interview["application_id"], {"type": "note_added", "interview_id": interview_id})
        else:
            log_event(interview["application_id"], {"type": "note_updated", "interview_id": interview_id})
        flash("Notes saved.")
        return redirect(f"/interviews/{interview_id}/notes")

    if old_note is None:
        old_note = {}
    return render_template("interview_notes.html", interview=interview, note=old_note)


@app.route("/notes")
def notes():
    """All interview notes, newest first, or only the ones with the tag the user clicked."""
    tag = request.args.get("tag", "")

    # MongoDB access pattern 2: notes with a given tag, newest first.
    # The index {tags: 1, written_at: -1} on interview_notes makes this fast.
    if tag == "":
        found = mongo.interview_notes.find().sort("written_at", -1)
    else:
        found = mongo.interview_notes.find({"tags": tag}).sort("written_at", -1)

    # Add the company and posting name to each note, from MySQL.
    notes_list = []
    for note in found:
        note["info"] = query_one("""
            SELECT i.round_number, i.interview_type, p.title, c.name AS company
            FROM interview i
            JOIN application a ON a.application_id = i.application_id
            JOIN posting p ON p.posting_id = a.posting_id
            JOIN company c ON c.company_id = p.company_id
            WHERE i.interview_id = %s""", (note["interview_id"],))
        notes_list.append(note)

    all_tags = sorted(mongo.interview_notes.distinct("tags"))
    return render_template("notes.html", notes=notes_list, tag=tag, all_tags=all_tags)


# =====================================================================
# Dashboard
# =====================================================================

# Colors for the four statuses (checked to stay distinguishable for color-blind readers).
STATUS_COLORS = {"Applied": "#257de0", "Interview": "#f47230", "Offer": "#00b894", "Rejected": "#f2a600"}


def chart_to_html(figure, height):
    """Give a Plotly chart a clean look and turn it into HTML for the page."""
    figure.update_layout(template="simple_white", height=height,
                         margin=dict(l=10, r=10, t=30, b=30),
                         legend=dict(orientation="h", y=1.1, traceorder="normal"))
    # The page loads the Plotly library once (in dashboard.html), so it is not included here.
    return figure.to_html(full_html=False, include_plotlyjs=False,
                          config={"displayModeBar": False, "responsive": True})


@app.route("/dashboard")
def dashboard():
    """Numbers and charts. The same filters (date range + industry) apply to everything."""
    date_from = request.args.get("from", "")
    date_to = request.args.get("to", "")
    industry = request.args.get("industry", "")

    # These three values go into every MySQL query below, for the WHERE line
    #   a.applied_on BETWEEN %s AND %s AND (%s = '' OR c.industry = %s)
    start = date_from or FIRST_DAY
    end = date_to or LAST_DAY

    # ---- Number tiles (MySQL: application + posting + company) ----
    totals = query_one("""
        SELECT COUNT(*) AS applications,
               SUM(CASE WHEN a.status = 'Offer' THEN 1 ELSE 0 END) AS offers,
               SUM(CASE WHEN a.status IN ('Interview', 'Offer') THEN 1 ELSE 0 END) AS active
        FROM application a
        JOIN posting p ON p.posting_id = a.posting_id
        JOIN company c ON c.company_id = p.company_id
        WHERE a.applied_on BETWEEN %s AND %s AND (%s = '' OR c.industry = %s)""",
        (start, end, industry, industry))

    # ---- Chart 1: status of my applications by industry (MySQL, 3 tables, GROUP BY) ----
    rows = query("""
        SELECT c.industry, a.status, COUNT(*) AS total
        FROM application a
        JOIN posting p ON p.posting_id = a.posting_id
        JOIN company c ON c.company_id = p.company_id
        WHERE a.applied_on BETWEEN %s AND %s AND (%s = '' OR c.industry = %s)
        GROUP BY c.industry, a.status
        ORDER BY c.industry""",
        (start, end, industry, industry))
    figure = go.Figure()
    for status in STATUSES:  # one bar segment per status
        industries = []
        totals_for_status = []
        for row in rows:
            if row["status"] == status:
                industries.append(row["industry"])
                totals_for_status.append(row["total"])
        figure.add_trace(go.Bar(name=status, x=totals_for_status, y=industries, orientation="h",
                                marker_color=STATUS_COLORS[status]))
    figure.update_layout(barmode="stack", xaxis_title="Applications")
    status_chart = chart_to_html(figure, 320)

    # ---- Chart 2: skills the postings I applied to ask for (MySQL, 5 tables) ----
    skill_rows = query("""
        SELECT s.name AS skill, COUNT(*) AS total
        FROM application a
        JOIN posting p ON p.posting_id = a.posting_id
        JOIN company c ON c.company_id = p.company_id
        JOIN posting_skill ps ON ps.posting_id = p.posting_id
        JOIN skill s ON s.skill_id = ps.skill_id
        WHERE a.applied_on BETWEEN %s AND %s AND (%s = '' OR c.industry = %s)
        GROUP BY s.name
        ORDER BY total DESC, s.name
        LIMIT 8""",
        (start, end, industry, industry))
    figure = go.Figure(go.Bar(x=[r["total"] for r in skill_rows], y=[r["skill"] for r in skill_rows],
                              orientation="h", marker_color="#257de0"))
    figure.update_layout(xaxis_title="Applications", yaxis_autorange="reversed")
    skills_chart = chart_to_html(figure, 320)

    # ---- Table: company ranking (MySQL, 3 tables, ranked) ----
    ranking = query("""
        SELECT c.name AS company, c.industry,
               COUNT(*) AS applications,
               SUM(CASE WHEN a.status IN ('Interview', 'Offer') THEN 1 ELSE 0 END) AS active,
               SUM(CASE WHEN a.status = 'Offer' THEN 1 ELSE 0 END) AS offers
        FROM application a
        JOIN posting p ON p.posting_id = a.posting_id
        JOIN company c ON c.company_id = p.company_id
        WHERE a.applied_on BETWEEN %s AND %s AND (%s = '' OR c.industry = %s)
        GROUP BY c.name, c.industry
        ORDER BY offers DESC, active DESC, applications DESC, c.name""",
        (start, end, industry, industry))

    # ---- MongoDB charts: first ask MySQL which applications match the filters ----
    matching = query("""
        SELECT a.application_id
        FROM application a
        JOIN posting p ON p.posting_id = a.posting_id
        JOIN company c ON c.company_id = p.company_id
        WHERE a.applied_on BETWEEN %s AND %s AND (%s = '' OR c.industry = %s)""",
        (start, end, industry, industry))
    ids = [row["application_id"] for row in matching]

    # ---- Chart 3: my activity per month (MongoDB aggregation on activity_log) ----
    months = list(mongo.activity_log.aggregate([
        {"$match": {"application_id": {"$in": ids}}},
        {"$group": {"_id": {"$dateToString": {"format": "%Y-%m", "date": "$ts"}},
                    "events": {"$sum": 1}}},
        {"$sort": {"_id": 1}},
    ]))
    figure = go.Figure(go.Bar(x=[m["_id"] for m in months], y=[m["events"] for m in months],
                              marker_color="#257de0"))
    figure.update_layout(xaxis_title="Month", yaxis_title="Timeline events", xaxis_type="category")
    activity_chart = chart_to_html(figure, 300)

    # ---- Chart 4: most common topics in my interview notes (MongoDB aggregation) ----
    tags = list(mongo.interview_notes.aggregate([
        {"$match": {"application_id": {"$in": ids}}},
        {"$unwind": "$tags"},  # one copy of the note per tag
        {"$group": {"_id": "$tags", "notes": {"$sum": 1}, "avg_rating": {"$avg": "$rating"}}},
        {"$sort": {"notes": -1, "_id": 1}},
    ]))
    figure = go.Figure(go.Bar(x=[t["notes"] for t in tags], y=[t["_id"] for t in tags],
                              orientation="h", marker_color="#257de0"))
    figure.update_layout(xaxis_title="Notes", yaxis_autorange="reversed")
    tags_chart = chart_to_html(figure, 360)

    all_industries = query("SELECT DISTINCT industry FROM company ORDER BY industry")
    return render_template("dashboard.html", date_from=date_from, date_to=date_to,
                           industry=industry, all_industries=all_industries, totals=totals,
                           status_chart=status_chart, skills_chart=skills_chart, ranking=ranking,
                           activity_chart=activity_chart, tags_chart=tags_chart, tags=tags,
                           skill_rows=skill_rows, months=months)


if __name__ == "__main__":
    app.run(debug=True, port=5001)  # port 5001, because macOS already uses 5000
