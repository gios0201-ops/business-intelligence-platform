# Modified for the Nova BI demo edition. See NOTICE.
"""HTTP-контракт `/api/v1/admin/imports` (этап 11, D78–D83).

Файлы — синтетические книги, собранные программно; год 2027; адреса — `example.test`.
"""

import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from openpyxl import load_workbook
from sqlalchemy import Engine, event, text

from app.core.config import get_settings
from app.core.database import get_engine
from app.main import app
from app.services.imports.application import versioning
from app.services.imports.references import ReferenceData
from tests.integration.auth_helpers import (
    CSRF_HEADERS,
    auth_settings,
    create_session,
    create_user,
    email,
)
from tests.integration.conftest import reset_imports_and_users
from tests.integration.imports_admin_helpers import YEAR, audit_actions, fact_rows, stored_files
from tests.integration.imports_helpers import (
    ARTICLE_MATERIALS,
    build_workbook,
    count_rows,
    fact_row,
    references_of,
    set_period_status,
)
from tests.observability_helpers import JsonLogCapture, sample

IMPORTS = "/api/v1/admin/imports"
RID = "0badc0de0badc0de0badc0de0badc0de"
COOKIE = "nova_bi_session"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LIST_KEYS = [
    "batch_id",
    # Оригинал файла удалён из хранилища; загрузка и её история остались (D149).
    "file_deleted",
    "dataset_type",
    "status",
    "source_system",
    "original_filename",
    "created_at",
    "created_by",
    "applied_at",
    "year",
    "version_no",
    "period_from",
    "period_to",
    "counts",
]
# Строка истории: те же поля плюс признак и причина запрета отката (Phase 1.1).
HISTORY_KEYS = [
    *LIST_KEYS,
    "can_rollback",
    "rollback_block_reason",
    # Активация сохранённой версии и отмена непринятой загрузки (2.5B, D138/D139),
    # scope версии для выбора периодов (2.5C, D140).
    "active_periods",
    "scope_periods",
    "is_fully_active",
    "can_activate",
    "activation_block_reason",
    "can_cancel",
    "cancel_block_reason",
]
DETAIL_KEYS = [
    *LIST_KEYS,
    "validated_at",
    "applied_by",
    "unit",
    "plan_version",
    "can_apply",
    "apply_block_reason",
    "can_rollback",
    "rollback_block_reason",
    "can_activate",
    "activation_block_reason",
    "is_fully_active",
    "can_cancel",
    "cancel_block_reason",
    "can_delete_file",
    "file_delete_block_reason",
    "summary",
    "active_periods",
    "scope_periods",
    "replaced_versions",
    "closed_periods",
    "issues",
]


