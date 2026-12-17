"""Check the local demo through its HTTP entry point, without elevated permissions."""

import argparse
import io
import json
import zipfile
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener


def main(port: int) -> None:
    origin = f"http://127.0.0.1:{port}"
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    def call(path: str, expected: int = 200, *, post: bool = False, csrf: bool = True) -> bytes:
        headers = {"Origin": origin, "X-CSRF-Protection": "1"} if post and csrf else {}
        req = Request(origin + path, data=b"" if post else None, headers=headers)
        try:
            response = client.open(req, timeout=30)
        except HTTPError as exc:
            response = exc
        with response:
            if response.status != expected:
                raise RuntimeError(f"{path} returned {response.status}, expected {expected}")
            return response.read()

    call("/api/health/ready")
    api = "/api/v1/"
    call(api + "auth/demo", 403, post=True, csrf=False)
    user = json.loads(call(api + "auth/demo", post=True))["user"]
    if user["roles"] != ["USER"] or user["email"] != "director@nova.test":
        raise RuntimeError("Unexpected demo identity or role")
    try:
        call(api + "admin/users", 403)
        call(api + "admin/imports", 403)
        for year in (2024, 2025, 2026):
            query = f"?year={year}&month=11"
            dashboard = json.loads(call(api + "dashboard" + query))
            if not all(dashboard.get(k) for k in ("plan_fact", "cashflow", "headcount")):
                raise RuntimeError(f"Incomplete dashboard for {year}")
            call(api + f"limits?year={year}")
            with zipfile.ZipFile(io.BytesIO(call(api + "dashboard/export" + query))) as workbook:
                if "xl/workbook.xml" not in workbook.namelist() or workbook.testzip():
                    raise RuntimeError(f"Invalid export for {year}")
            print(f"{year} · dashboard, limits, XLSX OK")
    finally:
        call(api + "auth/logout", 204, post=True)
    call(api + "auth/me", 401)
    print("CSRF, read-only access and logout OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    main(parser.parse_args().port)
