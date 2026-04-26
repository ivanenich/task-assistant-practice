from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


class AwareDateTime(TypeDecorator[datetime]):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: object) -> str | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Datetime values must be timezone-aware.")
        return value.isoformat()

    def process_result_value(self, value: str | None, dialect: object) -> datetime | None:
        if value is None:
            return None
        return datetime.fromisoformat(value)


class Base(DeclarativeBase):
    pass


class UserSession(Base):
    __tablename__ = "user_sessions"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    auth_state: Mapped[str] = mapped_column(String(32), default="awaiting_password")
    dialog_state: Mapped[str] = mapped_column(String(32), default="awaiting_password")
    draft_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    pending_input: Mapped[str | None] = mapped_column(Text, nullable=True)
    pending_transcript_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(AwareDateTime)


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(160))
    raw_input: Mapped[str] = mapped_column(Text)
    transcript_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_text: Mapped[str] = mapped_column(Text)
    deadline_at: Mapped[datetime] = mapped_column(AwareDateTime)
    status: Mapped[str] = mapped_column(String(32), default="active")
    created_at: Mapped[datetime] = mapped_column(AwareDateTime)
    created_by_chat_id: Mapped[int] = mapped_column(BigInteger)

    recipients: Mapped[list["TaskRecipient"]] = relationship(
        back_populates="task",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class TaskRecipient(Base):
    __tablename__ = "task_recipients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    employee_key: Mapped[str] = mapped_column(String(100))
    employee_full_name: Mapped[str] = mapped_column(String(200))
    employee_email: Mapped[str] = mapped_column(String(200))
    initial_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    reminder_day_before_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    reminder_due_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    reminder_overdue_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    cancelled_notice_sent: Mapped[bool] = mapped_column(Boolean, default=False)

    task: Mapped[Task] = relationship(back_populates="recipients")