@dataclass
class ImportsHttp:
    client: TestClient
    engine: Engine
    storage_dir: Path
    references: ReferenceData
    admin_id: int
    admin_token: str
    user_token: str

    def call(self, method: str, path: str, token: str | None = None, **kwargs: Any) -> Response:
        self.client.cookies.clear()
        if token is not None:
            self.client.cookies.set(COOKIE, token)
        if method != "GET":
            kwargs["headers"] = {**CSRF_HEADERS, **kwargs.get("headers", {})}
        try:
            return self.client.request(method, path, **kwargs)
        finally:
            self.client.cookies.clear()

    def admin(self, method: str, path: str, **kwargs: Any) -> Response:
        return self.call(method, path, self.admin_token, **kwargs)

    def workbook(self, dataset_type: str, rows: list[dict[str, Any]], **kwargs: Any) -> bytes:
        return build_workbook(dataset_type, self.references, rows, **kwargs)

    def upload(
        self,
        dataset_type: str | None,
        payload: bytes,
        *,
        file_name: str = "upload.xlsx",
        content_type: str = XLSX,
        data: dict[str, str] | None = None,
        token: str | None = None,
    ) -> Response:
        fields = {} if dataset_type is None else {"dataset_type": dataset_type}
        return self.call(
            "POST",
            IMPORTS,
            token or self.admin_token,
            data={**fields, **(data or {})},
            files={"file": (file_name, payload, content_type)},
        )

    def uploaded(self, dataset_type: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
        response = self.upload(dataset_type, self.workbook(dataset_type, rows))
        assert response.status_code == 201, response.text
        return response.json()


@pytest.fixture
def http(migrated: Engine, storage_dir: Path) -> Iterator[ImportsHttp]:
    reset_imports_and_users(migrated)
    settings = auth_settings(import_storage_dir=storage_dir)
    admin_id = create_user(migrated, email("imports-admin"), roles=("ADMIN",))
    user_id = create_user(migrated, email("imports-reader"), roles=("USER",))
    app.dependency_overrides[get_engine] = lambda: migrated
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield ImportsHttp(
                client=client,
                engine=migrated,
                storage_dir=storage_dir,
                references=references_of(migrated),
                admin_id=admin_id,
                admin_token=create_session(migrated, admin_id),
                user_token=create_session(migrated, user_id),
            )
    finally:
        app.dependency_overrides.pop(get_engine, None)
        app.dependency_overrides.pop(get_settings, None)
        reset_imports_and_users(migrated)


def error(response: Response, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body = response.json()["error"]
    assert body["code"] == code
    assert response.headers["cache-control"] == "no-store"
    return body


def active_versions(engine: Engine) -> int:
    return count_rows(engine, "dataset_version_active")


# --- доступ ------------------------------------------------------------------------------------


def test_only_admin_can_use_imports(http: ImportsHttp) -> None:
    operations = [
        ("GET", IMPORTS),
        ("GET", f"{IMPORTS}/datasets"),
        ("GET", f"{IMPORTS}/templates/FIN_FACT"),
        ("GET", f"{IMPORTS}/1"),
        ("POST", IMPORTS),
        ("POST", f"{IMPORTS}/1/apply"),
        ("POST", f"{IMPORTS}/1/rollback"),
        ("GET", f"{IMPORTS}/1/rollback-preview"),
    ]
    for method, path in operations:
        error(http.call(method, path, json={"reason": "x"}), 401, "AUTH_REQUIRED")
        error(http.call(method, path, http.user_token, json={"reason": "x"}), 403, "FORBIDDEN")

    assert http.admin("GET", IMPORTS).status_code == 200
    assert http.admin("GET", f"{IMPORTS}/datasets").status_code == 200


def test_upload_is_checked_for_csrf_and_role_before_body(http: ImportsHttp) -> None:
    payload = http.workbook("FIN_FACT", fact_rows(2))

    foreign = http.call(
        "POST",
        IMPORTS,
        http.admin_token,
        headers={"Origin": "http://evil.example.test"},
        data={"dataset_type": "FIN_FACT"},
        files={"file": ("a.xlsx", payload, XLSX)},
    )
    as_user = http.upload("FIN_FACT", payload, token=http.user_token)

    error(foreign, 403, "CSRF_FAILED")
    error(as_user, 403, "FORBIDDEN")
    assert count_rows(http.engine, "import_batch") == 0
    assert stored_files(http.storage_dir) == []


# --- загрузка --------------------------------------------------------------------------------


def test_upload_creates_validated_import_without_applying(http: ImportsHttp) -> None:
    payload = http.workbook("FIN_FACT", [*fact_rows(1, amount=2), *fact_rows(2)])

    response = http.upload("FIN_FACT", payload, file_name="C:\\Отчёты\\Факт 2027.xlsx")

    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert list(body) == DETAIL_KEYS
    assert (body["status"], body["dataset_type"], body["source_system"]) == (
        "VALIDATED",
        "FIN_FACT",
        "EXCEL",
    )
    # Имя файла — только метаданные: путь клиента отброшен.
    assert body["original_filename"] == "Факт 2027.xlsx"
    assert (body["period_from"], body["period_to"]) == ("2027-01", "2027-02")
    assert body["counts"] == {
        "source_rows": 2,
        "accepted_rows": 2,
        "rejected_rows": 0,
        "skipped_rows": 0,
        "errors": 0,
        "warnings": 0,
    }
    assert body["created_by"] == email("imports-admin")
    assert (body["can_apply"], body["apply_block_reason"]) == (True, None)
    assert (body["can_rollback"], body["rollback_block_reason"]) == (False, "STATUS")
    assert body["summary"]["periods"] == ["2027-01", "2027-02"]
    assert body["summary"]["total_amount_rub"] == "3250000.00"
    assert body["issues"] == [] and body["replaced_versions"] == []
    assert active_versions(http.engine) == 0
    assert count_rows(http.engine, "fact_finance") == 0
    assert http.admin("GET", f"{IMPORTS}/{body['batch_id']}").json() == body


def test_responses_do_not_expose_storage_or_hashes(http: ImportsHttp) -> None:
    body = http.uploaded("FIN_FACT", fact_rows(2))
    with http.engine.connect() as connection:
        stored_path, sha256 = connection.execute(
            text("SELECT stored_path, file_sha256 FROM import_batch")
        ).one()
    responses = [
        http.admin("GET", IMPORTS),
        http.admin("GET", f"{IMPORTS}/{body['batch_id']}"),
        http.admin("POST", f"{IMPORTS}/{body['batch_id']}/apply"),
    ]

    for response in responses:
        assert response.status_code == 200
        for fragment in (stored_path, sha256, str(http.storage_dir), "original.xlsx", "sha256"):
            assert fragment not in response.text, fragment
        assert "stored_path" not in response.text and "token" not in response.text


FIN_PLAN = "FIN_PLAN"


@pytest.mark.parametrize(
    ("data", "file_field"),
    [
        ({}, "file"),
        ({"dataset_type": "FIN_FACTS"}, "file"),
        ({"dataset_type": "FIN_FACT"}, "attachment"),
        ({"dataset_type": FIN_PLAN}, "file"),
        ({"dataset_type": FIN_PLAN, "plan_version_code": "PLAN_2027"}, "file"),
        (
            {"dataset_type": FIN_PLAN, "plan_version_code": "bad code", "plan_version_name": "x"},
            "file",
        ),
        ({"dataset_type": FIN_PLAN, "plan_version_code": "P", "plan_version_name": "  "}, "file"),
        ({"dataset_type": "FIN_FACT", "plan_version_code": "PLAN_2027"}, "file"),
        ({"dataset_type": "FIN_FACT", "comment": "лишнее поле"}, "file"),
        ({"dataset_type": "FIN_FACT", "dataset_type_": "x" * 2000}, "file"),
    ],
)
def test_upload_request_is_validated(
    http: ImportsHttp, data: dict[str, str], file_field: str
) -> None:
    payload = http.workbook("FIN_FACT", fact_rows(2))
    response = http.call(
        "POST",
        IMPORTS,
        http.admin_token,
        data=data,
        files={file_field: ("a.xlsx", payload, XLSX)},
    )

    assert response.status_code == 422, response.text
    assert count_rows(http.engine, "import_batch") == 0


def test_upload_requires_multipart_body(http: ImportsHttp) -> None:
    assert http.admin("POST", IMPORTS, json={"dataset_type": "FIN_FACT"}).status_code == 422
    two_files = http.call(
        "POST",
        IMPORTS,
        http.admin_token,
        data={"dataset_type": "FIN_FACT"},
        files=[("file", ("a.xlsx", b"PK", XLSX)), ("file", ("b.xlsx", b"PK", XLSX))],
    )
    assert two_files.status_code == 422


@pytest.mark.parametrize(
    ("file_name", "content_type", "payload_kind"),
    [
        ("data.csv", "text/csv", "workbook"),
        ("data.xls", "application/vnd.ms-excel", "workbook"),
        ("data.xlsx", "text/csv", "workbook"),
        ("data.xlsx", XLSX, "text"),
        ("data.xlsx", XLSX, "empty"),
    ],
)
def test_unsupported_files_are_415(
    http: ImportsHttp, file_name: str, content_type: str, payload_kind: str
) -> None:
    payloads = {
        "workbook": http.workbook("FIN_FACT", fact_rows(2)),
        "text": b"period;amount\n2027-02;1\n",
        "empty": b"",
    }

    body = error(
        http.upload(
            "FIN_FACT", payloads[payload_kind], file_name=file_name, content_type=content_type
        ),
        415,
        "IMPORT_FILE_TYPE_UNSUPPORTED",
    )

    assert body["message"] == "Only .xlsx files are supported"
    assert [issue["code"] for issue in body["issues"]] == ["FILE_NOT_XLSX"]
    assert count_rows(http.engine, "import_batch") == 0
    assert stored_files(http.storage_dir) == []


def test_generic_content_type_and_upper_case_extension_are_accepted(http: ImportsHttp) -> None:
    response = http.upload(
        "FIN_FACT",
        http.workbook("FIN_FACT", fact_rows(2)),
        file_name="ФАКТ.XLSX",
        content_type="application/octet-stream",
    )

    assert response.status_code == 201, response.text


def test_too_large_upload_is_413_before_and_during_stream(http: ImportsHttp) -> None:
    app.dependency_overrides[get_settings] = lambda: auth_settings(
        import_storage_dir=http.storage_dir, import_max_file_size_mb=1
    )
    megabyte = 1024 * 1024
    # Тело больше лимита с запасом на multipart: отказ по Content-Length до чтения тела.
    oversized = b"PK\x03\x04" + b"\0" * (megabyte + 128 * 1024)
    declared = http.upload("FIN_FACT", oversized)
    # Тело в пределах запаса, но сам файл больше лимита: отказ по размеру части.
    part = http.upload("FIN_FACT", b"PK\x03\x04" + b"\0" * megabyte)

    boundary = "stage11boundary"
    head = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="dataset_type"\r\n\r\nFIN_FACT\r\n'
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="big.xlsx"\r\n'
        f"Content-Type: {XLSX}\r\n\r\n"
    )
    body = head.encode() + oversized + f"\r\n--{boundary}--\r\n".encode()

    def chunks() -> Iterator[bytes]:
        for start in range(0, len(body), 64 * 1024):
            yield body[start : start + 64 * 1024]

    streamed = http.call(
        "POST",
        IMPORTS,
        http.admin_token,
        content=chunks(),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )

    error(declared, 413, "IMPORT_FILE_TOO_LARGE")
    error(part, 413, "IMPORT_FILE_TOO_LARGE")
    error(streamed, 413, "IMPORT_FILE_TOO_LARGE")
    assert "content-length" not in {key.lower() for key in streamed.request.headers}
    assert count_rows(http.engine, "import_batch") == 0
    assert stored_files(http.storage_dir) == []


def test_file_that_is_not_the_requested_template_is_400(http: ImportsHttp) -> None:
    payload = http.workbook("FIN_FACT", fact_rows(2))

    body = error(http.upload("HEADCOUNT_FACT", payload), 400, "IMPORT_FILE_REJECTED")

    assert set(body) == {"code", "message", "issues"}
    assert "DATASET_TYPE_MISMATCH" in {issue["code"] for issue in body["issues"]}
    assert set(body["issues"][0]) == {"code", "message", "sheet", "row", "column"}
    assert count_rows(http.engine, "import_batch") == 0


def test_duplicate_upload_is_409_with_existing_batch(http: ImportsHttp) -> None:
    payload = http.workbook("FIN_FACT", fact_rows(2))
    first = http.upload("FIN_FACT", payload).json()

    body = error(http.upload("FIN_FACT", payload, file_name="copy.xlsx"), 409, "IMPORT_DUPLICATE")

    assert body == {
        "code": "IMPORT_DUPLICATE",
        "message": "This file has already been uploaded",
        "batch_id": first["batch_id"],
    }
    assert count_rows(http.engine, "import_batch") == 1


def test_validation_failure_is_created_with_structured_issues(http: ImportsHttp) -> None:
    rows = [*fact_rows(2), fact_row(date(YEAR, 2, 3), "Нет такой категории")]

    body = http.uploaded("FIN_FACT", rows)

    assert body["status"] == "VALIDATION_FAILED"
    assert (body["can_apply"], body["apply_block_reason"], body["summary"]) == (
        False,
        "HAS_ERRORS",
        None,
    )
    assert body["issues"] == [
        {
            "severity": "ERROR",
            "code": "UNKNOWN_CATEGORY",
            "message": body["issues"][0]["message"],
            "sheet": "Финансовый факт",
            "row": 3,
            "column": "Категория",
            "value": "Нет такой категории",
        }
    ]
    for fragment in ("Traceback", "SELECT", "/var/lib", "psycopg"):
        assert fragment not in str(body)
    error(
        http.admin("POST", f"{IMPORTS}/{body['batch_id']}/apply"),
        409,
        "IMPORT_HAS_ERRORS",
    )


# --- применение и откат ------------------------------------------------------------------------


def test_apply_then_rollback_through_api(http: ImportsHttp) -> None:
    batch_id = http.uploaded("FIN_FACT", fact_rows(1, 2))["batch_id"]

    applied = http.admin("POST", f"{IMPORTS}/{batch_id}/apply")

    assert applied.status_code == 200, applied.text
    body = applied.json()
    assert (body["status"], body["applied_by"]) == ("APPLIED", email("imports-admin"))
    assert body["active_periods"] == ["2027-01", "2027-02"]
    assert (body["can_rollback"], body["rollback_block_reason"]) == (True, None)
    assert active_versions(http.engine) == 2
    error(
        http.admin("POST", f"{IMPORTS}/{batch_id}/apply"),
        409,
        "IMPORT_INVALID_STATE",
    )

    assert http.admin("POST", f"{IMPORTS}/{batch_id}/rollback", json={}).status_code == 422
    assert (
        http.admin("POST", f"{IMPORTS}/{batch_id}/rollback", json={"reason": "   "}).status_code
        == 422
    )
    rolled_back = http.admin("POST", f"{IMPORTS}/{batch_id}/rollback", json={"reason": "тест"})

    assert rolled_back.status_code == 200, rolled_back.text
    assert rolled_back.json()["status"] == "ROLLED_BACK"
    assert active_versions(http.engine) == 0
    error(
        http.admin("POST", f"{IMPORTS}/{batch_id}/rollback", json={"reason": "ещё раз"}),
        409,
        "IMPORT_INVALID_STATE",
    )
    assert [action for action, *_ in audit_actions(http.engine)] == [
        "IMPORT_VALIDATED",
        "IMPORT_APPLIED",
        "IMPORT_ROLLED_BACK",
    ]
    assert {user for *_, user in audit_actions(http.engine)} == {http.admin_id}


SNAPSHOT_ROW: dict[str, Any] = {
    "year": YEAR,
    "as_of_date": date(YEAR, 3, 1),
    "article": ARTICLE_MATERIALS,
    "actual_year": 2,
}


def test_limits_snapshot_apply_is_409_and_upload_stays_validated(http: ImportsHttp) -> None:
    uploaded = http.uploaded("LIMITS_ACTUAL_SNAPSHOT", [SNAPSHOT_ROW])

    body = error(
        http.admin("POST", f"{IMPORTS}/{uploaded['batch_id']}/apply"),
        409,
        "IMPORT_APPLY_NOT_ALLOWED",
    )

    assert body == {
        "code": "IMPORT_APPLY_NOT_ALLOWED",
        "message": "Dataset cannot be applied until business confirmation",
    }
    after = http.admin("GET", f"{IMPORTS}/{uploaded['batch_id']}").json()
    assert (after["status"], after["can_apply"], after["apply_block_reason"]) == (
        "VALIDATED",
        False,
        "PENDING_BUSINESS_CONFIRMATION",
    )
    assert active_versions(http.engine) == 0
    assert count_rows(http.engine, "fact_limit_input") == 0
    assert count_rows(http.engine, "fact_limit_actual_snapshot") == 0


def test_limits_input_preview_apply_and_rollback_over_http(http: ImportsHttp) -> None:
    """Строгая схема ответа: блок `limits` сводки, применение и откат через Admin API.

    Файл прежней версии шаблона (v2, с «Датой актуальности») вместе с выбранным годом:
    так проверяются сразу и совместимость, и новый параметр загрузки (D145).
    """
    payload = http.workbook(
        "LIMITS_INPUT",
        [
            {"as_of_date": date(YEAR, 3, 1), "article": ARTICLE_MATERIALS, "budget": 12},
            {"as_of_date": date(YEAR, 3, 1), "article": "СМР", "historical_actual": 0},
        ],
        version=2,
        sheets={
            "gge_limits": [
                {
                    "gge_group": "Материалы",
                    "gge_current_limit": 90.6,
                    "adjustment": 150.9,
                    "adjustment_note": "субподрядчики",
                }
            ]
        },
    )
    response = http.upload("LIMITS_INPUT", payload, data={"year": str(YEAR)})
    assert response.status_code == 201, response.text
    uploaded = response.json()
    assert (uploaded["status"], uploaded["can_apply"]) == ("VALIDATED", True)
    limits = uploaded["summary"]["limits"]
    assert limits["as_of_date"] == f"{YEAR}-03-01"
    assert (limits["articles_count"], limits["gge_groups_count"]) == (2, 1)
    assert limits["budget_total_rub"] == "12000000.00"
    materials, smr = limits["articles"]
    assert materials == {
        "code": "MATERIALS",
        "name": ARTICLE_MATERIALS,
        "section": "TMC",
        "gge_group": "Материалы",
        "budget_rub": "12000000.00",
        "historical_actual_rub": None,
        "historical_actual_as_of": None,
        "note": None,
        "mapping_status": "CONFIRMED",
        "categories": ["Материалы"],
    }
    # NULL ≠ 0: пустой бюджет — null, явный ноль факта — "0.00".
    assert (smr["budget_rub"], smr["historical_actual_rub"], smr["gge_group"]) == (
        None,
        "0.00",
        None,
    )
    assert limits["gge_groups"] == [
        {
            "code": "MATERIALS",
            "name": "Материалы",
            "limit_rub": "90600000.00",
            "adjustment_rub": "150900000.00",
            "adjustment_note": "субподрядчики",
            "members": [ARTICLE_MATERIALS],
        }
    ]

    applied = http.admin("POST", f"{IMPORTS}/{uploaded['batch_id']}/apply")
    assert applied.status_code == 200, applied.text
    assert applied.json()["active_periods"] == [f"{YEAR}-01"]
    assert count_rows(http.engine, "fact_gge_limit_input") == 1

    rolled_back = http.admin(
        "POST", f"{IMPORTS}/{uploaded['batch_id']}/rollback", json={"reason": "проверка отката"}
    )
    assert rolled_back.status_code == 200, rolled_back.text
    assert rolled_back.json()["status"] == "ROLLED_BACK"
    assert active_versions(http.engine) == 0


def test_limits_input_template_is_version_3(http: ImportsHttp) -> None:
    response = http.admin("GET", f"{IMPORTS}/templates/LIMITS_INPUT")

    assert response.status_code == 200
    assert response.headers["content-disposition"] == (
        'attachment; filename="nova_bi_limits_input_v3.xlsx"'
    )
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    assert workbook.sheetnames[:2] == ["Лимиты", "Лимиты ГГЭ"]
    # Год задаётся при загрузке, поэтому «Даты актуальности» в шаблоне больше нет (D145).
    header = [cell.value for cell in next(workbook["Лимиты"].iter_rows(max_row=1))]
    assert "Дата актуальности" not in header, header


def test_apply_and_rollback_conflicts(http: ImportsHttp) -> None:
    limits = http.uploaded("LIMITS_ACTUAL_SNAPSHOT", [SNAPSHOT_ROW])
    with http.engine.begin() as connection:
        set_period_status(connection, "FIN_FACT", YEAR * 100 + 5, "CLOSED")
    closed = http.uploaded("FIN_FACT", fact_rows(5))
    first = http.uploaded("FIN_FACT", fact_rows(7))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{first}/apply")
    second = http.uploaded("FIN_FACT", fact_rows(7, amount=4))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{second}/apply")

    assert (limits["can_apply"], limits["apply_block_reason"]) == (
        False,
        "PENDING_BUSINESS_CONFIRMATION",
    )
    body = error(
        http.admin("POST", f"{IMPORTS}/{limits['batch_id']}/apply"), 409, "IMPORT_APPLY_NOT_ALLOWED"
    )
    assert body["message"] == "Dataset cannot be applied until business confirmation"
    assert closed["closed_periods"] == ["2027-05"]
    error(
        http.admin("POST", f"{IMPORTS}/{closed['batch_id']}/apply"),
        409,
        "PERIOD_CLOSED",
    )
    error(
        http.admin("POST", f"{IMPORTS}/{first}/rollback", json={"reason": "не последняя"}),
        409,
        "IMPORT_ROLLBACK_NOT_ALLOWED",
    )
    assert http.admin("GET", f"{IMPORTS}/{closed['batch_id']}").json()["status"] == "VALIDATED"
    assert count_rows(http.engine, "fact_limit_actual_snapshot") == 0


def test_unknown_import_is_404_with_unchanged_error_shape(http: ImportsHttp) -> None:
    for response in (
        http.admin("GET", f"{IMPORTS}/999999"),
        http.admin("POST", f"{IMPORTS}/999999/apply"),
        http.admin("POST", f"{IMPORTS}/999999/rollback", json={"reason": "нет"}),
    ):
        assert response.status_code == 404
        assert response.json() == {
            "error": {"code": "IMPORT_NOT_FOUND", "message": "Import not found"}
        }
    assert http.admin("GET", f"{IMPORTS}/0").status_code == 422
    assert http.admin("POST", f"{IMPORTS}/abc/apply").status_code == 422


# --- история, справочники, шаблоны ---------------------------------------------------------------


def test_history_contract_filters_and_queries(http: ImportsHttp) -> None:
    applied = http.uploaded("FIN_FACT", fact_rows(1))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{applied}/apply")
    for month in range(2, 8):
        http.uploaded("FIN_FACT", fact_rows(month))

    statements: list[str] = []

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    event.listen(http.engine, "before_cursor_execute", listener)
    try:
        response = http.admin("GET", IMPORTS, params={"limit": 5})
    finally:
        event.remove(http.engine, "before_cursor_execute", listener)

    body = response.json()
    assert response.headers["cache-control"] == "no-store"
    assert (body["total"], body["limit"], body["offset"], len(body["items"])) == (7, 5, 0, 5)
    assert list(body["items"][0]) == HISTORY_KEYS
    # Проверка сессии + число загрузок + страница со счётчиками замечаний.
    assert len(statements) == 3, statements
    filtered = http.admin(
        "GET", IMPORTS, params={"status": "APPLIED", "dataset_type": "FIN_FACT", "year": YEAR}
    ).json()
    assert [item["batch_id"] for item in filtered["items"]] == [applied]
    for params in (
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"status": "DONE"},
        {"dataset_type": "X"},
        {"year": 1999},
    ):
        assert http.admin("GET", IMPORTS, params=params).status_code == 422, params


