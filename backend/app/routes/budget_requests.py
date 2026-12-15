"""Budget Request module.

A user submits a request for budget (title, purpose, amount, dates, remarks) with
any number of supporting quotations / documents. Files are stored on disk under
uploads/budget_requests/<id>/ and tracked one row per file in
``budget_request_attachments``, so they stay attached to their request and can be
fetched again later (through the authorised /uploads route) by whoever may see
that request.

Access rules (enforced here, and again by /uploads for the files themselves):
  * create / add quotations : any active role that can hold a department or
                              administrative role (see BUDGET_REQUESTER_ROLES)
  * view                    : the requester, anyone in the requester's department,
                              the elevated roles (Chairman / Principal / Director)
                              and FINANCE (the budget reviewer)
  * edit / delete / manage  : the requester while the request is still PENDING;
    quotations                Chairman-level roles at any time
  * approve / reject        : Chairman-level roles and FINANCE, PENDING requests only
"""
import os
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import or_

from app.extensions import db
from app.models.budget_request import BudgetRequest, BudgetRequestAttachment
from app.models.notification import Notification
from app.models.user import DEPARTMENT_HEAD_ROLES, User
from app.sockets.emitter import emit_notification
from app.utils.file_utils import delete_file, save_attachment, validate_attachments
from app.utils.permissions import CHAIRMAN_LEVEL_ROLES, ELEVATED_ROLES
from app.utils.response import error, success

budget_requests_bp = Blueprint('budget_requests', __name__)

BUDGET_REQUESTER_ROLES = tuple(dict.fromkeys((*ELEVATED_ROLES, *DEPARTMENT_HEAD_ROLES)))
BUDGET_REVIEWER_ROLES = (*CHAIRMAN_LEVEL_ROLES, 'FINANCE')
BUDGET_VIEW_ALL_ROLES = (*ELEVATED_ROLES, 'FINANCE')
MAX_AMOUNT = Decimal('9999999999999.99')   # fits Numeric(14, 2)


# ---------------------------------------------------------------- helpers
def _current_user():
    user = db.session.get(User, int(get_jwt_identity()))
    return user if user and user.is_active else None


def _can_view(user, br):
    if user.role in BUDGET_VIEW_ALL_ROLES:
        return True
    if br.requested_by == user.id:
        return True
    return bool(user.department_id and br.department_id == user.department_id)


def _can_manage(user, br):
    """Edit the request or its quotations / delete it."""
    if user.role in CHAIRMAN_LEVEL_ROLES:
        return True
    return br.requested_by == user.id and br.status == 'PENDING'


def _parse_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def _parse_amount(value):
    try:
        amount = Decimal(str(value).strip().replace(',', ''))
    except (InvalidOperation, AttributeError):
        return None, 'requested_amount must be a number'
    if not amount.is_finite() or amount <= 0:
        return None, 'requested_amount must be greater than 0'
    if amount > MAX_AMOUNT:
        return None, 'requested_amount is too large'
    return amount.quantize(Decimal('0.01')), None


def _request_data():
    """Form fields + uploaded files, whether sent as multipart or JSON."""
    if request.content_type and 'multipart' in request.content_type:
        files = request.files.getlist('files') + request.files.getlist('quotations')
        return request.form.to_dict(), files
    return (request.get_json(silent=True) or {}), []


def _validate_fields(data, partial=False, current=None):
    """Return ``(clean_dict, error_message)``. With ``partial`` only fields that
    are present are checked (edits); otherwise the required ones must be there."""
    clean = {}
    required = ['title', 'description', 'requested_amount', 'required_date']
    if not partial:
        for field in required:
            if data.get(field) in (None, ''):
                return None, f'{field} is required'

    if 'title' in data:
        title = str(data['title'] or '').strip()
        if not title:
            return None, 'title is required'
        if len(title) > 200:
            return None, 'title must be 200 characters or fewer'
        clean['title'] = title
    if 'description' in data:
        description = str(data['description'] or '').strip()
        if not description:
            return None, 'description is required'
        clean['description'] = description
    if 'requested_amount' in data:
        amount, problem = _parse_amount(data['requested_amount'])
        if problem:
            return None, problem
        clean['requested_amount'] = amount
    if 'remarks' in data:
        clean['remarks'] = (str(data['remarks']).strip() or None) if data['remarks'] is not None else None

    request_date = None
    if 'request_date' in data and data['request_date']:
        request_date = _parse_date(data['request_date'])
        if request_date is None:
            return None, 'request_date must be a valid date (YYYY-MM-DD)'
        clean['request_date'] = request_date
    elif not partial:
        clean['request_date'] = request_date = date.today()

    if 'required_date' in data and data['required_date']:
        required_date = _parse_date(data['required_date'])
        if required_date is None:
            return None, 'required_date must be a valid date (YYYY-MM-DD)'
        clean['required_date'] = required_date

    final_request = clean.get('request_date') or (current.request_date if current else None)
    final_required = clean.get('required_date') or (current.required_date if current else None)
    if final_request and final_required and final_required < final_request:
        return None, 'required_date must be on or after request_date'
    return clean, None


