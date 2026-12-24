"""Identity and tenancy models: users, organizations, memberships."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import MYSQL_TABLE_OPTIONS, datetime6
from app.models.mixins import TimestampMixin


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        CheckConstraint("system_role IN ('super_admin', 'user')", name="ck_users_system_role"),
        CheckConstraint("token_version >= 0", name="ck_users_token_version"),
        Index("ix_users_system_role_active", "system_role", "is_active"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    system_role: Mapped[str] = mapped_column(
        String(20), nullable=False, default="user", server_default=text("'user'")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    last_login_at: Mapped[datetime | None] = mapped_column(datetime6(), nullable=True)

    organization_memberships: Mapped[list[OrganizationMember]] = relationship(
        back_populates="user", passive_deletes=True
    )
    created_organizations: Mapped[list[Organization]] = relationship(
        back_populates="creator", foreign_keys="Organization.created_by_id"
    )
    uploaded_datasets: Mapped[list[Dataset]] = relationship(
        back_populates="uploader", foreign_keys="Dataset.uploaded_by_id"
    )
    created_mappings: Mapped[list[ColumnMapping]] = relationship(
        back_populates="creator", foreign_keys="ColumnMapping.created_by_id"
    )
    created_jobs: Mapped[list[ReconciliationJob]] = relationship(
        back_populates="creator", foreign_keys="ReconciliationJob.created_by_id"
    )
    assigned_exceptions: Mapped[list[ExceptionRecord]] = relationship(
        back_populates="assignee", foreign_keys="ExceptionRecord.assignee_id"
    )
    exception_comments: Mapped[list[ExceptionComment]] = relationship(
        back_populates="author", foreign_keys="ExceptionComment.author_id"
    )
    exception_history_events: Mapped[list[ExceptionHistory]] = relationship(
        back_populates="actor", foreign_keys="ExceptionHistory.actor_id"
    )
    generated_reports: Mapped[list[Report]] = relationship(
        back_populates="generator", foreign_keys="Report.generated_by_id"
    )
    audit_logs: Mapped[list[AuditLog]] = relationship(
        back_populates="actor", foreign_keys="AuditLog.actor_user_id"
    )
    notification_logs: Mapped[list[NotificationLog]] = relationship(
        back_populates="user", foreign_keys="NotificationLog.user_id"
    )
    revoked_tokens: Mapped[list[RevokedToken]] = relationship(
        back_populates="user", passive_deletes=True
    )


class Organization(TimestampMixin, Base):
    __tablename__ = "organizations"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_organizations_slug"),
        Index("ix_organizations_created_by", "created_by_id"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT", name="fk_organizations_created_by_id"), nullable=False
    )

    creator: Mapped[User] = relationship(back_populates="created_organizations", foreign_keys=[created_by_id])
    members: Mapped[list[OrganizationMember]] = relationship(
        back_populates="organization", passive_deletes=True
    )
    datasets: Mapped[list[Dataset]] = relationship(back_populates="organization")
    column_mappings: Mapped[list[ColumnMapping]] = relationship(back_populates="organization")
    reconciliation_jobs: Mapped[list[ReconciliationJob]] = relationship(back_populates="organization")
    reconciliation_attempts: Mapped[list[ReconciliationAttempt]] = relationship(
        back_populates="organization"
    )
    reconciliation_results: Mapped[list[ReconciliationResult]] = relationship(
        back_populates="organization"
    )
    reconciliation_details: Mapped[list[ReconciliationDetail]] = relationship(
        back_populates="organization"
    )
    exceptions: Mapped[list[ExceptionRecord]] = relationship(
        back_populates="organization", foreign_keys="ExceptionRecord.organization_id"
    )
    exception_comments: Mapped[list[ExceptionComment]] = relationship(back_populates="organization")
    exception_history_entries: Mapped[list[ExceptionHistory]] = relationship(
        back_populates="organization"
    )
    reports: Mapped[list[Report]] = relationship(back_populates="organization")
    audit_logs: Mapped[list[AuditLog]] = relationship(back_populates="organization")
    notification_logs: Mapped[list[NotificationLog]] = relationship(back_populates="organization")


class OrganizationMember(TimestampMixin, Base):
    __tablename__ = "organization_members"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_org_members_org_user"),
        CheckConstraint(
            "role IN ('administrator', 'analyst', 'viewer')", name="ck_org_members_role"
        ),
        Index("ix_org_members_user", "user_id"),
        Index("ix_org_members_org_role", "organization_id", "role"),
        MYSQL_TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("organizations.id", ondelete="CASCADE", name="fk_organization_members_organization_id"),
        nullable=False,
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE", name="fk_organization_members_user_id"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)

    organization: Mapped[Organization] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="organization_memberships")