def test_catalog_comes_from_canonical_lists(http: ImportsHttp) -> None:
    body = http.admin("GET", f"{IMPORTS}/datasets").json()

    assert [item["dataset_type"] for item in body["datasets"]] == [
        "FIN_FACT",
        "FIN_PLAN",
        "HEADCOUNT_PLAN",
        "HEADCOUNT_FACT",
        "OPENING_BALANCE",
        "LIMITS_INPUT",
        "LIMITS_ACTUAL_SNAPSHOT",
    ]
    limits = next(item for item in body["datasets"] if item["dataset_type"] == "LIMITS_INPUT")
    assert (limits["can_apply"], limits["requires_plan_version"]) == (True, False)
    # Год загрузки лимитов выбирает пользователь; остальным наборам он не нужен (D145).
    assert limits["requires_year"] is True
    assert [item["requires_year"] for item in body["datasets"]].count(True) == 1
    assert body["years"] == sorted(body["years"]) and body["years"]
    snapshot = next(
        item for item in body["datasets"] if item["dataset_type"] == "LIMITS_ACTUAL_SNAPSHOT"
    )
    assert snapshot["can_apply"] is False
    assert body["max_file_size_bytes"] == 25 * 1024 * 1024
    assert body["plan_versions"] == []


def test_template_download_is_attachment_with_fixed_name(http: ImportsHttp) -> None:
    response = http.admin("GET", f"{IMPORTS}/templates/HEADCOUNT_FACT")

    assert response.status_code == 200
    assert response.headers["content-type"] == XLSX
    assert response.headers["content-disposition"] == (
        'attachment; filename="nova_bi_headcount_fact_v1.xlsx"'
    )
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert zipfile.is_zipfile(BytesIO(response.content))
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    assert "_META" in workbook.sheetnames
    assert http.admin("GET", f"{IMPORTS}/templates/UNKNOWN").status_code == 422
    assert http.admin("GET", f"{IMPORTS}/templates/..%2F..%2Fetc").status_code in {404, 422}


