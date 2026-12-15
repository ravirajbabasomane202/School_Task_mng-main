"""Shared completion-category logic (On Time Complete / Completed After Due
Date / Pending) for tasks and register checks.

Lives in `utils` (not `routes/reports.py`) so both `routes/dashboard.py` and
`routes/reports.py` can use it without a circular import. `routes/reports.py`
re-exports the names, so existing imports keep working.
"""
from datetime import date, datetime, timedelta, timezone

# ----------------------------------------------------------------------
# Grace period -- THE single definition.
#
# Completing a task / checking a register up to GRACE_PERIOD_DAYS calendar days
# AFTER the original due date still counts as On Time (green). Beyond that it is
# Overdue (red). The grace period NEVER moves the stored due date: it only widens
# the window in which a completion is accepted as on time. Use `grace_deadline`
# whenever a "last on-time day" is needed so no caller re-derives it.
# ----------------------------------------------------------------------
GRACE_PERIOD_DAYS = 2

COLOR_GREEN = 'green'
COLOR_RED = 'red'

CAT_ON_TIME = 'ON_TIME'
CAT_LATE = 'LATE'
CAT_PENDING = 'PENDING'


from app.utils.timezone import to_school_date as as_school_date


def as_utc_date(value):
    """Date part of a (naive or aware) datetime, normalised to UTC so that
    SQLite (naive) and PostgreSQL (aware) values compare the same way."""
    if value is None:
        return None
    if getattr(value, 'tzinfo', None) is not None:
        value = value.astimezone(timezone.utc)
    return value.date() if hasattr(value, 'date') and callable(value.date) else value


def grace_deadline(due):
    """Last on-time calendar day (original due date + GRACE_PERIOD_DAYS).

    `due` may be a date or a datetime; the result has the same kind, so it can be
    compared with whatever the caller already compares against the due date.
    Returns None when there is no due date. Never mutates or extends `due`.
    """
    if due is None:
        return None
    return due + timedelta(days=GRACE_PERIOD_DAYS)


def task_grace_deadline(task):
    """Task's last on-time moment (due date + grace), or None without a due date."""
    return grace_deadline(getattr(task, 'due_date', None))


def task_is_overdue(task, now=None):
    """True when a task has NOT been completed and is past its grace deadline,
    or was completed after it."""
    due = as_utc_date(task.due_date)
    if due is None:
        return False
    last_ok = grace_deadline(due)
    if task.status == 'COMPLETED':
        done = as_utc_date(task.completed_at) or as_utc_date(task.updated_at)
        return done is not None and done > last_ok
    today = as_utc_date(now) if now is not None else datetime.now(timezone.utc).date()
    return today > last_ok


def task_status_color(task, now=None):
    """Traffic-light colour of a task: 'green' = completed on time / within the
    grace period, 'red' = overdue (past the grace period, finished or not), None =
    still open inside the window (no colour yet)."""
    if task_is_overdue(task, now):
        return COLOR_RED
    if task.status == 'COMPLETED':
        return COLOR_GREEN
    return None


def task_completion_category(task):
    """Classify a task into exactly one of: on-time complete, completed after
    the due date, or pending (not completed).

    - Not COMPLETED                       -> PENDING
    - COMPLETED, no due date              -> ON_TIME
    - COMPLETED, completed_at <= due date + grace period -> ON_TIME
    - COMPLETED, completed_at >  due date + grace period -> LATE
    Comparison is by calendar day (due dates are day-level deadlines) and
    the grace period (GRACE_PERIOD_DAYS) counts as on time. A
    completed task with no completed_at falls back to updated_at, and to
    ON_TIME if neither is available, so this never raises.
    """
    if task.status != 'COMPLETED':
        return CAT_PENDING

    due = as_utc_date(task.due_date)
    if due is None:
        return CAT_ON_TIME

    done = as_utc_date(task.completed_at) or as_utc_date(task.updated_at)
    if done is None:
        return CAT_ON_TIME

    return CAT_ON_TIME if done <= grace_deadline(due) else CAT_LATE


def register_completion_category(occ_status, due_date, completed_at):
    """Timing bucket of one register period: ON_TIME / LATE for a completed
    period, PENDING otherwise. Thin wrapper over classify_register_period so
    there is a single comparison in the code base."""
    if occ_status != 'COMPLETED':
        return CAT_PENDING
    outcome = register_check_outcome(due_date, completed_at, None)
    return CAT_LATE if outcome == CHECK_LATE else CAT_ON_TIME


