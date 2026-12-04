"""Create the two MongoDB indexes and show what each one changes.

For each index, the same query runs twice: once WITHOUT the index and once WITH it.
MongoDB's explain() tells us the plan it used and how many documents it had to read.
The results are printed and also saved to docs/index-results.md.
Run it after nosql/seed.py:

    .venv/bin/python nosql/indexes.py
"""
import os

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
mongo = MongoClient(os.getenv("MONGO_URI"))[os.getenv("MONGO_DATABASE")]


def explain(collection, query_filter, sort_field):
    """Run the query with explain() and return the numbers we care about."""
    result = collection.find(query_filter).sort(sort_field, -1).explain()

    # The plan has a top stage and a stage under it, e.g. "SORT > COLLSCAN" or "FETCH > IXSCAN".
    plan = result["queryPlanner"]["winningPlan"]
    stages = plan["stage"]
    if "inputStage" in plan:
        stages = stages + " > " + plan["inputStage"]["stage"]

    stats = result["executionStats"]
    return {
        "plan": stages,
        "returned": stats["nReturned"],
        "docs_examined": stats["totalDocsExamined"],
        "keys_examined": stats["totalKeysExamined"],
    }


def table_row(label, numbers):
    """One line of the results table, in Markdown."""
    return (f"| {label} | {numbers['plan']} | {numbers['returned']} | "
            f"{numbers['docs_examined']} | {numbers['keys_examined']} |")


report = ["# MongoDB index results", "",
          "Made by `nosql/indexes.py` from the current sample data.", ""]
table_header = ["| | Plan | Returned | Documents examined | Index keys examined |",
                "|---|---|---|---|---|"]


# ---------------------------------------------------------------------
# Index 1 on activity_log: {application_id: 1, ts: -1}
# Access pattern: show one application's timeline, newest event first.
# (Used on the application page of the app.)
# ---------------------------------------------------------------------
log = mongo.activity_log
if "application_timeline" in log.index_information():
    log.drop_index("application_timeline")  # start without the index

before = explain(log, {"application_id": 7}, "ts")
log.create_index([("application_id", 1), ("ts", -1)], name="application_timeline")
after = explain(log, {"application_id": 7}, "ts")

report += ["## `activity_log`: `{application_id: 1, ts: -1}`", "",
           "- Access pattern: show one application's timeline, newest event first",
           "- Query: `find({application_id: 7}).sort({ts: -1})`",
           f"- Documents in the collection: {log.count_documents({})}", ""]
report += table_header
report += [table_row("Without index", before), table_row("With index", after), ""]


# ---------------------------------------------------------------------
# Index 2 on interview_notes: {tags: 1, written_at: -1}
# Access pattern: find the notes with one tag, newest first.
# tags is a list, so MongoDB makes one index entry per tag (a "multikey" index).
# (Used on the Interview notes page when you click a tag.)
# ---------------------------------------------------------------------
notes = mongo.interview_notes
if "notes_by_tag" in notes.index_information():
    notes.drop_index("notes_by_tag")

before = explain(notes, {"tags": "sql"}, "written_at")
notes.create_index([("tags", 1), ("written_at", -1)], name="notes_by_tag")
after = explain(notes, {"tags": "sql"}, "written_at")

report += ["## `interview_notes`: `{tags: 1, written_at: -1}`", "",
           "- Access pattern: find the notes with a given tag, newest first",
           "- Query: `find({tags: \"sql\"}).sort({written_at: -1})`",
           f"- Documents in the collection: {notes.count_documents({})}", ""]
report += table_header
report += [table_row("Without index", before), table_row("With index", after), ""]


# Print the results and save them for the design document.
text = "\n".join(report)
print(text)
results_file = os.path.join(os.path.dirname(__file__), "..", "docs", "index-results.md")
with open(results_file, "w") as f:
    f.write(text)
