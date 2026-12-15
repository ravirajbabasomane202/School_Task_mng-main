from datetime import datetime, timedelta, timezone
from app.extensions import db
from app.utils.file_utils import attachment_to_dict
from app.utils.completion import (
    GRACE_PERIOD_DAYS, task_grace_deadline, task_is_overdue, task_status_color,
)


class Task(db.Model):
    __tablename__ = 'tasks'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    task_headline = db.Column(db.String(255), nullable=True)
    description = db.Column(db.Text, nullable=True)
    assigned_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    assigned_to = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    priority = db.Column(db.String(10), nullable=False, default='MEDIUM')  # HIGH/MEDIUM/LOW
    status = db.Column(db.String(15), nullable=False, default='PENDING')   # PENDING/IN_PROGRESS/COMPLETED/DELAYED/ESCALATED
    cadence = db.Column(db.String(10), nullable=True)                       # DAILY/WEEKLY/MONTHLY (optional)
    start_date = db.Column(db.DateTime(timezone=True), nullable=True)
    due_date = db.Column(db.DateTime(timezone=True), nullable=True)
    attachment_path = db.Column(db.String(500), nullable=True)  # brief / initial attachment
    proof_path = db.Column(db.String(500), nullable=True)        # completion proof upload
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    assigner = db.relationship('User', foreign_keys=[assigned_by], back_populates='tasks_assigned_by')
    assignee = db.relationship('User', foreign_keys=[assigned_to], back_populates='tasks_assigned_to')
    department = db.relationship('Department', back_populates='tasks')
    history = db.relationship('TaskHistory', back_populates='task', cascade='all, delete-orphan', order_by='TaskHistory.updated_at.desc()')
    notifications = db.relationship('Notification', back_populates='task', lazy='dynamic')
    # Proof of completion: any number of files. `proof_path` (above) is kept as the
    # most recent proof file for older code / data and is always one of these.
    proof_files = db.relationship(
        'TaskProofFile', back_populates='task',
        cascade='all, delete-orphan', order_by='TaskProofFile.id',
    )

    def to_dict(self, include_history=False):
        data = {
            'id': self.id,
            'title': self.title,
            'task_headline': self.task_headline,
            'sub_task': self.title,
            'description': self.description,
            'assigned_by': self.assigned_by,
            'assigned_to': self.assigned_to,
            'department_id': self.department_id,
            'priority': self.priority,
            'status': self.status,
            'cadence': self.cadence,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'due_date': self.due_date.isoformat() if self.due_date else None,
            # Original due date + grace period. Informational only: due_date above is
            # never moved by the grace period.
            'grace_deadline': task_grace_deadline(self).isoformat() if self.due_date else None,
            'grace_period_days': GRACE_PERIOD_DAYS,
            'is_overdue': task_is_overdue(self),
            'status_color': task_status_color(self),
            'attachment_path': self.attachment_path,
            'proof_path': self.proof_path,
            'proof_files': [f.to_dict() for f in self.proof_files],
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'assignedBy': self.assigner.to_summary() if self.assigner else None,
            'assignedTo': self.assignee.to_summary() if self.assignee else None,
            'department': self.department.to_dict() if self.department else None,
            'assignedByName': self.assigner.name if self.assigner else None,
            'assignedToName': self.assignee.name if self.assignee else None,
            'departmentName': self.department.name if self.department else None,
        }
        if include_history:
            data['history'] = [h.to_dict() for h in self.history]
        return data

    AUTO_DELAY_COMMENT = 'Auto-marked delayed: due date and 2-day grace period passed'

    @classmethod
    def mark_overdue_delayed(cls):
        """Move overdue PENDING / IN_PROGRESS tasks to DELAYED (system status change).

        "Overdue" means past the due date AND the 2-day grace period: a task is
        still completable on time until then, so it is not marked delayed earlier.

        For every task changed this writes a TaskHistory row (updated_by = assigned_by),
        and notifies the assignee and the assigner. Returns the number of tasks changed.
        """
        from app.models.notification import Notification
        from app.sockets.emitter import emit_notification

        now = datetime.now(timezone.utc)
        overdue_tasks = cls.query.filter(
            cls.due_date != None,
            cls.due_date < now - timedelta(days=GRACE_PERIOD_DAYS),
            cls.status.in_(['PENDING', 'IN_PROGRESS'])
        ).all()

        if not overdue_tasks:
            return 0

        notifications = []
        for task in overdue_tasks:
            old_status = task.status
            task.status = 'DELAYED'
            db.session.add(TaskHistory(
                task_id=task.id,
                updated_by=task.assigned_by,
                old_status=old_status,
                new_status='DELAYED',
                comment=cls.AUTO_DELAY_COMMENT,
            ))

            # Assignee and assigner (once, if they are the same person)
            for user_id in dict.fromkeys([task.assigned_to, task.assigned_by]):
                if not user_id:
                    continue
                notif = Notification(
                    user_id=user_id,
                    type='TASK_DELAYED',
                    message=f'Task "{task.title}" is overdue (past the 2-day grace period) and has been marked as Delayed.',
                    task_id=task.id,
                )
                db.session.add(notif)
                notifications.append(notif)

        db.session.commit()

        for notif in notifications:
            emit_notification(notif.user_id, notif.to_dict())
        return len(overdue_tasks)


class TaskProofFile(db.Model):
    """One file of a task's proof of completion (a task can have many)."""
    __tablename__ = 'task_proof_files'

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('tasks.id', ondelete='CASCADE'), nullable=False, index=True)
    file_path = db.Column(db.String(500), nullable=False, unique=True)
    original_filename = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(150), nullable=True)
    file_size = db.Column(db.Integer, nullable=False, default=0)
    uploaded_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    uploaded_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    task = db.relationship('Task', back_populates='proof_files')

    def to_dict(self):
        return attachment_to_dict(self)


class TaskHistory(db.Model):
    __tablename__ = 'task_history'

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('tasks.id', ondelete='CASCADE'), nullable=False)
    updated_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    old_status = db.Column(db.String(15), nullable=True)
    new_status = db.Column(db.String(15), nullable=False)
    comment = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    task = db.relationship('Task', back_populates='history')
    updater = db.relationship('User', foreign_keys=[updated_by])

    def to_dict(self):
        return {
            'id': self.id,
            'task_id': self.task_id,
            'updated_by': self.updated_by,
            'old_status': self.old_status,
            'new_status': self.new_status,
            'comment': self.comment,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'updatedBy': self.updater.to_summary() if self.updater else None,
            'updatedByName': self.updater.name if self.updater else None,
        }