def test_openapi_documents_admin_imports(http: ImportsHttp) -> None:
    schema = http.call("GET", "/api/openapi.json").json()
    paths = schema["paths"]

    assert set(paths[IMPORTS]) == {"get", "post"}
    upload = paths[IMPORTS]["post"]
    multipart = upload["requestBody"]["content"]["multipart/form-data"]["schema"]
    assert multipart["required"] == ["dataset_type", "file"]
    assert multipart["properties"]["file"]["format"] == "binary"
    assert multipart["properties"]["year"]["type"] == "integer"
    assert set(upload["responses"]) >= {"201", "400", "401", "403", "409", "413", "415"}
    assert set(paths[f"{IMPORTS}/{{batch_id}}/apply"]) == {"post"}
    assert set(paths[f"{IMPORTS}/{{batch_id}}/rollback"]) == {"post"}
    assert set(paths[f"{IMPORTS}/{{batch_id}}/rollback-preview"]) == {"get"}
    assert set(paths[f"{IMPORTS}/{{batch_id}}/activate"]) == {"post"}
    assert set(paths[f"{IMPORTS}/{{batch_id}}/activation-preview"]) == {"get"}
    assert set(paths[f"{IMPORTS}/{{batch_id}}/cancel"]) == {"post"}
    assert set(paths[f"{IMPORTS}/{{batch_id}}"]) == {"get"}
    assert f"{IMPORTS}/templates/{{dataset_type}}" in paths
    detail = schema["components"]["schemas"]["ErrorDetail"]
    assert set(detail["properties"]) == {"code", "message", "batch_id", "issues"}
    assert set(detail["properties"]["code"]["enum"]) >= {
        "IMPORT_NOT_FOUND",
        "IMPORT_INVALID_STATE",
        "IMPORT_FILE_TOO_LARGE",
        "IMPORT_FILE_TYPE_UNSUPPORTED",
        "IMPORT_FILE_REJECTED",
        "IMPORT_DUPLICATE",
        "IMPORT_HAS_ERRORS",
        "IMPORT_APPLY_NOT_ALLOWED",
        "IMPORT_ROLLBACK_NOT_ALLOWED",
        "PERIOD_CLOSED",
    }
    assert list(schema["components"]["schemas"]["ImportDetails"]["properties"]) == DETAIL_KEYS


