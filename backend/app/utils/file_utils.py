import os
import uuid
from werkzeug.utils import secure_filename
from flask import current_app


ALLOWED_EXTENSIONS = {'pdf', 'png', 'jpg', 'jpeg', 'doc', 'docx', 'xlsx', 'xls', 'txt'}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def save_task_attachment(file, task_id):
    """Save an uploaded file and return the relative path from server root.

    FIX (Issue 14): attachment_path stored in DB must be a relative path rooted at
    the server root (e.g. uploads/tasks/42/abc_file.pdf) so that TaskDetail.tsx can
    construct the correct download URL:
        baseServerUrl + '/' + attachment_path.replace(/^\\/+/, '')
    Storing an absolute OS path (e.g. /home/.../backend/uploads/...) would produce
    a broken URL like http://localhost:5000//home/... .
    """
    if not file or not allowed_file(file.filename):
        return None

    filename = secure_filename(file.filename)
    unique_name = f"{uuid.uuid4().hex}_{filename}"
    task_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'tasks', str(task_id))
    os.makedirs(task_dir, exist_ok=True)

    abs_path = os.path.join(task_dir, unique_name)
    file.save(abs_path)

    # Always return forward-slash relative path from server root (never absolute)
    rel_path = os.path.join('uploads', 'tasks', str(task_id), unique_name)
    return rel_path.replace('\\', '/')


def delete_file(rel_path):
    """Delete a file given its server-root-relative path (e.g. uploads/tasks/42/file.pdf).

    FIX (Issue 14): Original used os.path.dirname(UPLOAD_FOLDER) to go one level up,
    which is fragile and breaks if UPLOAD_FOLDER itself is not directly under the
    project root. Resolve from the project root (parent of UPLOAD_FOLDER) instead,
    and guard against path traversal with os.path.abspath checks.
    """
    if not rel_path:
        return
    # Project root = parent directory of UPLOAD_FOLDER
    upload_folder = current_app.config['UPLOAD_FOLDER']
    project_root = os.path.dirname(os.path.abspath(upload_folder))
    abs_path = os.path.abspath(os.path.join(project_root, rel_path))

    # Safety: ensure the resolved path is still inside the project root
    if not abs_path.startswith(project_root):
        return

    if os.path.exists(abs_path):
        os.remove(abs_path)


# ----------------------------------------------------------------------
# Multi-file attachments (budget request quotations, proof of completion)
#
# One validation + storage path for every "several files with this record"
# feature, so the allowed formats, size limits and error messages are identical
# everywhere (and mirrored by the frontend in src/utils/attachments.ts).
# ----------------------------------------------------------------------
ATTACHMENT_EXTENSIONS = {
    # images
    'jpg', 'jpeg', 'png', 'gif', 'webp', 'svg',
    # documents
    'pdf', 'doc', 'docx', 'txt', 'rtf', 'odt',
    # spreadsheets
    'xls', 'xlsx', 'csv', 'ods',
    # presentations
    'ppt', 'pptx', 'odp',
    # other business documents
    'zip',
}
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024   # 10 MB per file
MAX_ATTACHMENTS_PER_REQUEST = 10          # files accepted in one upload request


def file_extension(filename):
    return filename.rsplit('.', 1)[1].lower() if filename and '.' in filename else ''


def _stream_size(file):
    """Size in bytes of an uploaded werkzeug FileStorage without consuming it."""
    stream = file.stream
    position = stream.tell()
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(position)
    return size


def validate_attachment(file):
    """Return ``None`` when ``file`` may be stored, else a clear error message."""
    name = (getattr(file, 'filename', '') or '').strip()
    if not name:
        return 'A file without a name was received.'
    ext = file_extension(name)
    if ext not in ATTACHMENT_EXTENSIONS:
        allowed = ', '.join(sorted(e.upper() for e in ATTACHMENT_EXTENSIONS))
        return f'"{name}" is not a supported file type. Allowed types: {allowed}.'
    size = _stream_size(file)
    if size == 0:
        return f'"{name}" is empty.'
    if size > MAX_ATTACHMENT_BYTES:
        limit_mb = MAX_ATTACHMENT_BYTES // (1024 * 1024)
        return f'"{name}" is too large ({size / (1024 * 1024):.1f} MB). The maximum size per file is {limit_mb} MB.'
    return None


def validate_attachments(files):
    """Validate a batch. Returns ``(files, error)``: the usable files (blank
    file inputs dropped) and the first error message, if any. Nothing is stored
    when there is an error, so a rejected request never leaves partial uploads."""
    files = [f for f in files if f is not None and (getattr(f, 'filename', '') or '').strip()]
    if len(files) > MAX_ATTACHMENTS_PER_REQUEST:
        return files, f'You can upload at most {MAX_ATTACHMENTS_PER_REQUEST} files at a time.'
    for f in files:
        problem = validate_attachment(f)
        if problem:
            return files, problem
    return files, None


def save_attachment(file, *subdirs):
    """Store ``file`` under UPLOAD_FOLDER/<subdirs>/ and return a metadata dict.

    ``file_path`` is a server-root-relative, forward-slash path (e.g.
    ``uploads/budget_requests/7/ab12_quote.pdf``) like every other stored path,
    so it can be served by the authorised /uploads route. The caller must have
    validated the file already (``validate_attachments``).
    """
    original = secure_filename(file.filename) or 'file'
    unique_name = f'{uuid.uuid4().hex}_{original}'
    target_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], *[str(s) for s in subdirs])
    os.makedirs(target_dir, exist_ok=True)
    abs_path = os.path.join(target_dir, unique_name)
    size = _stream_size(file)
    file.save(abs_path)
    rel_path = os.path.join('uploads', *[str(s) for s in subdirs], unique_name).replace('\\', '/')
    return {
        'file_path': rel_path,
        'original_filename': original,
        'mime_type': file.mimetype or None,
        'file_size': size,
    }


def attachment_to_dict(row):
    """Common JSON shape of a stored attachment row (budget quotation / task proof)."""
    return {
        'id': row.id,
        'file_name': row.original_filename,
        'file_path': row.file_path,
        'file_type': file_extension(row.original_filename),
        'mime_type': row.mime_type,
        'file_size': row.file_size,
        'uploaded_by': row.uploaded_by,
        'uploaded_at': row.uploaded_at.isoformat() if row.uploaded_at else None,
    }
