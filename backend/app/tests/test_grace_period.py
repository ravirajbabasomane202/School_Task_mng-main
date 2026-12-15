"""2-day grace period for task and register deadlines.

* completed on/before the due date                -> Green (on time)
* completed within due date + 2 days (grace)      -> Green (on time)
* not completed after due date + 2 days           -> Red (overdue)
* completed after due date + 2 days               -> Red (overdue)
* the grace period never moves the stored due date
"""
from datetime import date, datetime, timedelta, timezone

import pytest

from app.utils.completion import (
    CHECK_DELAYED, CHECK_LATE, CHECK_ON_TIME, CHECK_OPEN, GRACE_PERIOD_DAYS, grace_deadline,
    register_check_outcome, task_status_color,
)

DUE = datetime(2026, 10, 10, 23, 59, 59, tzinfo=timezone.utc)


def _task(status, completed_days_after_due=None, **kw):
    from app.models.task import Task
    done = DUE + timedelta(days=completed_days_after_due) if completed_days_after_due is not None else None
    return Task(status=status, due_date=DUE, completed_at=done, **kw)


def test_grace_period_is_two_days():
    assert GRACE_PERIOD_DAYS == 2
    assert grace_deadline(DUE) == DUE + timedelta(days=2)
    assert grace_deadline(None) is None
    assert grace_deadline(date(2026, 10, 5)) == date(2026, 10, 7)


# ------------------------------------------------------------------ tasks
@pytest.mark.parametrize('days_after_due,expected', [
    (-3, 'green'),   # before the deadline
    (0, 'green'),    # on the deadline
    (1, 'green'),    # grace day 1
    (2, 'green'),    # grace day 2 (last)
    (3, 'red'),      # after the grace period
    (10, 'red'),
])
def test_completed_task_colour(app, days_after_due, expected):
    task = _task('COMPLETED', days_after_due)
    assert task_status_color(task) == expected


@pytest.mark.parametrize('days_after_due,expected_overdue', [
    (-1, False), (0, False), (1, False), (2, False), (3, True),
])
def test_open_task_turns_red_only_after_the_grace_period(app, days_after_due, expected_overdue):
    now = DUE + timedelta(days=days_after_due)
    task = _task('IN_PROGRESS')
    assert (task_status_color(task, now) == 'red') is expected_overdue
    assert task_status_color(task, now) in ('red', None)   # an open task is never green


def test_task_dict_exposes_grace_info_without_changing_due_date(app):
    task = _task('PENDING', id=1)
    data = task.to_dict()
    assert data['due_date'] == DUE.isoformat()                      # original deadline untouched
    assert data['grace_deadline'] == (DUE + timedelta(days=2)).isoformat()
    assert data['grace_period_days'] == 2


def _mk_task(users_ids, department, **kw):
    from app.extensions import db
    from app.models.task import Task
    task = Task(title='Grace task', assigned_by=users_ids['chairman'], assigned_to=users_ids['regular'],
                department_id=department.id, priority='HIGH', status='IN_PROGRESS',
                proof_path='uploads/tasks/0/p.pdf', **kw)
    db.session.add(task)
    db.session.commit()
    return task.id


@pytest.fixture
def ids(auth_headers, app_context):
    from app.models.user import User
    u = lambda e: User.query.filter_by(email=e).first().id
    return {'chairman': u('chairman-test@school.test'), 'regular': u('regular-test@school.test')}


@pytest.mark.parametrize('due_offset_hours,expected_color', [
    (-1 * 24 * 1, 'green'),   # due yesterday  -> completing now is inside the grace period
    (-1 * 24 * 2 + 1, 'green'),  # due ~2 days ago, still inside the grace period
    (-1 * 24 * 4, 'red'),     # due 4 days ago -> completing now is past the grace period
])
def test_completing_through_the_api_sets_the_colour_and_keeps_due_date(
        client, auth_headers, ids, department, due_offset_hours, expected_color):
    due = datetime.now(timezone.utc) + timedelta(hours=due_offset_hours)
    task_id = _mk_task(ids, department, due_date=due)
    resp = client.put(f'/api/tasks/{task_id}/status', json={'status': 'COMPLETED'}, headers=auth_headers['regular'])
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()['data']
    assert body['status'] == 'COMPLETED'
    assert body['status_color'] == expected_color
    assert body['is_overdue'] is (expected_color == 'red')
    assert datetime.fromisoformat(body['due_date']).replace(tzinfo=timezone.utc) == due.replace(microsecond=due.microsecond)


def test_task_inside_grace_period_stays_open_and_outside_becomes_delayed(client, auth_headers, ids, department):
    from app.models.task import Task
    from app.extensions import db
    inside = _mk_task(ids, department, due_date=datetime.now(timezone.utc) - timedelta(hours=40))
    outside = _mk_task(ids, department, due_date=datetime.now(timezone.utc) - timedelta(hours=60))
    Task.mark_overdue_delayed()
    db.session.expire_all()
    assert db.session.get(Task, inside).status == 'IN_PROGRESS'
    assert db.session.get(Task, outside).status == 'DELAYED'
    # the dashboard / list endpoints agree
    listing = client.get('/api/tasks', headers=auth_headers['chairman']).get_json()['data']
    by_id = {t['id']: t for t in listing}
    assert by_id[inside]['status_color'] is None and by_id[outside]['status_color'] == 'red'


# -------------------------------------------------------------- registers
D = date
DUE_R = D(2026, 10, 5)
END_R = D(2026, 10, 11)


def at(day):
    return datetime(day.year, day.month, day.day, 10, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize('checked_day,expected', [
    (D(2026, 10, 3), CHECK_ON_TIME),   # before the deadline
    (D(2026, 10, 5), CHECK_ON_TIME),   # on the deadline
    (D(2026, 10, 6), CHECK_ON_TIME),   # grace day 1
    (D(2026, 10, 7), CHECK_ON_TIME),   # grace day 2
    (D(2026, 10, 8), CHECK_LATE),      # after the grace period
])
def test_register_check_before_during_after_grace(checked_day, expected):
    assert register_check_outcome(DUE_R, at(checked_day), D(2026, 10, 20), END_R) == expected


@pytest.mark.parametrize('today,expected', [
    (D(2026, 10, 5), CHECK_OPEN), (D(2026, 10, 7), CHECK_OPEN), (D(2026, 10, 8), CHECK_DELAYED),
])
def test_unchecked_register_period_is_overdue_only_after_the_grace_period(today, expected):
    assert register_check_outcome(DUE_R, None, today, END_R) == expected
