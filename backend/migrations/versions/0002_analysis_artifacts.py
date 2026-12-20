"""Store analysis summaries and uploaded mesh asset metadata."""

from alembic import op
import sqlalchemy as sa


revision = "0002_analysis_artifacts"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("analysis_jobs", sa.Column("summary", sa.JSON(), nullable=True))
    op.add_column("analysis_jobs", sa.Column("results_artifact", sa.String(length=100), nullable=True))
    op.create_table(
        "assets",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("format", sa.String(length=8), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("assets")
    op.drop_column("analysis_jobs", "results_artifact")
    op.drop_column("analysis_jobs", "summary")
