"""Persist asynchronous LLM learning-guide tasks."""

import sqlalchemy as sa
from alembic import op


revision = "20260901_03"
down_revision = "20260901_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "learning_guide_tasks",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column("plan_id", sa.String(length=40), sa.ForeignKey("path_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=64), nullable=False),
        sa.Column("skill_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("stage", sa.String(length=64), nullable=False, server_default="queued"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("message", sa.String(length=512), nullable=False, server_default="学习计划任务已创建"),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_learning_guide_tasks_plan_id", "learning_guide_tasks", ["plan_id"])
    op.create_index("ix_learning_guide_tasks_owner_id", "learning_guide_tasks", ["owner_id"])
    op.create_index("ix_learning_guide_tasks_skill_id", "learning_guide_tasks", ["skill_id"])
    op.create_index("ix_learning_guide_tasks_status", "learning_guide_tasks", ["status"])


def downgrade() -> None:
    op.drop_table("learning_guide_tasks")