# --- техническая ошибка применения не доходит до клиента ----------------------

_LEAK_SQL = "UPDATE dataset_version_active SET batch_id = %(batch_param)s"
_LEAK_CONSTRAINT = "uq_synthetic_api_constraint"
_LEAK_PARAMETER = "synthetic-api-parameter-4211"


def test_apply_failure_leaks_nothing_to_the_client(
    http: ImportsHttp, monkeypatch: pytest.MonkeyPatch, json_log: JsonLogCapture
) -> None:
    """Сбой применения: 500 без подробностей, и сохранённое замечание тоже без них."""

    def failing(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(
            f'{_LEAK_SQL}; нарушено ограничение "{_LEAK_CONSTRAINT}"; {_LEAK_PARAMETER}'
        )

    batch_id = http.uploaded("FIN_FACT", fact_rows(1))["batch_id"]
    monkeypatch.setattr(versioning, "activate", failing)
    failures = operations("apply", "FIN_FACT", "failure")

    response = http.admin("POST", f"{IMPORTS}/{batch_id}/apply", headers={"X-Request-ID": RID})

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": "Internal server error"}
    }
    # Трассировка — в журнале оператора под тем же идентификатором, что вернулся клиенту.
    assert response.headers["x-request-id"] == RID
    [failure] = json_log.events("unhandled_exception")
    assert (failure["request_id"], failure["method"], failure["path"]) == (
        RID,
        "POST",
        f"{IMPORTS}/{batch_id}/apply",
    )
    assert _LEAK_CONSTRAINT in failure["traceback"]
    [operation] = [
        line for line in json_log.events("import_operation") if line["operation"] == "apply"
    ]
    assert (operation["request_id"], operation["outcome"], operation["batch_id"]) == (
        RID,
        "failure",
        batch_id,
    )
    assert operations("apply", "FIN_FACT", "failure") == failures + 1
    monkeypatch.undo()

    details = http.admin("GET", f"{IMPORTS}/{batch_id}")
    assert details.status_code == 200, details.text
    for fragment in (_LEAK_SQL, _LEAK_CONSTRAINT, _LEAK_PARAMETER, "Traceback", "RuntimeError"):
        assert fragment not in response.text
        assert fragment not in details.text
    assert details.json()["status"] == "CANCELLED"


@pytest.mark.parametrize("year", [2024, 2028])
def test_year_outside_calendar_is_rejected_without_a_batch(http: ImportsHttp, year: int) -> None:
    """Календарь засеян 2025–2027: год за его пределами — отказ 400, а не ошибка сервера.

    Батч не создаётся: все строки отклонены, поэтому область действия загрузки пуста и
    файл отклоняется целиком — в БД и хранилище не остаётся ничего.
    """
    payload = http.workbook("OPENING_BALANCE", [{"year": year, "amount": 1}])

    response = http.upload("OPENING_BALANCE", payload)

    body = error(response, 400, "IMPORT_FILE_REJECTED")
    assert "UNKNOWN_PERIOD" in {issue["code"] for issue in body["issues"]}
    assert count_rows(http.engine, "import_batch") == 0
    assert stored_files(http.storage_dir) == []


# --- метрики и события операций --------------------------------------------------------------


def operations(operation: str, dataset_type: str, outcome: str) -> float:
    return sample(
        "nova_bi_import_operations_total",
        operation=operation,
        dataset_type=dataset_type,
        outcome=outcome,
    )


def issues(severity: str) -> float:
    return sample(
        "nova_bi_import_validation_issues_total", dataset_type="FIN_FACT", severity=severity
    )


def test_import_operations_are_counted_and_logged_without_file_contents(
    http: ImportsHttp, json_log: JsonLogCapture
) -> None:
    marker = "CELL-VALUE-MARKER-4c1f"
    file_name = "file-name-marker-9d2e.xlsx"
    before = {
        "upload": operations("upload", "FIN_FACT", "success"),
        "apply": operations("apply", "FIN_FACT", "success"),
        "rejected": operations("apply", "FIN_FACT", "rejected"),
        "rollback": operations("rollback", "FIN_FACT", "success"),
        "unknown": operations("apply", "unknown", "rejected"),
        "errors": issues("ERROR"),
        "durations": sample(
            "nova_bi_import_operation_duration_seconds_count",
            operation="upload",
            dataset_type="FIN_FACT",
        ),
    }

    failed = http.upload(
        "FIN_FACT",
        http.workbook("FIN_FACT", [*fact_rows(2), fact_row(date(YEAR, 2, 3), marker)]),
        file_name=file_name,
    ).json()
    batch_id = http.uploaded("FIN_FACT", fact_rows(3))["batch_id"]
    assert http.admin("POST", f"{IMPORTS}/{batch_id}/apply").status_code == 200
    error(
        http.admin("POST", f"{IMPORTS}/{failed['batch_id']}/apply"),
        409,
        "IMPORT_HAS_ERRORS",
    )
    error(http.admin("POST", f"{IMPORTS}/987654/apply"), 404, "IMPORT_NOT_FOUND")
    rollback = http.admin("POST", f"{IMPORTS}/{batch_id}/rollback", json={"reason": "проверка"})
    assert rollback.status_code == 200, rollback.text

    assert operations("upload", "FIN_FACT", "success") == before["upload"] + 2
    assert operations("apply", "FIN_FACT", "success") == before["apply"] + 1
    assert operations("apply", "FIN_FACT", "rejected") == before["rejected"] + 1
    assert operations("rollback", "FIN_FACT", "success") == before["rollback"] + 1
    # Несуществующая загрузка: набора нет — метка `unknown`, а не номер загрузки.
    assert operations("apply", "unknown", "rejected") == before["unknown"] + 1
    assert issues("ERROR") == before["errors"] + failed["counts"]["errors"]
    assert (
        sample(
            "nova_bi_import_operation_duration_seconds_count",
            operation="upload",
            dataset_type="FIN_FACT",
        )
        == before["durations"] + 2
    )

    logged = json_log.events("import_operation")
    assert [(line["operation"], line["outcome"]) for line in logged] == [
        ("upload", "success"),
        ("upload", "success"),
        ("apply", "success"),
        ("apply", "rejected"),
        ("apply", "rejected"),
        ("rollback", "success"),
    ]
    assert logged[0]["status"] == "VALIDATION_FAILED"
    assert (logged[3]["error_type"], logged[3]["batch_id"]) == (
        "BatchHasErrorsError",
        failed["batch_id"],
    )
    exposition = http.client.get("/metrics").text
    journal = json_log.text
    for fragment in (marker, file_name, str(batch_id) + "/", "987654"):
        assert fragment not in exposition
    for fragment in (marker, file_name):
        assert fragment not in journal


