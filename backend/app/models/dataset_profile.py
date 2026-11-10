import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import ForeignKey
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.dataset import Dataset


class DatasetProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The single current profiling result for a Dataset (replaced wholesale on re-profile)."""

    __tablename__ = "dataset_profiles"

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    profile_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="profile")

    def __repr__(self) -> str:  # pragma: no cover
        return f"DatasetProfile(id={self.id!r}, dataset_id={self.dataset_id!r})"
