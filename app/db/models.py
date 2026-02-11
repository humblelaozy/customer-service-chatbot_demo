"""
业务数据库 ORM 模型（与 PRD 数据契约一致）。

表：user, session, ticket, message, qa, quality_score。
向量库使用现有 app/integrations/vector_store（data/vectors.db），不在此重复。
"""

from datetime import datetime
from enum import Enum as PyEnum
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, Boolean
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    sessions: Mapped[list["Session"]] = relationship("Session", back_populates="user")
    tickets: Mapped[list["Ticket"]] = relationship("Ticket", back_populates="user")


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(256), default="新对话")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    transferred: Mapped[bool] = mapped_column(Boolean, default=False)  # 是否已转人工
    ticket_id: Mapped[Optional[int]] = mapped_column(ForeignKey("tickets.id"), nullable=True, index=True)

    user: Mapped["User"] = relationship("User", back_populates="sessions")
    ticket: Mapped[Optional["Ticket"]] = relationship("Ticket", foreign_keys=[ticket_id])
    messages: Mapped[list["Message"]] = relationship(
        "Message",
        back_populates="session",
        foreign_keys="Message.session_id",
    )


class TicketStatus(str, PyEnum):
    UNRESOLVED = "unresolved"   # 未解决
    IN_PROGRESS = "in_progress" # 解决中
    RESOLVED = "resolved"      # 已解决


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=TicketStatus.UNRESOLVED.value,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    session: Mapped["Session"] = relationship(
        "Session",
        foreign_keys=[session_id],
    )
    user: Mapped["User"] = relationship("User", back_populates="tickets")
    messages: Mapped[list["Message"]] = relationship(
        "Message",
        back_populates="ticket",
        foreign_keys="Message.ticket_id",
    )
    quality_score: Mapped[Optional["QualityScore"]] = relationship(
        "QualityScore",
        back_populates="ticket",
        uselist=False,
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sessions.id"), nullable=True, index=True)
    ticket_id: Mapped[Optional[int]] = mapped_column(ForeignKey("tickets.id"), nullable=True, index=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False)  # user / assistant / agent
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # 可选：qa / vector / llm
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    session: Mapped[Optional["Session"]] = relationship(
        "Session",
        back_populates="messages",
        foreign_keys=[session_id],
    )
    ticket: Mapped[Optional["Ticket"]] = relationship(
        "Ticket",
        back_populates="messages",
        foreign_keys=[ticket_id],
    )


class QA(Base):
    """应用内 QA 库（知识库生成的问答对，员工端首轮检索）。可与 config 中 qa_store 指向同表。"""
    __tablename__ = "qa_pairs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class UploadRecord(Base):
    """知识库文件上传处理记录。"""
    __tablename__ = "upload_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_name: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="processing")  # processing / success / failed
    chunks_count: Mapped[int] = mapped_column(Integer, default=0)
    qa_count: Mapped[int] = mapped_column(Integer, default=0)
    error_msg: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class QualityScore(Base):
    __tablename__ = "quality_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), nullable=False, unique=True, index=True)
    accuracy_score: Mapped[int] = mapped_column(Integer, nullable=False)   # 1-5
    attitude_score: Mapped[int] = mapped_column(Integer, nullable=False)   # 1-5
    timeliness_score: Mapped[int] = mapped_column(Integer, nullable=False) # 1-5
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    ticket: Mapped["Ticket"] = relationship("Ticket", back_populates="quality_score")
