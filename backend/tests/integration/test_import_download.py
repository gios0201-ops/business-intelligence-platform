"""Download the exact stored Excel; never reconstruct or reapply business data."""

from pathlib import Path
from urllib.parse import quote

import pytest
from sqlalchemy import text

from tests.integration.imports_admin_helpers import audit_actions, fact_rows
from tests.integration.test_api_admin_imports import IMPORTS, XLSX, ImportsHttp
from tests.integration.test_api_admin_imports import http as http


def uploaded(http: ImportsHttp, filename: str = "Применённый факт.xlsx") -> tuple[int, bytes]:
    payload = http.workbook("FIN_FACT", fact_rows(2))
    response = http.upload("FIN_FACT", payload, file_name=filename)
    assert response.status_code == 201
    return response.json()["batch_id"], payload


@pytest.mark.parametrize("applied", [False, True])
def test_download_exact_original_without_changing_data(http: ImportsHttp, applied: bool) -> None:
    name = "Применённый факт.xlsx"
    batch, payload = uploaded(http, name)
    if applied:
        assert http.admin("POST", f"{IMPORTS}/{batch}/apply").status_code == 200
    before = http.admin("GET", f"{IMPORTS}/{batch}").json()
    audit_before = audit_actions(http.engine)
    with http.engine.connect() as c:
        facts_before = c.execute(text("SELECT * FROM fact_finance ORDER BY fact_id")).all()
    response = http.admin("GET", f"{IMPORTS}/{batch}/file")
    assert response.status_code == 200
    assert response.content == payload
    assert response.headers["content-type"] == XLSX
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert f"filename*=UTF-8''{quote(name, safe='')}" in response.headers["content-disposition"]
    assert http.admin("GET", f"{IMPORTS}/{batch}").json() == before
    assert audit_actions(http.engine) == audit_before
    with http.engine.connect() as c:
        assert c.execute(text("SELECT * FROM fact_finance ORDER BY fact_id")).all() == facts_before


def test_anonymous_and_user_cannot_download(http: ImportsHttp) -> None:
    batch, _ = uploaded(http)
    path = f"{IMPORTS}/{batch}/file"
    assert http.call("GET", path, None).status_code == 401
    assert http.call("GET", path, http.user_token).status_code == 403
    assert http.admin("GET", f"{IMPORTS}/99999999/file").status_code == 404


@pytest.mark.parametrize(
    "failure", ["deleted", "missing", "corrupt", "unsafe_key", "outside_symlink", "non_excel"]
)
def test_unavailable_original_never_leaks_paths(
    http: ImportsHttp, failure: str, tmp_path: Path
) -> None:
    batch, _ = uploaded(http)
    with http.engine.connect() as c:
        key = c.execute(
            text("SELECT stored_path FROM import_batch WHERE batch_id=:id"), {"id": batch}
        ).scalar_one()
    path = http.storage_dir / key
    if failure == "deleted":
        assert http.admin("DELETE", f"{IMPORTS}/{batch}/file").status_code == 200
    elif failure == "missing":
        path.unlink()
    elif failure == "corrupt":
        path.write_bytes(b"not the original file")
    elif failure == "unsafe_key":
        with http.engine.begin() as c:
            c.execute(
                text("UPDATE import_batch SET stored_path='../outside.xlsx' WHERE batch_id=:id"),
                {"id": batch},
            )
    elif failure == "outside_symlink":
        outside = tmp_path / "outside.xlsx"
        outside.write_bytes(b"private fixture content")
        path.unlink()
        path.symlink_to(outside)
    else:
        with http.engine.begin() as c:
            c.execute(
                text("UPDATE import_batch SET source_system='1C_BUH' WHERE batch_id=:id"),
                {"id": batch},
            )
    response = http.admin("GET", f"{IMPORTS}/{batch}/file")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "IMPORT_FILE_UNAVAILABLE"
    assert key not in response.text
    assert "private fixture content" not in response.text
