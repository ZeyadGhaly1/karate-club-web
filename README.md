# DojoCore — Karate Club Management System

A Flask web application backed by a relational database for managing a Karate Club: member profiles, belt ranks, instructor assignments, subscription renewals, and belt examinations.

## Features
- **Dashboard:** Active members, instructors count, revenue summary, belt test pass rate, and belt rank distribution chart.
- **Persons & Members:** Search, enroll new members, update person profiles, and handle foreign-key safe vs. cascade deletion.
- **Subscriptions & Renewals:** Record membership payments and create linked subscription periods.
- **Belt Examinations:** Record exam results and automatically promote a member's belt rank when passing a higher belt.

## Run Locally (SQL Server)
1. Create and populate the database (`P3 - KarateClub`) and create the functions, stored procedure, and trigger in SQL Server.
2. Create a virtual environment and install dependencies:
   ```bash
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt