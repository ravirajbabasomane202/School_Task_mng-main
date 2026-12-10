from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import func, or_

from app.extensions import db
from app.models.approval import Approval
from app.models.department import Department
from app.models.notification import Announcement
from app.models.register import Register, RegisterOccurrence, CYCLES, fetch_occurrence_maps
from app.models.task import Task
from app.models.role import sync_roles
from app.utils.timezone import school_today
from app.models.user import User
from app.utils.completion import (
    CAT_LATE, CAT_ON_TIME, CHECK_DELAYED, CHECK_LATE, CHECK_ON_TIME, CHECK_OPEN, CHECK_REJECTED,
    task_completion_category
)
from app.utils.response import success, error
from app.utils.permissions import ELEVATED_ROLES

# Weighting used to combine Task Performance and Register Performance into a
# single "Overall Performance" score. If a staff member has no registers
# assigned (or, symmetrically, no tasks), the score falls back to whichever
# of the two actually applies to them instead of being dragged down by a
# metric that doesn't exist for that person.
TASK_PERFORMANCE_WEIGHT = 0.5
REGISTER_PERFORMANCE_WEIGHT = 0.5

# The one role that is the assigner of work rather than a tracked assignee.
PERFORMANCE_EXCLUDED_ROLE = 'CHAIRMAN'


def _overall_performance(task_performance, has_tasks, register_performance, has_registers):
    if has_tasks and has_registers:
        return round(
            task_performance * TASK_PERFORMANCE_WEIGHT
            + register_performance * REGISTER_PERFORMANCE_WEIGHT
        )
    if has_tasks:
        return round(task_performance)
    if has_registers:
        return round(register_performance)
    return 0

dashboard_bp = Blueprint('dashboard', __name__)

MONTH_NAMES = [
    'January',
    'February',
    'March',
    'April',
    'May',
    'June',
    'July',
    'August',
    'September',
    'October',
    'November',
    'December'
]


def _task_stats(tasks):
    total = len(tasks)
    completed = sum(1 for task in tasks if task.status == 'COMPLETED')
    delayed = sum(1 for task in tasks if task.status == 'DELAYED')
    pending = sum(1 for task in tasks if task.status == 'PENDING')
    in_progress = sum(1 for task in tasks if task.status == 'IN_PROGRESS')
    escalated = sum(1 for task in tasks if task.status == 'ESCALATED')
    completion_percentage = round((completed / total) * 100) if total else 0
    return total, completed, delayed, pending, in_progress, escalated, completion_percentage


@dashboard_bp.route('/chairman', methods=['GET'])
@jwt_required()
def chairman_dashboard():
    Task.mark_overdue_delayed()
    user = db.session.get(User, int(get_jwt_identity()))
    if not user or user.role not in ELEVATED_ROLES:
        return jsonify({'success': False, 'message': 'Forbidden', 'data': None}), 403

    from sqlalchemy.orm import joinedload

    all_tasks = Task.query.all()
    total, completed, delayed, pending, in_progress, escalated, completion_percentage = _task_stats(
        all_tasks
    )
    pending_approvals = Approval.query.filter_by(status='PENDING').count()

    # Use joinedload to avoid per-task department lazy-load (N+1)
    alert_tasks = (
        Task.query
        .options(joinedload(Task.department))
        .filter(Task.status.in_(['DELAYED', 'ESCALATED']))
        .order_by(Task.updated_at.desc())
        .limit(10)
        .all()
    )
    alerts = [
        {
            'id': task.id,
            'title': task.title,
            'subLabel': task.department.name if task.department else 'N/A',
            'severity': 'Critical' if task.status == 'ESCALATED' else 'Delay'
        }
        for task in alert_tasks
    ]

    # Use joinedload for recent_tasks assigner/assignee/department to avoid lazy loads in to_dict()
    recent_tasks = (
        Task.query
        .options(joinedload(Task.assigner), joinedload(Task.assignee), joinedload(Task.department))
        .order_by(Task.created_at.desc())
        .limit(10)
        .all()
    )

    # Use joinedload for pending approvals to avoid lazy requester.department loads
    pending_approvals_list = []
    for approval in (
        Approval.query
        .options(joinedload(Approval.requester).joinedload(User.department))
        .filter_by(status='PENDING')
        .order_by(Approval.created_at.desc())
        .limit(10)
        .all()
    ):
        pending_approvals_list.append(
            {
                'id': approval.id,
                'title': approval.title,
                'submitter': approval.requester.name if approval.requester else '',
                'amount': f'Rs. {approval.amount:,.0f}' if approval.amount else 'N/A',
                'department': (
                    approval.requester.department.name
                    if approval.requester and approval.requester.department
                    else 'N/A'
                )
            }
        )

    return success(
        {
            'totalTasks': total,
            'completedTasks': completed,
            'completionPercentage': completion_percentage,
            'delayedTasks': delayed,
            'taskBreakdown': {
                'pending': pending,
                'inProgress': in_progress,
                'completed': completed,
                'delayed': delayed,
                'escalated': escalated
            },
            'pendingApprovals': pending_approvals,
            'alerts': alerts,
            'recentTasks': [task.to_dict() for task in recent_tasks],
            'pendingApprovalsList': pending_approvals_list
        }
    )


