-- Run once in MySQL Workbench as an administrator.
-- Replace CHANGE_ME in the Workbench tab only; do not save your password here.
CREATE DATABASE IF NOT EXISTS internship_tracker
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

-- The app gets its own login, limited to this one database.
CREATE USER 'tracker_app'@'localhost' IDENTIFIED BY 'CHANGE_ME';
GRANT ALL PRIVILEGES ON internship_tracker.* TO 'tracker_app'@'localhost';
