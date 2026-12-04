# Internship Tracker

CS4400 Phase IV project. Planned stack: Flask, MySQL and MongoDB.
**Status: setup only. The schema, seed data and application are not built yet.**

## Requirements
Python 3.13, MySQL 9.5, MongoDB 8.0

## Setup so far
1. From this folder, create the Python environment and install the packages:

   ```bash
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

2. Run `sql/00_create_database.sql` in MySQL Workbench with your own password
   in place of `CHANGE_ME`. Do not save the password in the file.
3. Copy `.env.example` to `.env` and put the same password in `.env`.
4. Download MongoDB Community 8.0.38 for macOS (Apple silicon) from
   https://fastdl.mongodb.org/osx/mongodb-macos-arm64-8.0.38.tgz, unpack it in
   this folder, and create the data folder with `mkdir -p mongo-data`.
   Start it in its own terminal and leave it running (Ctrl+C stops it):

   ```bash
   ./mongodb-macos-aarch64--8.0.38/bin/mongod --dbpath mongo-data --bind_ip 127.0.0.1 --port 27017
   ```
5. Check both connections:

   ```bash
   .venv/bin/python check_setup.py
   ```

## Where things go
| Folder | Contents |
|---|---|
| `sql/` | MySQL setup (schema and seed data to come) |
| `nosql/` | MongoDB seed data and index scripts (to come) |
| `app/` | Flask backend and frontend (to come) |
| `docs/` | Decision log (design document to come) |
