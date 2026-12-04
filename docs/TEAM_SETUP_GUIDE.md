# Team setup guide: GitHub and Jira evidence for Assessment 1

The rubric marks GitHub (5) and Jira (5) on **real** team activity: regular commits by
every member and sprints that were actually used. Do these steps as a team. Each
person should commit and move tickets from their own account.

## 1. GitHub (one evening)

1. Aasish (Project Manager) creates a repo called `soilwatch` and adds every member and the tutor as collaborators.
2. Push the starter skeleton to `main`: README, `.gitignore`, `requirements.txt`, `schema.sql`.
   Then create `develop`: `git checkout -b develop && git push -u origin develop`.
3. Protect `main` and `develop` (Settings → Branches): require a pull request with 1 approval.
4. Each owner brings in their own module on a feature branch, from their own account:

| Owner | Branch | Files |
|---|---|---|
| Sonam Dechen (Database) | `feature/SW-4-schema` | `schema.sql`, `schema_mysql.sql`, `soilwatch/db.py`, `seed.py` |
| Resham Bista (IoT) | `feature/SW-5-simulator` | `simulator/`, `firmware/` |
| Resham Bista (IoT) | `feature/SW-7-ingestion` | `soilwatch/ingestion.py`, `soilwatch/alerts.py` |
| Sonam Dechen (Database) | `feature/SW-10-auth` | `soilwatch/auth.py`, `templates/login.html` |
| Nitesh Neupane (Dashboard) | `feature/SW-11-dashboard` | `soilwatch/routes.py`, `templates/`, `static/` |
| Aasish Chaulagain (PM, Test/QA) | `feature/SW-13-tests` | `tests/` |

5. Put the Jira key at the start of each commit message (`SW-7 Reject duplicate message IDs`).
   Commit in small steps as you read and understand each file. Don't push one giant commit.
6. Another member reviews each PR and leaves a real comment before merging into `develop`.
   Merge `develop` into `main` for the demo.
7. Screenshots for the report: **Insights → Contributors**, **Commits** list, **Network graph**
   (shows the branches) and one reviewed PR.

## 2. Jira (30 minutes)

1. Create a **Scrum** project named SoilWatch with key **SW**.
2. Import `docs/jira_backlog_import.csv` (Settings → System → External system import → CSV).
   Map `Sprint` to Sprint, `Story Points` to Story point estimate, and `Assignee` to each real member.
   If the CSV import isn't available on your plan, create the issues by hand from the CSV.
3. Create sprints SW Sprint 1 to 5 (two weeks each). Start Sprint 1, move its tickets
   through To Do → In Progress → Done, and complete it. Then do the same for Sprint 2.
4. Connect GitHub (Apps → GitHub for Jira) so commits with `SW-x` show on each ticket.
5. Screenshots for the report: **Backlog**, **Board**, **Sprint report / Burndown**,
   and one ticket showing its linked commits.

## 3. Demo script (10 minutes, 2.5 minutes each)

| Time | Speaker | Content |
|---|---|---|
| 0:00–1:15 | Aasish Chaulagain | Scope of Iteration 1, milestones met, Jira sprint report |
| 1:15–3:45 | Resham Bista | Simulator and ingestion: `--backfill`, then a rejected bad key, then the outage and buffer flush |
| 3:45–6:15 | Nitesh Neupane | Log in, zone cards, `--force-dry z3` live, banner and alert, history chart |
| 6:15–8:45 | Sonam Dechen | ERD → schema, versioned calibration and thresholds, site-based access (404 test) |
| 8:45–10:00 | Aasish Chaulagain | `pytest -v` (32 pass), GitHub contributors and PRs, remaining work |

Before class, run `python seed.py --reset` and `python simulator/controller_sim.py --backfill 24`
so the charts already have data.
