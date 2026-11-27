"""initial schema: builds, iterations, eval_results, change_log

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "builds",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("stage", sa.String(32), nullable=True),
        sa.Column("brief", sa.Text(), nullable=False),
        sa.Column("docs_dir", sa.Text(), nullable=False),
        sa.Column("run_id", sa.String(128), nullable=True),
        sa.Column("run_dir", sa.Text(), nullable=True),
        sa.Column("agent_id", sa.String(128), nullable=True),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("scorecard", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_builds_status", "builds", ["status"])
    op.create_table(
        "iterations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("build_id", sa.String(32), sa.ForeignKey("builds.id", ondelete="CASCADE"), nullable=False),
        sa.Column("iteration", sa.Integer(), nullable=False),
        sa.Column("target_class", sa.String(32), nullable=True),
        sa.Column("patch_kind", sa.String(64), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("train_before", sa.Float(), nullable=False),
        sa.Column("train_after", sa.Float(), nullable=True),
        sa.Column("test_before", sa.Float(), nullable=False),
        sa.Column("test_after", sa.Float(), nullable=True),
        sa.Column("kept", sa.Boolean(), nullable=False),
        sa.Column("diff", sa.Text(), nullable=False),
    )
    op.create_index("ix_iterations_build_id", "iterations", ["build_id"])
    op.create_table(
        "eval_results",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("build_id", sa.String(32), sa.ForeignKey("builds.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(64), nullable=False),
        sa.Column("case_id", sa.String(32), nullable=False),
        sa.Column("split", sa.String(8), nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("failure_class", sa.String(32), nullable=True),
        sa.Column("decided_by", sa.String(32), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
    )
    op.create_index("ix_eval_results_build_id", "eval_results", ["build_id"])
    op.create_index("ix_eval_results_label", "eval_results", ["label"])
    op.create_table(
        "change_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("build_id", sa.String(32), sa.ForeignKey("builds.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stage", sa.String(32), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
    )
    op.create_index("ix_change_log_build_id", "change_log", ["build_id"])


def downgrade() -> None:
    op.drop_table("change_log")
    op.drop_table("eval_results")
    op.drop_table("iterations")
    op.drop_table("builds")
