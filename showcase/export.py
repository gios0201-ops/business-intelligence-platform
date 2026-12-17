import io
import json
import re
import zipfile
from os import environ
from pathlib import Path

from app.api.v1 import limits as l
from app.core.database import get_engine
from app.main import app
from fastapi.testclient import TestClient

out = Path(environ["NOVA_BUILD"]) / "ui" / "dist"
if (
    environ["DATABASE_URL"]
    != f"postgresql+psycopg://nova@127.0.0.1:{environ['PGPORT']}/nova_demo"
    or not environ["NOVA_BUILD"].startswith("/tmp/nova.")
):
    raise RuntimeError("Use showcase/build.sh")
if not __debug__:
    raise RuntimeError("Export validation must not be disabled")
c = TestClient(app)
r = c.post(
    "/api/v1/auth/demo",
    headers={"Origin": "http://127.0.0.1:5180", "X-CSRF-Protection": "1"},
)
assert r.status_code == 200, r.text[:60]


def get(path, params):
    r = c.get("/api/v1/" + path, params=params)
    if r.status_code != 200:
        raise ValueError((path, params, r.status_code, r.text[:160]))
    return r


target = out / "reports"
target.mkdir()


def write(key, body):
    s = json.dumps(body, default=str, ensure_ascii=False, separators=(",", ":"))
    assert not re.search(
        r"@|\.ru\b|https?://|password|token|secret|/workspace/", s, re.I
    ), key
    (target / (key + ".json")).write_text(s)


def xlsx(key, content):
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        assert z.testzip() is None
        for n in z.namelist():
            assert "externalLinks" not in n
            if n.startswith("xl/worksheets/") or n == "docProps/core.xml":
                assert not re.search(
                    r"@|\.ru\b|password|/workspace/", z.read(n).decode(), re.I
                ), key
    (target / (key + ".xlsx")).write_bytes(content)


periods = get("periods", {}).json()
periods["years"] = [y for y in periods["years"] if y["year"] in (2024, 2025, 2026)]
write("periods", periods)
for y in (2026, 2025, 2024):
    for mode in [
        {},
        *({"month": m} for m in range(1, 13)),
        *({"quarter": q} for q in range(1, 5)),
    ]:
        p = {"year": y, **mode}
        suffix = str(y) + "".join("-" + k[0] + str(v) for k, v in mode.items())
        for route in ["dashboard", "reference"]:
            key = route + "-" + suffix
            write(key, get(route, p).json())
            xlsx(key, get(route + "/export", p).content)
        detail = get("finance/details", {**p, "limit": 500}).json()
        assert detail["total_rows"] == len(detail["rows"])
        write("details-" + suffix, detail)
        if "quarter" in mode:
            continue
        with l.snapshot_connection(get_engine()) as conn:
            ctx = l.build_limits_context(
                conn, year=y, as_of_period=y * 100 + mode["month"] if mode else None
            )
            rpt = l.limits_report_from_context(ctx)
            body = l.serialization.limits_report(rpt)
            extra = {}
            for a in body["articles"]:
                code = a["code"]
                extra["articles/" + code] = l.serialization.limit_article_detail(
                    l.article_detail_from_context(ctx, code)
                )
            for g in body["gge_groups"]:
                code = g["code"]
                extra["gge-groups/" + code] = l.serialization.gge_group_detail(
                    l.gge_group_detail_from_context(ctx, code)
                )
            write("limits-" + suffix, body)
            write("breakdown-" + suffix, extra)
            xlsx("limits-" + suffix, l.workbook_bytes(rpt))
    print("Done", y, flush=True)
c.close()
assert len(list(target.glob("*.json"))) == 232
assert len(list(target.glob("*.xlsx"))) == 141
for file in out.rglob("*"):
    if not file.is_file():
        continue
    assert file.suffix in {".json", ".xlsx", ".svg", ".html", ".js", ".css"}, file.name
    if file.suffix in {".html", ".js", ".css", ".svg"}:
        assert not re.search(
            r"/admin/|/auth/|@nova\.test|login-email|sourceMappingURL=",
            file.read_text(),
        ), file.name
