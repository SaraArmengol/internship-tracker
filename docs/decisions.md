# Decision log

Use this for the design document and the AI section of the video.
Write the "My reasoning" parts in your own words.

## 1. Application idea
- Options considered: internship tracker, study planner, travel planner
- AI suggestion: internship tracker
- My decision: internship tracker
- My reasoning: TODO
- One question the app should answer: TODO

## 2. Technology stack
- AI suggestion: Flask + MySQL + local MongoDB
- Alternative to consider: MongoDB Atlas (cloud) instead of local MongoDB
- My decision: TODO
- My reasoning: TODO

## 3. Users
- AI suggestion: one student, or several students
- My decision: one student (just me), no login
- My reasoning: TODO

## 4. Fifth SQL entity
- Problem: with one student, a `student` table would only have one row
- AI suggestion: replace it with `skill` and a `posting_skill` link table
- Alternatives considered: recruiter contacts, follow-up reminders
- My decision: `skill`
- My reasoning: TODO