def _store_files(br, files, user):
    """Save validated ``files`` and add rows. Returns the absolute list of stored
    relative paths so the caller can clean up if the commit fails."""
    stored = []
    for f in files:
        meta = save_attachment(f, 'budget_requests', br.id)
        stored.append(meta['file_path'])
        db.session.add(BudgetRequestAttachment(budget_request_id=br.id, uploaded_by=user.id, **meta))
    return stored


def _notify_reviewers(br, requester):
    reviewer_ids = [
        u.id for u in User.query.filter(User.is_active == True, User.role.in_(BUDGET_REVIEWER_ROLES)).all()  # noqa: E712
        if u.id != requester.id
    ]
    notifications = []
    for uid in reviewer_ids:
        notif = Notification(
            user_id=uid, type='BUDGET_REQUEST',
            message=f'New budget request "{br.title}" from {requester.name}',
        )
        db.session.add(notif)
        notifications.append(notif)
    return notifications


# ---------------------------------------------------------------- routes
@budget_requests_bp.route('', methods=['GET'])
@jwt_required()
def list_budget_requests():
    user = _current_user()
    if not user:
        return error('User not found', 401)

    query = BudgetRequest.query
    if user.role not in BUDGET_VIEW_ALL_ROLES:
        filters = [BudgetRequest.requested_by == user.id]
        if user.department_id:
            filters.append(BudgetRequest.department_id == user.department_id)
        query = query.filter(or_(*filters))

    status = request.args.get('status')
    if status and status != 'ALL':
        query = query.filter(BudgetRequest.status == status)
    department_id = request.args.get('department_id')
    if department_id and user.role in BUDGET_VIEW_ALL_ROLES:
        try:
            query = query.filter(BudgetRequest.department_id == int(department_id))
        except ValueError:
            return error('department_id must be a number', 400)
    search = (request.args.get('search') or '').strip()
    if search:
        like = f'%{search}%'
        query = query.filter(or_(BudgetRequest.title.ilike(like), BudgetRequest.description.ilike(like)))

    rows = query.order_by(BudgetRequest.created_at.desc(), BudgetRequest.id.desc()).all()
    return success([br.to_dict(include_attachments=False) for br in rows])


@budget_requests_bp.route('', methods=['POST'])
@jwt_required()
def create_budget_request():
    user = _current_user()
    if not user:
        return error('User not found', 401)
    if user.role not in BUDGET_REQUESTER_ROLES:
        return error('Forbidden: your role cannot submit budget requests', 403)

    data, files = _request_data()
    clean, problem = _validate_fields(data)
    if problem:
        return error(problem, 400)
    files, problem = validate_attachments(files)
    if problem:
        return error(problem, 400)

    department_id = data.get('department_id') or user.department_id
    try:
        department_id = int(department_id) if department_id else None
    except (TypeError, ValueError):
        return error('department_id must be a number', 400)
    # Only the elevated roles may file on behalf of another department.
    if department_id != user.department_id and user.role not in ELEVATED_ROLES:
        department_id = user.department_id

    br = BudgetRequest(**clean, status='PENDING', requested_by=user.id, department_id=department_id)
    db.session.add(br)
    db.session.flush()

    stored = []
    try:
        stored = _store_files(br, files, user)
        notifications = _notify_reviewers(br, user)
        db.session.commit()
    except Exception:
        db.session.rollback()
        for path in stored:
            delete_file(path)
        raise

    for notif in notifications:
        emit_notification(notif.user_id, notif.to_dict())
    return success(br.to_dict(), 'Budget request submitted', 201)


@budget_requests_bp.route('/<int:request_id>', methods=['GET'])
@jwt_required()
def get_budget_request(request_id):
    user = _current_user()
    if not user:
        return error('User not found', 401)
    br = BudgetRequest.query.get_or_404(request_id)
    if not _can_view(user, br):
        return error('Forbidden', 403)
    return success({**br.to_dict(), 'can_manage': _can_manage(user, br),
                    'can_review': user.role in BUDGET_REVIEWER_ROLES and br.status == 'PENDING'})


