"""ORM-модели схемы БД v1 (docs/architecture/database-v1.md).

Импорт всех модулей регистрирует таблицы в Base.metadata (используется Alembic).
"""

from app.models.audit import AppSetting, AuditLog
from app.models.auth import AppUser, AuthOtp, Role, UserRole, UserSession
from app.models.base import Base
from app.models.dimensions import (
    DimCategory,
    DimGgeGroup,
    DimGroup,
    DimLimitArticle,
    DimPeriod,
    DimPersonnelGroup,
    DimSite,
    PlanVersion,
)
from app.models.finance import FactFinance, FactOpeningBalance, FactPlanFinance, MapSourceArticle
from app.models.headcount import FactHeadcount
from app.models.imports import (
    DatasetVersionActive,
    DatasetVersionLog,
    ImportBatch,
    ImportBatchError,
    PeriodActualization,
    PeriodDataStatus,
    PeriodStatusLog,
)
from app.models.incident import IncidentTable
from app.models.limits import (
    FactGgeLimitInput,
    FactLimitActualSnapshot,
    FactLimitInput,
    MapLimitArticleCategory,
)

__all__ = [
    "AppSetting",
    "AppUser",
    "AuditLog",
    "AuthOtp",
    "Base",
    "DatasetVersionActive",
    "DatasetVersionLog",
    "DimCategory",
    "DimGgeGroup",
    "DimGroup",
    "DimLimitArticle",
    "DimPeriod",
    "DimPersonnelGroup",
    "DimSite",
    "FactFinance",
    "FactGgeLimitInput",
    "FactHeadcount",
    "FactLimitActualSnapshot",
    "FactLimitInput",
    "FactOpeningBalance",
    "FactPlanFinance",
    "ImportBatch",
    "ImportBatchError",
    "IncidentTable",
    "MapLimitArticleCategory",
    "MapSourceArticle",
    "PeriodActualization",
    "PeriodDataStatus",
    "PeriodStatusLog",
    "PlanVersion",
    "Role",
    "UserRole",
    "UserSession",
]
