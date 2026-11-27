"""SQLAlchemy 2.0 models. Files under runs/ stay the source of truth; the DB indexes builds for the API."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Build(Base):
    __tablename__ = "builds"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)  # queued|running|succeeded|failed
    stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    brief: Mapped[str] = mapped_column(Text)
    docs_dir: Mapped[str] = mapped_column(Text)
    run_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    run_dir: Mapped[str | None] = mapped_column(Text, nullable=True)
    agent_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    model: Mapped[str] = mapped_column(String(128))
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    scorecard: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    iterations: Mapped[list["Iteration"]] = relationship(back_populates="build", cascade="all, delete-orphan")
    eval_results: Mapped[list["EvalResultRow"]] = relationship(back_populates="build", cascade="all, delete-orphan")
    changes: Mapped[list["ChangeLog"]] = relationship(back_populates="build", cascade="all, delete-orphan")


class Iteration(Base):
    __tablename__ = "iterations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    build_id: Mapped[str] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"), index=True)
    iteration: Mapped[int] = mapped_column(Integer)
    target_class: Mapped[str | None] = mapped_column(String(32), nullable=True)
    patch_kind: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rationale: Mapped[str] = mapped_column(Text, default="")
    train_before: Mapped[float] = mapped_column(Float)
    train_after: Mapped[float | None] = mapped_column(Float, nullable=True)
    test_before: Mapped[float] = mapped_column(Float)
    test_after: Mapped[float | None] = mapped_column(Float, nullable=True)
    kept: Mapped[bool] = mapped_column(Boolean, default=False)
    diff: Mapped[str] = mapped_column(Text, default="")

    build: Mapped[Build] = relationship(back_populates="iterations")


class EvalResultRow(Base):
    __tablename__ = "eval_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    build_id: Mapped[str] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(64), index=True)  # baseline | iter1.. | final | regression-*
    case_id: Mapped[str] = mapped_column(String(32))
    split: Mapped[str] = mapped_column(String(8))
    category: Mapped[str] = mapped_column(String(16))
    passed: Mapped[bool] = mapped_column(Boolean)
    failure_class: Mapped[str | None] = mapped_column(String(32), nullable=True)
    decided_by: Mapped[str] = mapped_column(String(32))
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    build: Mapped[Build] = relationship(back_populates="eval_results")


class ChangeLog(Base):
    __tablename__ = "change_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    build_id: Mapped[str] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    message: Mapped[str] = mapped_column(Text)

    build: Mapped[Build] = relationship(back_populates="changes")