@dashboard_bp.route('/dept/<int:dept_id>', methods=['GET'])
@jwt_required()
def dept_dashboard(dept_id):
    Task.mark_overdue_delayed()
    if not dept_id or dept_id <= 0:
        return success(
            {
                'myTasks': {
                    'total': 0,
                    'pending': 0,
                    'inProgress': 0,
                    'completed': 0,
                    'delayed': 0
                },
                'taskStatusData': [],
                'recentAnnouncements': [],
                'myTasksList': []
            }
        )

    current_user_id = int(get_jwt_identity())
    user = db.session.get(User, current_user_id)
    if not user:
        return error('User not found', 401)

    # Same cross-department guard as GET /tasks/dept/<dept_id>: non-elevated
    # users may only view their own department's dashboard.
    if user.role not in ELEVATED_ROLES and user.department_id != dept_id:
        return error('Forbidden', 403)

    # ROOT CAUSE (Dashboard "2 tasks" vs My Tasks "1 task"): this endpoint used
    # to build the "myTasks" KPI card and the "myTasksList" table from
    # `Task.query.filter_by(department_id=dept_id)` — i.e. EVERY task that
    # belongs to the user's department, regardless of who it is assigned to.
    # The My Tasks / Assigned Tasks screen (`GET /tasks/my-tasks`) has always
    # filtered strictly by `Task.assigned_to == current_user_id`. So a user
    # whose department had 2 tasks total, but only 1 of which was actually
    # assigned to them, saw "2" on the Dashboard and "1" on My Tasks — the
    # Dashboard was the one counting an extra task (another teammate's task
    # in the same department), not My Tasks hiding one.
    #
    # Fix: make the Dashboard's "my tasks" numbers use the exact same
    # business rule as My Tasks (tasks assigned to the logged-in user), so
    # both screens are always consistent. `dept_id` is still used below for
    # department-wide context (announcements) which is intentionally
    # department-scoped, not user-scoped.
    tasks = Task.query.filter_by(assigned_to=current_user_id).all()
    total, completed, delayed, pending, in_progress, escalated, _ = _task_stats(tasks)

    task_status_data = [
        {'name': 'Pending', 'value': pending, 'color': '#3B82F6'},
        {'name': 'In Progress', 'value': in_progress, 'color': '#F59E0B'},
        {'name': 'Completed', 'value': completed, 'color': '#22C55E'},
        {'name': 'Delayed', 'value': delayed, 'color': '#EF4444'},
        {'name': 'Escalated', 'value': escalated, 'color': '#8B5CF6'}
    ]

    announcements = (
        Announcement.query.filter(
            or_(Announcement.target == 'ALL', Announcement.department_id == dept_id)
        )
        .order_by(Announcement.created_at.desc())
        .limit(5)
        .all()
    )

    recent_announcements = [
        {
            'id': announcement.id,
            'title': announcement.message[:60],
            'sentTo': announcement.target,
            'date': announcement.created_at.isoformat() if announcement.created_at else None
        }
        for announcement in announcements
    ]

    return success(
        {
            'myTasks': {
                'total': total,
                'pending': pending,
                'inProgress': in_progress,
                'completed': completed,
                'delayed': delayed
            },
            'taskStatusData': task_status_data,
            'recentAnnouncements': recent_announcements,
            'myTasksList': [task.to_dict() for task in tasks]
        }
    )


def _parse_date(value):
    if not value:
        return None

    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except ValueError:
        return None


def _staff_performance_rows(date_from=None, date_to=None):
    """Per-user Task/Register/Overall performance rows.

    Shared by the `/dashboard/performance` route AND the Performance-screen
    export endpoint (`backend/app/routes/reports.py`), so the on-screen
    Task Performance numbers and the exported file are always computed by
    this SAME function rather than two parallel implementations that could
    drift apart.

    `date_from`/`date_to` (plain `date` objects, inclusive on both ends) let
    callers scope the Task-Performance half of these rows to a date range —
    mirroring how the Register-Performance half already scopes register
    occurrences to a range via `_registry_performance_summaries`. When
    omitted, all tasks are considered (unfiltered), preserving existing
    behaviour for callers that don't pass a range.
    """
    Task.mark_overdue_delayed()
    rows = []
    # Every active staff member is tracked, whatever their role: the list is
    # NOT limited to a hard-coded set of roles, so a role created later (and
    # given to a user) shows up here with no code change. Only the school
    # owner (the account that assigns the work) is not a tracked assignee.
    roles_by_key = sync_roles()
    department_users = User.query.filter(
        User.role != PERFORMANCE_EXCLUDED_ROLE,
        User.is_active == True
    ).order_by(User.id).all()

    # Load all tasks for these users in one query instead of one per user
    user_ids = [u.id for u in department_users]
    task_query = Task.query.filter(Task.assigned_to.in_(user_ids)) if user_ids else None

    if task_query is not None and date_from and date_to:
        start_dt = datetime.combine(date_from, datetime.min.time())
        end_dt = datetime.combine(date_to, datetime.min.time()) + timedelta(days=1)
        # A task belongs to the range by its due date. A task with NO due date
        # used to be dropped by `due_date >= start` (NULL comparisons are never
        # true), so it vanished from the totals whenever a range was applied;
        # it is scoped by when it was created instead.
        task_query = task_query.filter(or_(
            db.and_(Task.due_date != None, Task.due_date >= start_dt, Task.due_date < end_dt),
            db.and_(Task.due_date == None, Task.created_at >= start_dt, Task.created_at < end_dt),
        ))

    all_user_tasks = task_query.all() if task_query is not None else []

    tasks_by_user: dict = {}
    for task in all_user_tasks:
        tasks_by_user.setdefault(task.assigned_to, []).append(task)

    # Load all registers for these users in one query instead of one per user.
    all_user_registers = (
        Register.query.filter(Register.head_id.in_(user_ids)).all() if user_ids else []
    )
    registers_by_user: dict = {}
    for register in all_user_registers:
        registers_by_user.setdefault(register.head_id, []).append(register)

    # Register Performance is scored the SAME way as the Registry Performance
    # panel/export (`_registry_performance_summaries`): by walking each
    # register's projected checking-cycle occurrences over a date range and
    # counting Completed/Missed/Rejected, NOT by looking at a register's
    # current point-in-time `computed_status()`. A register's status is
    # almost never left sitting on `OK` (`COMPLETED`) between cycles, so the
    # old status-based tally was ~always 0% regardless of real activity.
    today = school_today()
    range_start = date_from or (today - timedelta(days=90))
    range_end = date_to or today

    occurrence_maps = fetch_occurrence_maps(all_user_registers, range_start, range_end)

    for user in department_users:
        user_tasks = tasks_by_user.get(user.id, [])
        total = len(user_tasks)
        completed = sum(1 for task in user_tasks if task.status == 'COMPLETED')
        delayed = sum(1 for task in user_tasks if task.status == 'DELAYED')
        # Status buckets: completed + in_progress + pending + delayed + escalated
        # == total, so the Performance table always adds up.
        in_progress = sum(1 for task in user_tasks if task.status == 'IN_PROGRESS')
        pending_status = sum(1 for task in user_tasks if task.status == 'PENDING')
        escalated = sum(1 for task in user_tasks if task.status == 'ESCALATED')
        delay_rate = round((delayed / total) * 100) if total else 0
        task_performance = ((completed / total) * 100) * (1 - delay_rate / 100) if total else 0
        performance_score = round(task_performance) if total else 0

        # Completion-timing buckets: every task lands in exactly one, so
        # on-time + after-due + pending == total (completed == on-time + after-due).
        task_categories = [task_completion_category(task) for task in user_tasks]
        on_time_tasks = task_categories.count(CAT_ON_TIME)
        late_tasks = task_categories.count(CAT_LATE)

        user_registers = registers_by_user.get(user.id, [])
        total_registers = len(user_registers)

        # Distinct Checking Cycles across this head's registers, ordered
        # fastest-to-slowest (same order as `CYCLES` on the Register model)
        # rather than insertion order, so e.g. "Daily, Monthly" always reads
        # the same way regardless of how the registers were created.
        cycle_rank = {cycle: index for index, cycle in enumerate(CYCLES)}
        checking_cycles = sorted(
            {register.cycle for register in user_registers},
            key=lambda cycle: cycle_rank.get(cycle, len(CYCLES))
        )

        completed_registers = missed_registers = rejected_registers = open_registers = 0
        on_time_registers = late_registers = 0
        for register in user_registers:
            # A period belongs to the range by its due date; a check made after
            # the range end is still counted in its ORIGINAL period (the row is
            # keyed by the period start). The bucket comes from the one backend
            # classification (`outcome`), never from a local comparison.
            for occ in register.generate_occurrences(
                range_start, range_end, today, occurrence_map=occurrence_maps[register.id],
                by_due_date=True,
            ):
                outcome = occ['outcome']
                if outcome == CHECK_ON_TIME:
                    completed_registers += 1
                    on_time_registers += 1
                elif outcome == CHECK_LATE:
                    completed_registers += 1
                    late_registers += 1
                elif outcome == CHECK_REJECTED:
                    rejected_registers += 1
                elif outcome == CHECK_DELAYED:
                    missed_registers += 1
                elif outcome == CHECK_OPEN:
                    open_registers += 1
                # CHECK_UPCOMING: due date still in the future, not due yet: not counted

        registers_due = completed_registers + missed_registers + rejected_registers
        # Not completed = missed + rejected (the three buckets sum to registers_due).
        pending_registers = missed_registers + rejected_registers
        # Same four buckets as the Register Activity report / export:
        # On Time Checked + Checked After Due Date + Not Checked + Delayed = Total Required Due.
        not_checked_registers = open_registers + rejected_registers
        total_periods_due = completed_registers + not_checked_registers + missed_registers
        register_performance = (
            round((completed_registers / registers_due) * 100) if registers_due else 0
        )

        overall_performance = _overall_performance(
            task_performance, bool(total), register_performance, bool(total_registers)
        )

        rows.append(
            {
                'userId': user.id,
                'name': user.name,
                'role': user.role,
                'roleId': roles_by_key[user.role].id if user.role in roles_by_key else None,
                'roleName': roles_by_key[user.role].name if user.role in roles_by_key else user.role,
                'totalTasks': total,
                'completedTasks': completed,
                'onTimeCompleteTasks': on_time_tasks,
                'completedAfterDueTasks': late_tasks,
                'pendingTasks': pending_status,
                'inProgressTasks': in_progress,
                'escalatedTasks': escalated,
                'delayedTasks': delayed,
                'performanceScore': performance_score,
                'delayRate': delay_rate,
                'totalRegisters': total_registers,
                'checkingCycles': checking_cycles,
                'completedRegisters': completed_registers,
                'onTimeCompleteRegisters': on_time_registers,
                'completedAfterDueRegisters': late_registers,
                'pendingRegisters': pending_registers,
                # Periods due in the range = onTime + afterDue + notChecked (pendingRegisters).
                'registersDue': registers_due,
                'openRegisters': open_registers,
                'notCheckedRegisters': not_checked_registers,
                'delayedRegisters': missed_registers,
                'totalPeriodsDue': total_periods_due,
                'missedRegisters': missed_registers,
                'rejectedRegisters': rejected_registers,
                'registerPerformance': register_performance,
                'overallPerformance': overall_performance
            }
        )

    return rows


@dashboard_bp.route('/performance', methods=['GET'])
@jwt_required()
def performance():
    date_from = _parse_date(request.args.get('date_from'))
    date_to = _parse_date(request.args.get('date_to'))
    return success(_staff_performance_rows(date_from, date_to))


@dashboard_bp.route('/monthly-comparison', methods=['GET'])
@jwt_required()
def monthly_comparison():
    Task.mark_overdue_delayed()
    current_year = datetime.now().year
    rows = []

    for department in Department.query.order_by(Department.name).all():
        monthly_rates = []
        for month_number in range(1, 13):
            month_tasks = Task.query.filter(
                Task.department_id == department.id,
                func.extract('month', Task.due_date) == month_number,
                func.extract('year', Task.due_date) == current_year
            ).all()
            total = len(month_tasks)
            completed = sum(1 for task in month_tasks if task.status == 'COMPLETED')
            completion_rate = round((completed / total) * 100) if total else 0
            monthly_rates.append(
                {
                    'month': MONTH_NAMES[month_number - 1],
                    'completionRate': completion_rate,
                    'totalTasks': total,
                    'completedTasks': completed
                }
            )

        rows.append(
            {
                'departmentId': department.id,
                'name': department.name,
                'monthlyRates': monthly_rates
            }
        )

    return success(rows)


