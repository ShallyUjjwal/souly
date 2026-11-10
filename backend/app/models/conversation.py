import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.analysis import Analysis
    from app.models.dataset import Dataset

MESSAGE_ROLES = ("user", "assistant", "system")


class Conversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A thread of follow-up questions/answers scoped to one Dataset."""

    __tablename__ = "conversations"

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="conversations")
    messages: Mapped[list["ConversationMessage"]] = relationship(
        "ConversationMessage", back_populates="conversation", cascade="all, delete-orphan", passive_deletes=True
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"Conversation(id={self.id!r}, title={self.title!r})"


class ConversationMessage(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A single turn (user/assistant/system) inside a Conversation."""

    __tablename__ = "conversation_messages"
    __table_args__ = (CheckConstraint(f"role IN {MESSAGE_ROLES}", name="ck_conversation_messages_role"),)

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # If this message was answered using a specific Analysis, keep a pointer to it, but
    # don't cascade-delete the message if that Analysis is later removed.
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("analyses.id", ondelete="SET NULL"), nullable=True
    )

    conversation: Mapped["Conversation"] = relationship("Conversation", back_populates="messages")
    analysis: Mapped["Analysis | None"] = relationship("Analysis")

    def __repr__(self) -> str:  # pragma: no cover
        return f"ConversationMessage(id={self.id!r}, role={self.role!r})"
