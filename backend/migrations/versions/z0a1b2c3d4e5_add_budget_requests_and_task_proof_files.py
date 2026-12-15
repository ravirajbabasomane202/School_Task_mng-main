"""budget requests (+ quotation attachments) and multi-file task proof

Revision ID: z0a1b2c3d4e5
Revises: y9z0a1b2c3d4
Create Date: 2026-12-14
"""
import os
import re

from alembic import op
import sqlalchemy as sa


revision = 'z0a1b2c3d4e5'
down_revision = 'y9z0a1b2c3d4'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'budget_requests',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('requested_amount', sa.Numeric(14, 2), nullable=False),
        sa.Column('request_date', sa.Date(), nullable=False),
        sa.Column('required_date', sa.Date(), nullable=False),
        sa.Column('remarks', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='PENDING'),
        sa.Column('department_id', sa.Integer(), nullable=True),
        sa.Column('requested_by', sa.Integer(), nullable=False),
        sa.Column('reviewed_by', sa.Integer(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('review_note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['department_id'], ['departments.id']),
        sa.ForeignKeyConstraint(['requested_by'], ['users.id']),
        sa.ForeignKeyConstraint(['reviewed_by'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_budget_requests_status', 'budget_requests', ['status'])
    op.create_index('ix_budget_requests_department_id', 'budget_requests', ['department_id'])
    op.create_index('ix_budget_requests_requested_by', 'budget_requests', ['requested_by'])

    op.create_table(
        'budget_request_attachments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('budget_request_id', sa.Integer(), nullable=False),
        sa.Column('file_path', sa.String(length=500), nullable=False),
        sa.Column('original_filename', sa.String(length=255), nullable=False),
        sa.Column('mime_type', sa.String(length=150), nullable=True),
        sa.Column('file_size', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('uploaded_by', sa.Integer(), nullable=True),
        sa.Column('uploaded_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['budget_request_id'], ['budget_requests.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['uploaded_by'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('file_path'),
    )
    op.create_index('ix_budget_request_attachments_budget_request_id',
                    'budget_request_attachments', ['budget_request_id'])

    op.create_table(
        'task_proof_files',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('task_id', sa.Integer(), nullable=False),
        sa.Column('file_path', sa.String(length=500), nullable=False),
        sa.Column('original_filename', sa.String(length=255), nullable=False),
        sa.Column('mime_type', sa.String(length=150), nullable=True),
        sa.Column('file_size', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('uploaded_by', sa.Integer(), nullable=True),
        sa.Column('uploaded_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['task_id'], ['tasks.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['uploaded_by'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('file_path'),
    )
    op.create_index('ix_task_proof_files_task_id', 'task_proof_files', ['task_id'])

    # Carry every existing single proof over, so older tasks keep their proof in
    # the new list. tasks.proof_path stays as it is (the "latest proof" pointer).
    bind = op.get_bind()
    rows = bind.execute(sa.text(
        "SELECT id, proof_path, assigned_to FROM tasks WHERE proof_path IS NOT NULL AND proof_path <> ''"
    )).fetchall()
    for task_id, proof_path, assigned_to in rows:
        # stored as <uuid>_<original name>; recover the original name for display
        base = os.path.basename(proof_path)
        name = re.sub(r'^[0-9a-f]{32}_', '', base) or base
        bind.execute(sa.text(
            "INSERT INTO task_proof_files (task_id, file_path, original_filename, file_size, uploaded_by) "
            "VALUES (:t, :p, :n, 0, :u)"
        ), {'t': task_id, 'p': proof_path, 'n': name, 'u': assigned_to})


def downgrade():
    op.drop_index('ix_task_proof_files_task_id', table_name='task_proof_files')
    op.drop_table('task_proof_files')
    op.drop_index('ix_budget_request_attachments_budget_request_id', table_name='budget_request_attachments')
    op.drop_table('budget_request_attachments')
    op.drop_index('ix_budget_requests_requested_by', table_name='budget_requests')
    op.drop_index('ix_budget_requests_department_id', table_name='budget_requests')
    op.drop_index('ix_budget_requests_status', table_name='budget_requests')
    op.drop_table('budget_requests')