@dashboard_bp.route('/metrics', methods=['GET'])
@jwt_required()
def metrics():
    Task.mark_overdue_delayed()
    user = db.session.get(User, int(get_jwt_identity()))
    if not user:
        return error('User not found', 401)

    if user.role in ELEVATED_ROLES:
        tasks = Task.query.all()
        scope = 'SCHOOL_WIDE'
    else:
        tasks = Task.query.filter_by(department_id=user.department_id).all() if user.department_id else []
        scope = 'DEPARTMENT'

    total, completed, delayed, pending, _, _, completion_rate = _task_stats(tasks)
    return success(
        {
            'totalTasks': total,
            'completedTasks': completed,
            'delayedTasks': delayed,
            'pendingTasks': pending,
            'completionRate': completion_rate,
            'scope': scope
        }
    )


@dashboard_bp.route('/director', methods=['GET'])
@jwt_required()
def director_dashboard():
    return chairman_dashboard()


@dashboard_bp.route('/analytics/<string:role>', methods=['GET'])
@jwt_required()
def role_analytics(role):
    """Generic analytics endpoint used by all department roles.

    Personal for non-elevated roles (only the caller's own tasks, same rule as
    the Dashboard); school-wide or per-department for CHAIRMAN/DIRECTOR."""
    Task.mark_overdue_delayed()
    user = db.session.get(User, int(get_jwt_identity()))
    if not user:
        return jsonify({'success': False, 'message': 'Unauthorized', 'data': None}), 401

    # Allow chairman/director to query any role; others only their own
    # 'me' is an alias for the caller's own role (custom roles are stored with
    # their original casing/spaces, e.g. 'Sport Teacher', so compare loosely).
    if user.role not in ELEVATED_ROLES and role.upper() not in (user.role.upper(), 'ME'):
        return jsonify({'success': False, 'message': 'Forbidden', 'data': None}), 403

    dept_id = request.args.get('department_id') or (user.department_id if user else None)

    # Non-elevated users may only ever query their own department's
    # analytics — reject explicitly rather than silently overriding, so a
    # caller passing the wrong department_id gets a clear signal.
    if dept_id and user.role not in ELEVATED_ROLES:
        try:
            resolved_dept_id = int(dept_id)
        except (TypeError, ValueError):
            return jsonify({'success': False, 'message': 'Invalid department_id', 'data': None}), 400
        if resolved_dept_id != user.department_id:
            return jsonify({'success': False, 'message': 'Forbidden', 'data': None}), 403

    # ROOT CAUSE (Dashboard "1 task" vs Analytics "3"): this used to count
    # `Task.query.filter_by(department_id=...)` -- every task in the
    # department -- for everybody. The Dashboard (`dept_dashboard`) and My
    # Tasks count only tasks assigned to the logged-in user, so the two screens
    # disagreed whenever a teammate also had tasks in that department.
    #
    # Non-elevated users now get exactly the Dashboard's definition
    # (`assigned_to == current user`), whatever department_id was sent (it is
    # still validated above). CHAIRMAN/DIRECTOR keep the school-wide view, and
    # may narrow it with department_id.
    if user.role in ELEVATED_ROLES:
        if dept_id:
            tasks = Task.query.filter_by(department_id=dept_id).all()
        else:
            tasks = Task.query.all()
    else:
        tasks = Task.query.filter_by(assigned_to=user.id).all()

    total, completed, delayed, pending, in_progress, escalated, completion_pct = _task_stats(tasks)

    # Monthly breakdown for current year
    from datetime import datetime as dt_class
    current_year = dt_class.now().year
    monthly = []
    for m in range(1, 13):
        month_tasks = [t for t in tasks if t.due_date and t.due_date.month == m and t.due_date.year == current_year]
        mtotal = len(month_tasks)
        mcompleted = sum(1 for t in month_tasks if t.status == 'COMPLETED')
        monthly.append({
            'month': MONTH_NAMES[m - 1],
            'total': mtotal,
            'completed': mcompleted,
            'completionRate': round((mcompleted / mtotal) * 100) if mtotal else 0
        })

    return success({
        'summary': {
            'total': total,
            'completed': completed,
            'delayed': delayed,
            'pending': pending,
            'inProgress': in_progress,
            'escalated': escalated,
            'completionPct': completion_pct
        },
        'monthly': monthly,
        'taskStatusData': [
            {'name': 'Pending', 'value': pending, 'color': '#3B82F6'},
            {'name': 'In Progress', 'value': in_progress, 'color': '#F59E0B'},
            {'name': 'Completed', 'value': completed, 'color': '#22C55E'},
            {'name': 'Delayed', 'value': delayed, 'color': '#EF4444'},
            {'name': 'Escalated', 'value': escalated, 'color': '#8B5CF6'},
        ]
    })