@budget_requests_bp.route('/<int:request_id>', methods=['PUT'])
@jwt_required()
def update_budget_request(request_id):
    user = _current_user()
    if not user:
        return error('User not found', 401)
    br = BudgetRequest.query.get_or_404(request_id)
    if not _can_view(user, br):
        return error('Forbidden', 403)
    if not _can_manage(user, br):
        return error('Only the requester can edit a request, and only while it is Pending', 403)

    data, _ = _request_data()
    clean, problem = _validate_fields(data, partial=True, current=br)
    if problem:
        return error(problem, 400)
    for key, value in clean.items():
        setattr(br, key, value)
    db.session.commit()
    return success(br.to_dict(), 'Budget request updated')


@budget_requests_bp.route('/<int:request_id>', methods=['DELETE'])
@jwt_required()
def delete_budget_request(request_id):
    user = _current_user()
    if not user:
        return error('User not found', 401)
    br = BudgetRequest.query.get_or_404(request_id)
    if not _can_view(user, br):
        return error('Forbidden', 403)
    if not _can_manage(user, br):
        return error('Only the requester can delete a request, and only while it is Pending', 403)
    paths = [a.file_path for a in br.attachments]
    db.session.delete(br)
    db.session.commit()
    for path in paths:
        delete_file(path)
    return success({'id': request_id}, 'Budget request deleted')


@budget_requests_bp.route('/<int:request_id>/attachments', methods=['POST'])
@jwt_required()
def add_attachments(request_id):
    user = _current_user()
    if not user:
        return error('User not found', 401)
    br = BudgetRequest.query.get_or_404(request_id)
    if not _can_view(user, br):
        return error('Forbidden', 403)
    if not _can_manage(user, br):
        return error('Quotations can only be added by the requester while the request is Pending', 403)

    files = request.files.getlist('files') + request.files.getlist('quotations')
    files, problem = validate_attachments(files)
    if problem:
        return error(problem, 400)
    if not files:
        return error('No files provided', 400)

    stored = []
    try:
        stored = _store_files(br, files, user)
        db.session.commit()
    except Exception:
        db.session.rollback()
        for path in stored:
            delete_file(path)
        raise
    return success(br.to_dict(), f'{len(files)} file(s) uploaded', 201)


@budget_requests_bp.route('/<int:request_id>/attachments/<int:attachment_id>', methods=['DELETE'])
@jwt_required()
def delete_attachment(request_id, attachment_id):
    user = _current_user()
    if not user:
        return error('User not found', 401)
    br = BudgetRequest.query.get_or_404(request_id)
    if not _can_view(user, br):
        return error('Forbidden', 403)
    if not _can_manage(user, br):
        return error('Quotations can only be removed by the requester while the request is Pending', 403)
    attachment = BudgetRequestAttachment.query.filter_by(id=attachment_id, budget_request_id=br.id).first_or_404()
    path = attachment.file_path
    db.session.delete(attachment)
    db.session.commit()
    delete_file(path)
    return success(br.to_dict(), 'Attachment removed')


@budget_requests_bp.route('/<int:request_id>/review', methods=['PUT'])
@jwt_required()
def review_budget_request(request_id):
    user = _current_user()
    if not user:
        return error('User not found', 401)
    if user.role not in BUDGET_REVIEWER_ROLES:
        return error('Forbidden: only the Chairman, Principal or Finance can review budget requests', 403)
    br = BudgetRequest.query.get_or_404(request_id)

    data = request.get_json(silent=True) or {}
    status = data.get('status')
    if status not in ('APPROVED', 'REJECTED'):
        return error('status must be APPROVED or REJECTED', 400)
    if br.status != 'PENDING':
        return error('Only PENDING requests can be reviewed', 400)
    note = (str(data.get('review_note') or '').strip()) or None
    if status == 'REJECTED' and not note:
        return error('A note explaining the rejection is required', 400)

    br.status = status
    br.reviewed_by = user.id
    br.reviewed_at = datetime.now(timezone.utc)
    br.review_note = note

    notif = None
    if br.requested_by != user.id:
        notif = Notification(
            user_id=br.requested_by, type='BUDGET_REQUEST',
            message=f'Your budget request "{br.title}" was {status.lower()} by {user.name}',
        )
        db.session.add(notif)
    db.session.commit()
    if notif:
        emit_notification(notif.user_id, notif.to_dict())
    return success(br.to_dict(), f'Budget request {status.lower()}')