# --- откат из истории: признак в списке, предпросмотр, аудит (Phase 1.1) -------------------------


def history(http: ImportsHttp) -> dict[int, dict[str, Any]]:
    body = http.admin("GET", IMPORTS, params={"limit": 100}).json()
    return {item["batch_id"]: item for item in body["items"]}


def test_history_rows_carry_the_same_rollback_verdict_as_details(http: ImportsHttp) -> None:
    first = http.uploaded("FIN_FACT", fact_rows(7))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{first}/apply")
    second = http.uploaded("FIN_FACT", fact_rows(7, amount=4))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{second}/apply")
    closed = http.uploaded("FIN_FACT", fact_rows(8))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{closed}/apply")
    with http.engine.begin() as connection:
        set_period_status(connection, "FIN_FACT", YEAR * 100 + 8, "CLOSED")
    validated = http.uploaded("FIN_FACT", fact_rows(9))["batch_id"]

    rows = history(http)

    expected = {
        second: (True, None),
        first: (False, "NOT_LATEST_VERSION"),
        closed: (False, "PERIOD_CLOSED"),
        validated: (False, "STATUS"),
    }
    for batch_id, verdict in expected.items():
        row = rows[batch_id]
        assert (row["can_rollback"], row["rollback_block_reason"]) == verdict, batch_id
        details = http.admin("GET", f"{IMPORTS}/{batch_id}").json()
        assert (details["can_rollback"], details["rollback_block_reason"]) == verdict, batch_id


def test_history_reads_rollback_state_in_bounded_queries(http: ImportsHttp) -> None:
    for month in (1, 2, 3, 4):
        batch_id = http.uploaded("FIN_FACT", fact_rows(month))["batch_id"]
        http.admin("POST", f"{IMPORTS}/{batch_id}/apply")

    statements: list[str] = []

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    event.listen(http.engine, "before_cursor_execute", listener)
    try:
        response = http.admin("GET", IMPORTS)
    finally:
        event.remove(http.engine, "before_cursor_execute", listener)

    assert all(item["can_rollback"] for item in response.json()["items"])
    # Сессия + число + страница + активные и активированные периоды + закрытые периоды:
    # пакетно, без запроса на строку.
    assert len(statements) == 6, statements


def test_rollback_preview_names_the_version_that_returns(http: ImportsHttp) -> None:
    first = http.uploaded("FIN_FACT", fact_rows(1, 2))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{first}/apply")
    second = http.uploaded("FIN_FACT", fact_rows(2, amount=4))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{second}/apply")

    preview = http.admin("GET", f"{IMPORTS}/{second}/rollback-preview")

    assert preview.status_code == 200, preview.text
    assert preview.headers["cache-control"] == "no-store"
    body = preview.json()
    assert (body["can_rollback"], body["rollback_block_reason"]) == (True, None)
    assert [(item["period"], item["restores"]["batch_id"]) for item in body["periods"]] == [
        ("2027-02", first)
    ]
    # Первая версия ещё активна в январе (вторая заменила только февраль) — статус APPLIED.
    assert body["periods"][0]["restores"]["status"] == "APPLIED"

    # Предпросмотр совпадает с тем, что сделал настоящий откат.
    rolled_back = http.admin("POST", f"{IMPORTS}/{second}/rollback", json={"reason": "проверка"})
    assert rolled_back.status_code == 200, rolled_back.text
    with http.engine.connect() as connection:
        active = dict(
            connection.execute(
                text(
                    "SELECT period_id, batch_id FROM dataset_version_active "
                    "WHERE dataset_type = 'FIN_FACT' ORDER BY period_id"
                )
            ).all()
        )
    assert active == {YEAR * 100 + 1: first, YEAR * 100 + 2: first}


def test_rollback_preview_of_the_first_version_leaves_the_period_empty(http: ImportsHttp) -> None:
    batch_id = http.uploaded("FIN_FACT", fact_rows(3))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{batch_id}/apply")

    body = http.admin("GET", f"{IMPORTS}/{batch_id}/rollback-preview").json()

    assert body["periods"] == [{"period": "2027-03", "restores": None}]


def test_rollback_preview_respects_block_reasons(http: ImportsHttp) -> None:
    validated = http.uploaded("FIN_FACT", fact_rows(4))["batch_id"]
    applied = http.uploaded("FIN_FACT", fact_rows(5))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{applied}/apply")
    with http.engine.begin() as connection:
        set_period_status(connection, "FIN_FACT", YEAR * 100 + 5, "CLOSED")

    for batch_id, reason in ((validated, "STATUS"), (applied, "PERIOD_CLOSED")):
        body = http.admin("GET", f"{IMPORTS}/{batch_id}/rollback-preview").json()
        assert (body["can_rollback"], body["rollback_block_reason"], body["periods"]) == (
            False,
            reason,
            [],
        )
    # Закрытый период не обходится: сам откат по-прежнему отказывает.
    error(
        http.admin("POST", f"{IMPORTS}/{applied}/rollback", json={"reason": "закрыт"}),
        409,
        "PERIOD_CLOSED",
    )
    error(http.admin("GET", f"{IMPORTS}/999999/rollback-preview"), 404, "IMPORT_NOT_FOUND")


