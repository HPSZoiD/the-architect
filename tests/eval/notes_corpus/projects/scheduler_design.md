# Persistent Scheduler Design
Uses APScheduler with SQLAlchemyJobStore backed by SQLite at ~/.architect/jobs.sqlite.
Jobs are executed via module-level runner function _reminder_job_runner.
Windows desktop notifications dispatched via PowerShell BurntToast or balloon fallback.