# ----------------------------------------------------------------------
# Register period classification -- THE single source of truth.
#
# due_date   = scheduled check date = FIRST day of the checking period.
# window_end = LAST day of the period (the check window is due_date..window_end).
# checked_at = the actual moment of the check, converted to the SCHOOL time
#              zone (app.utils.timezone) before dates are compared.
#
#   checked_at <= due_date + 2 days       -> ON_TIME     "On Time Checked"        green
#                                            (2-day grace period, GRACE_PERIOD_DAYS)
#   checked_at >  due_date + 2 days       -> LATE        "Checked After Due Date" red
#   rejected check                        -> REJECTED                              red
#   not checked, today <= due + 2 days    -> OPEN        "Not Checked" (window open) grey
#   not checked and today > due + 2 days  -> DELAYED     "Overdue"                 red
#   not checked and today < due_date      -> UPCOMING    not started (not due yet) grey
#   rejected check                        -> REJECTED    counted as "Not Checked"  red
#
# Everything (calendar, register list, dashboard performance, reports and
# exports) calls classify_register_period; nothing else compares these dates.
# ----------------------------------------------------------------------
CHECK_ON_TIME = 'ON_TIME'
CHECK_LATE = 'LATE'
CHECK_DELAYED = 'DELAYED'
CHECK_UPCOMING = 'UPCOMING'   # not started: due date is still in the future
CHECK_OPEN = 'OPEN'           # due date reached, window still open, not checked yet
CHECK_REJECTED = 'REJECTED'


def register_check_outcome(due_date, checked_at, today, window_end=None):
    """Timing outcome of one register period (see the table above).

    A check on or before due_date + GRACE_PERIOD_DAYS is ON_TIME. A period that is
    still unchecked once that grace deadline has passed is DELAYED (overdue); the
    period's own window_end no longer postpones that, because the deadline is the
    due date, not the end of the checking window.
    """
    due = as_school_date(due_date)
    last_ok = grace_deadline(due)
    if checked_at is not None:
        done = as_school_date(checked_at)
        if due is None or done <= last_ok:
            return CHECK_ON_TIME
        return CHECK_LATE
    now = as_school_date(today)
    if last_ok is not None and now is not None and now > last_ok:
        return CHECK_DELAYED
    if due is not None and now is not None and now < due:
        return CHECK_UPCOMING
    return CHECK_OPEN


def classify_register_period(status, due_date, window_end, checked_at, today):
    """Classify one checking period.

    `status` is the STORED occurrence status ('OK', 'REJECTED', anything else
    or None = not checked). Returns a dict:
      outcome            ON_TIME | LATE | REJECTED | DELAYED | OPEN | UPCOMING
      computed_status    COMPLETED | FAILED | PENDING | UPCOMING (API enum, unchanged)
      dot_color          green | red | gray   (red = overdue or rejected)
      check_timing       'ON_TIME' | 'LATE' | None (only for completed periods)
      checked_at_unknown True for an OK row that has no check time (legacy data):
                         counted as On Time Checked, the date is NOT invented.
    """
    if status == 'OK':
        unknown = checked_at is None
        outcome = register_check_outcome(due_date, checked_at, today, window_end)
        late = outcome == CHECK_LATE
        return {
            'outcome': CHECK_LATE if late else CHECK_ON_TIME,
            'computed_status': 'COMPLETED',
            'dot_color': COLOR_RED if late else COLOR_GREEN,
            'check_timing': CHECK_LATE if late else CHECK_ON_TIME,
            'checked_at_unknown': unknown,
        }
    if status == 'REJECTED':
        return {'outcome': CHECK_REJECTED, 'computed_status': 'FAILED', 'dot_color': 'red',
                'check_timing': None, 'checked_at_unknown': False}
    outcome = register_check_outcome(due_date, None, today, window_end)
    if outcome == CHECK_DELAYED:
        return {'outcome': CHECK_DELAYED, 'computed_status': 'PENDING', 'dot_color': COLOR_RED,
                'check_timing': None, 'checked_at_unknown': False}
    # OPEN / UPCOMING: the API status enum stays UPCOMING; only the outcome differs.
    return {'outcome': outcome, 'computed_status': 'UPCOMING', 'dot_color': 'gray',
            'check_timing': None, 'checked_at_unknown': False}