def test_rollback_writes_audit_version_log_and_status(http: ImportsHttp) -> None:
    first = http.uploaded("FIN_FACT", fact_rows(6))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{first}/apply")
    second = http.uploaded("FIN_FACT", fact_rows(6, amount=4))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{second}/apply")

    response = http.admin(
        "POST", f"{IMPORTS}/{second}/rollback", json={"reason": "  ошибка в файле  "}
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ROLLED_BACK"
    assert history(http)[first]["status"] == "APPLIED"
    with http.engine.connect() as connection:
        audit = connection.execute(
            text(
                "SELECT user_id, entity_id, payload FROM audit_log "
                "WHERE action = 'IMPORT_ROLLED_BACK' ORDER BY id"
            )
        ).all()
        log = connection.execute(
            text(
                "SELECT batch_id, action, reason, changed_by FROM dataset_version_log "
                "WHERE period_id = :period ORDER BY id"
            ),
            {"period": YEAR * 100 + 6},
        ).all()
    assert len(audit) == 1
    assert (audit[0].user_id, audit[0].entity_id) == (http.admin_id, str(second))
    payload = audit[0].payload
    assert payload["reason"] == "ошибка в файле"
    assert payload["restored"] == {str(YEAR * 100 + 6): first}
    # Откат пишет журнал версий, а не удаляет данные: вытеснение, откат и восстановление.
    assert [(row.batch_id, row.action, row.reason) for row in log[-2:]] == [
        (second, "DEACTIVATE", "ROLLBACK"),
        (first, "ACTIVATE", "RESTORE"),
    ]
    assert {row.changed_by for row in log[-2:]} == {http.admin_id}


# --- активация версий и отмена загрузок (2.5B, D138/D139) ---------------------------------------


def test_activation_preview_shows_what_switches(http: ImportsHttp) -> None:
    first = http.uploaded("FIN_FACT", fact_rows(1))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{first}/apply")
    second = http.uploaded("FIN_FACT", fact_rows(1, amount=4))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{second}/apply")

    preview = http.admin("GET", f"{IMPORTS}/{first}/activation-preview")

    assert preview.status_code == 200, preview.text
    assert preview.headers["cache-control"] == "no-store"
    body = preview.json()
    assert (body["can_activate"], body["activation_block_reason"]) == (True, None)
    assert body["is_fully_active"] is False
    assert [
        (item["period"], item["current"]["batch_id"], item["already_active"])
        for item in body["periods"]
    ] == [(f"{YEAR}-01", second, False)]
    assert body["closed_periods"] == []


def test_activation_returns_a_rolled_back_version_without_new_upload(http: ImportsHttp) -> None:
    first = http.uploaded("FIN_FACT", fact_rows(1))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{first}/apply")
    second = http.uploaded("FIN_FACT", fact_rows(1, amount=4))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{second}/apply")
    http.admin("POST", f"{IMPORTS}/{second}/rollback", json={"reason": "проверка"})

    response = http.admin("POST", f"{IMPORTS}/{second}/activate")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["changed"] is True
    assert body["periods"] == [f"{YEAR}-01"]
    assert body["details"]["status"] == "APPLIED"
    assert body["details"]["is_fully_active"] is True

    repeat = http.admin("POST", f"{IMPORTS}/{second}/activate")
    assert repeat.status_code == 200, repeat.text
    assert repeat.json()["changed"] is False


def test_activation_is_blocked_by_closed_period(http: ImportsHttp) -> None:
    first = http.uploaded("FIN_FACT", fact_rows(1))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{first}/apply")
    second = http.uploaded("FIN_FACT", fact_rows(1, amount=4))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{second}/apply")
    with http.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO period_data_status (dataset_type, period_id, status) "
                "VALUES ('FIN_FACT', :period, 'CLOSED') "
                "ON CONFLICT (dataset_type, period_id) DO UPDATE SET status = 'CLOSED'"
            ),
            {"period": YEAR * 100 + 1},
        )

    preview = http.admin("GET", f"{IMPORTS}/{first}/activation-preview").json()
    assert preview["can_activate"] is False
    assert preview["activation_block_reason"] == "PERIOD_CLOSED"
    assert preview["closed_periods"] == [f"{YEAR}-01"]

    response = http.admin("POST", f"{IMPORTS}/{first}/activate")
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "PERIOD_CLOSED"


def test_activation_of_never_applied_upload_is_rejected(http: ImportsHttp) -> None:
    batch = http.uploaded("FIN_FACT", fact_rows(1))["batch_id"]

    preview = http.admin("GET", f"{IMPORTS}/{batch}/activation-preview").json()
    assert (preview["can_activate"], preview["activation_block_reason"]) == (False, "STATUS")

    response = http.admin("POST", f"{IMPORTS}/{batch}/activate")

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "IMPORT_ACTIVATION_NOT_ALLOWED"
    assert http.admin("GET", f"{IMPORTS}/{batch}").json()["status"] == "VALIDATED"


def test_historical_upload_is_not_activated_or_cancelled_from_the_interface(
    http: ImportsHttp,
) -> None:
    batch = http.uploaded("FIN_FACT", fact_rows(1))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{batch}/apply")
    with http.engine.begin() as connection:
        # Подготовка: загрузка «исторического» источника, минуя правила приёма.
        connection.execute(
            text("UPDATE import_batch SET source_system = 'LEGACY_NOVA' WHERE batch_id = :id"),
            {"id": batch},
        )

    details = http.admin("GET", f"{IMPORTS}/{batch}").json()
    assert details["activation_block_reason"] == "UNSUPPORTED_SOURCE"
    assert details["cancel_block_reason"] == "APPLIED"

    activate = http.admin("POST", f"{IMPORTS}/{batch}/activate")
    assert activate.status_code == 409, activate.text
    assert activate.json()["error"]["code"] == "IMPORT_ACTIVATION_NOT_ALLOWED"

    cancel = http.admin("POST", f"{IMPORTS}/{batch}/cancel")
    assert cancel.status_code == 409, cancel.text
    assert cancel.json()["error"]["code"] == "IMPORT_CANCEL_NOT_ALLOWED"
    assert http.admin("GET", f"{IMPORTS}/{batch}").json()["status"] == "APPLIED"


def test_history_rows_carry_activation_and_cancel_verdicts(http: ImportsHttp) -> None:
    applied = http.uploaded("FIN_FACT", fact_rows(1))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{applied}/apply")
    pending = http.uploaded("FIN_FACT", fact_rows(2))["batch_id"]

    items = {item["batch_id"]: item for item in http.admin("GET", IMPORTS).json()["items"]}

    assert items[applied]["can_activate"] is True
    assert items[applied]["is_fully_active"] is True
    assert items[applied]["active_periods"] == [f"{YEAR}-01"]
    assert items[applied]["can_cancel"] is False
    assert items[applied]["cancel_block_reason"] == "APPLIED"
    assert items[pending]["can_activate"] is False
    assert items[pending]["activation_block_reason"] == "STATUS"
    assert items[pending]["can_cancel"] is True


def test_cancel_closes_unapplied_upload_and_keeps_history(http: ImportsHttp) -> None:
    batch = http.uploaded("FIN_FACT", fact_rows(3))["batch_id"]

    response = http.admin("POST", f"{IMPORTS}/{batch}/cancel")

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["changed"], body["file_removed"]) == (True, True)
    assert body["details"]["status"] == "CANCELLED"
    assert body["details"]["can_cancel"] is False

    # Запись остаётся в истории, повторная отмена ничего не меняет.
    listed = {item["batch_id"] for item in http.admin("GET", IMPORTS).json()["items"]}
    assert batch in listed
    repeat = http.admin("POST", f"{IMPORTS}/{batch}/cancel")
    assert repeat.status_code == 200
    assert repeat.json()["changed"] is False


def test_cancel_of_applied_batch_is_rejected(http: ImportsHttp) -> None:
    batch = http.uploaded("FIN_FACT", fact_rows(4))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{batch}/apply")

    response = http.admin("POST", f"{IMPORTS}/{batch}/cancel")

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "IMPORT_CANCEL_NOT_ALLOWED"
    assert http.admin("GET", f"{IMPORTS}/{batch}").json()["status"] == "APPLIED"


# --- выбор периодов активации (2.5C, D140) ------------------------------------------------------


