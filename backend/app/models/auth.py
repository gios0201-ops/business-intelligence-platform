"""Пользователи, роли и хранение данных аутентификации (только persistence, без логики входа)."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    SmallInteger,
    String,
    Text,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import CODE_FORMAT_CHECK, Base, values_check

AUTH_METHODS = ("OTP", "DEV_LOGIN")

# Email хранится в нижнем регистре: уникальность без учёта регистра обычным UNIQUE.
EMAIL_NORMALIZED = "email = lower(email) AND position('@' in email) > 1"


class AppUser(Base):
    """Пользователь. Записи заводит ADMIN; email в миграциях и seed не хранится."""

    __tablename__ = "app_user"
    __table_args__ = (CheckConstraint(EMAIL_NORMALIZED, name="email_normalized"),)

    user_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    full_name: Mapped[str | None] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Role(Base):
    """Роль (D17): USER, ADMIN; модель M:N допускает будущие роли."""

    __tablename__ = "role"
    __table_args__ = (CheckConstraint(CODE_FORMAT_CHECK, name="code_format"),)

    role_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))


class UserRole(Base):
    """Членство пользователя в роли; составной PK запрещает дубли."""

    __tablename__ = "user_role"

    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.user_id"), primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("role.role_id"), primary_key=True)


class AuthOtp(Base):
    """Одноразовый код входа. Хранится только хэш кода, не сам код."""

    __tablename__ = "auth_otp"
    __table_args__ = (
        CheckConstraint(EMAIL_NORMALIZED, name="email_normalized"),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
        # Код либо использован, либо аннулирован более новым кодом — не то и другое сразу.
        CheckConstraint(
            "consumed_at IS NULL OR invalidated_at IS NULL", name="single_terminal_state"
        ),
        Index("ix_auth_otp_email_created", "email", "created_at"),
    )

    otp_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    email: Mapped[str] = mapped_column(String(320))
    code_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_ip: Mapped[str | None] = mapped_column(INET)
    # Код вытеснен более новым кодом или исчерпал попытки (миграция 0010).
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserSession(Base):
    """Серверная сессия. Хранится только хэш токена, не сам токен."""

    __tablename__ = "user_session"
    __table_args__ = (
        values_check("auth_method", AUTH_METHODS, "auth_method"),
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
    )

    session_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.user_id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(255), unique=True)
    auth_method: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_agent: Mapped[str | None] = mapped_column(Text)
    ip: Mapped[str | None] = mapped_column(INET)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
