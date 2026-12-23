# ADR-0003: Synchronous SQLAlchemy 2.x + Psycopg 3 for Transactional Core

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
The prompt specifies using asynchronous DB operations only where appropriate and avoiding unnecessary async complexity in transactional execution. ERP core flows involve multi-step transactions, `SELECT ... FOR UPDATE` locks, `SET LOCAL` tenant context, and synchronous Celery workers.

## Decision
Standardize the transactional ERP database layer on **synchronous SQLAlchemy 2.x with Psycopg 3** (`postgresql+psycopg://`). FastAPI executes sync route handlers in its worker threadpool cleanly, and Celery workers reuse the exact same service/repository code without dual sync/async duplication.

## Consequences
- **Positive:** Zero `MissingGreenlet` hazards; crystal-clear transaction boundaries; 100% shared services between FastAPI and Celery; clean PgBouncer compatibility.
- **Negative:** High-concurrency external I/O (notifications, webhook fan-out) should use Celery tasks or isolated async HTTP clients rather than holding DB connections open during network calls.
