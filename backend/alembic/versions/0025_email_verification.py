"""Email verification state for application-owned accounts.

Revision ID: 0025_email_verification
Revises: 0024_custom_auth
Create Date: 2026-12-07

Additive and data-preserving: one nullable column. Existing users keep their
ids, emails, memberships and owned resources, and start unverified (NULL).
Verification tokens are stateless signed JWTs (typ=email_verification) bound
to the user id and current email address, so no token table is needed.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0025_email_verification"
down_revision: Union[str, None] = "0024_custom_auth"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "email_verified_at")
