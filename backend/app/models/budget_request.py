from datetime import datetime, timezone
from app.extensions import db
from app.utils.file_utils import attachment_to_dict

BUDGET_STATUSES = ('PENDING', 'APPROVED', 'REJECTED')


class BudgetRequest(db.Model):
    """A request for budget, with its supporting quotations / documents."""
    __tablename__ = 'budget_requests'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)          # description / purpose
    requested_amount = db.Column(db.Numeric(14, 2), nullable=False)
    request_date = db.Column(db.Date, nullable=False)
    required_date = db.Column(db.Date, nullable=False)
    remarks = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), nullable=False, default='PENDING', index=True)  # PENDING / APPROVED / REJECTED
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True, index=True)
    requested_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    reviewed_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    review_note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    department = db.relationship('Department', foreign_keys=[department_id])
    requester = db.relationship('User', foreign_keys=[requested_by])
    reviewer = db.relationship('User', foreign_keys=[reviewed_by])
    # Quotations stay attached to THEIR request: deleting the request removes them,
    # nothing else ever does.
    attachments = db.relationship(
        'BudgetRequestAttachment', back_populates='budget_request',
        cascade='all, delete-orphan', order_by='BudgetRequestAttachment.id',
    )

    def to_dict(self, include_attachments=True):
        data = {
            'id': self.id,
            'title': self.title,
            'description': self.description,
            'requested_amount': float(self.requested_amount) if self.requested_amount is not None else None,
            'request_date': self.request_date.isoformat() if self.request_date else None,
            'required_date': self.required_date.isoformat() if self.required_date else None,
            'remarks': self.remarks,
            'status': self.status,
            'department_id': self.department_id,
            'department_name': self.department.name if self.department else None,
            'requested_by': self.requested_by,
            'requested_by_name': self.requester.name if self.requester else None,
            'requested_by_role': self.requester.role if self.requester else None,
            'reviewed_by': self.reviewed_by,
            'reviewed_by_name': self.reviewer.name if self.reviewer else None,
            'reviewed_at': self.reviewed_at.isoformat() if self.reviewed_at else None,
            'review_note': self.review_note,
            'attachment_count': len(self.attachments),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_attachments:
            data['attachments'] = [a.to_dict() for a in self.attachments]
        return data


class BudgetRequestAttachment(db.Model):
    __tablename__ = 'budget_request_attachments'

    id = db.Column(db.Integer, primary_key=True)
    budget_request_id = db.Column(
        db.Integer, db.ForeignKey('budget_requests.id', ondelete='CASCADE'), nullable=False, index=True
    )
    file_path = db.Column(db.String(500), nullable=False, unique=True)
    original_filename = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(150), nullable=True)
    file_size = db.Column(db.Integer, nullable=False, default=0)
    uploaded_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    uploaded_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    budget_request = db.relationship('BudgetRequest', back_populates='attachments')

    def to_dict(self):
        return attachment_to_dict(self)