def _applied_pair(http: ImportsHttp) -> tuple[int, int]:
    """Две применённые версии одного scope: январь–март."""
    first = http.uploaded("FIN_FACT", fact_rows(1, 2, 3))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{first}/apply")
    second = http.uploaded("FIN_FACT", fact_rows(1, 2, 3, amount=7))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{second}/apply")
    return first, second


def test_activation_preview_reads_state_in_bounded_queries(http: ImportsHttp) -> None:
    """Предпросмотр не зависит от размера scope: запросов столько же на 3 и на 12 месяцев."""
    short = http.uploaded("FIN_FACT", fact_rows(1, 2, 3))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{short}/apply")
    long = http.uploaded("FIN_FACT", fact_rows(*range(1, 13)))["batch_id"]
    http.admin("POST", f"{IMPORTS}/{long}/apply")

    def count(batch_id: int) -> int:
        statements: list[str] = []

        def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
            statements.append(statement)

        event.listen(http.engine, "before_cursor_execute", listener)
        try:
            response = http.admin("GET", f"{IMPORTS}/{batch_id}/activation-preview")
        finally:
            event.remove(http.engine, "before_cursor_execute", listener)
        assert response.status_code == 200, response.text
        return len(statements)

    # Сессия, карточка загрузки, чтение батча планом активации, scope, указатели, статусы,
    # восстанавливаемые версии — семь запросов и ни одного на период.
    assert count(short) == 7
    assert count(long) == count(short)


def test_activation_of_selected_periods_leaves_others_untouched(http: ImportsHttp) -> None:
    first, second = _applied_pair(http)

    response = http.admin("POST", f"{IMPORTS}/{first}/activate", json={"periods": [f"{YEAR}-02"]})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["changed"] is True
    assert body["selected_periods"] == [f"{YEAR}-02"]
    assert body["periods"] == [f"{YEAR}-02"]
    assert body["no_op_periods"] == []
    assert body["details"]["active_periods"] == [f"{YEAR}-02"]
    assert body["details"]["is_fully_active"] is False

    items = {item["batch_id"]: item for item in http.admin("GET", IMPORTS).json()["items"]}
    assert items[second]["active_periods"] == [f"{YEAR}-01", f"{YEAR}-03"]
    assert items[second]["status"] == "APPLIED"
    assert items[first]["scope_periods"] == [f"{YEAR}-01", f"{YEAR}-02", f"{YEAR}-03"]


def test_activation_preview_reports_selection(http: ImportsHttp) -> None:
    first, second = _applied_pair(http)

    response = http.admin(
        "GET",
        f"{IMPORTS}/{first}/activation-preview",
        params={"periods": [f"{YEAR}-01", f"{YEAR}-02"]},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["can_activate"] is True
    assert body["supports_partial"] is True
    assert body["scope_periods"] == [f"{YEAR}-01", f"{YEAR}-02", f"{YEAR}-03"]
    assert body["selected_periods"] == [f"{YEAR}-01", f"{YEAR}-02"]
    assert body["switching_periods"] == [f"{YEAR}-01", f"{YEAR}-02"]
    assert body["no_op_periods"] == []
    assert body["out_of_scope"] == []
    selected = {item["period"]: item["selected"] for item in body["periods"]}
    assert selected == {f"{YEAR}-01": True, f"{YEAR}-02": True, f"{YEAR}-03": False}
    assert {item["current"]["batch_id"] for item in body["periods"]} == {second}


def test_activation_preview_marks_no_op_periods(http: ImportsHttp) -> None:
    first, _ = _applied_pair(http)
    http.admin("POST", f"{IMPORTS}/{first}/activate", json={"periods": [f"{YEAR}-01"]})

    body = http.admin(
        "GET",
        f"{IMPORTS}/{first}/activation-preview",
        params={"periods": [f"{YEAR}-01", f"{YEAR}-02"]},
    ).json()

    assert body["no_op_periods"] == [f"{YEAR}-01"]
    assert body["switching_periods"] == [f"{YEAR}-02"]


def test_activation_of_already_active_selection_changes_nothing(http: ImportsHttp) -> None:
    first, _ = _applied_pair(http)
    http.admin("POST", f"{IMPORTS}/{first}/activate", json={"periods": [f"{YEAR}-01"]})

    repeat = http.admin("POST", f"{IMPORTS}/{first}/activate", json={"periods": [f"{YEAR}-01"]})

    assert repeat.status_code == 200, repeat.text
    body = repeat.json()
    assert body["changed"] is False
    assert body["no_op_periods"] == [f"{YEAR}-01"]
    assert body["periods"] == []


def test_periods_outside_scope_are_rejected_by_api(http: ImportsHttp) -> None:
    first, second = _applied_pair(http)

    response = http.admin(
        "POST", f"{IMPORTS}/{first}/activate", json={"periods": [f"{YEAR}-01", f"{YEAR}-09"]}
    )

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "IMPORT_PERIODS_OUT_OF_SCOPE"
    items = {item["batch_id"]: item for item in http.admin("GET", IMPORTS).json()["items"]}
    assert items[second]["is_fully_active"] is True


def test_closed_period_in_selection_blocks_activation(http: ImportsHttp) -> None:
    first, second = _applied_pair(http)
    with http.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO period_data_status (dataset_type, period_id, status) "
                "VALUES ('FIN_FACT', :period, 'CLOSED') "
                "ON CONFLICT (dataset_type, period_id) DO UPDATE SET status = 'CLOSED'"
            ),
            {"period": YEAR * 100 + 2},
        )

    preview = http.admin(
        "GET",
        f"{IMPORTS}/{first}/activation-preview",
        params={"periods": [f"{YEAR}-01", f"{YEAR}-02"]},
    ).json()
    assert preview["activation_block_reason"] == "PERIOD_CLOSED"
    assert preview["closed_periods"] == [f"{YEAR}-02"]

    response = http.admin(
        "POST", f"{IMPORTS}/{first}/activate", json={"periods": [f"{YEAR}-01", f"{YEAR}-02"]}
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "PERIOD_CLOSED"
    items = {item["batch_id"]: item for item in http.admin("GET", IMPORTS).json()["items"]}
    assert items[second]["is_fully_active"] is True

    # Выбор без закрытого месяца проходит: закрытый период остаётся на прежней версии.
    allowed = http.admin("POST", f"{IMPORTS}/{first}/activate", json={"periods": [f"{YEAR}-01"]})
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["periods"] == [f"{YEAR}-01"]


def test_activation_without_body_switches_whole_scope(http: ImportsHttp) -> None:
    first, second = _applied_pair(http)

    response = http.admin("POST", f"{IMPORTS}/{first}/activate")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["selected_periods"] == [f"{YEAR}-01", f"{YEAR}-02", f"{YEAR}-03"]
    assert body["details"]["is_fully_active"] is True
    items = {item["batch_id"]: item for item in http.admin("GET", IMPORTS).json()["items"]}
    assert items[second]["status"] == "SUPERSEDED"


def test_malformed_period_in_selection_is_rejected(http: ImportsHttp) -> None:
    first, _ = _applied_pair(http)

    assert (
        http.admin("POST", f"{IMPORTS}/{first}/activate", json={"periods": ["2026-13"]}).status_code
        == 422
    )
    assert (
        http.admin("POST", f"{IMPORTS}/{first}/activate", json={"periods": []}).status_code == 422
    )
    assert (
        http.admin(
            "GET", f"{IMPORTS}/{first}/activation-preview", params={"periods": ["2026/04"]}
        ).status_code
        == 422
    )
