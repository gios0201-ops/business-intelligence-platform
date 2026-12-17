"""Access guard must fail closed even if one of the local flags is left enabled."""

import pytest

from app.core.config import Settings
from app.demo import demo_enabled


def test_local_demo_requires_all_conditions() -> None:
    demo = Settings(
        app_env="development",
        dev_login_enabled=True,
        database_url="postgresql+psycopg://localhost/nova_demo",
        auth_otp_hmac_secret="unit-test-only-" * 4,
        auth_mail_provider="console",
    )
    assert demo_enabled(demo)
    for change in (
        {"app_env": "production"},
        {"app_env": "test"},
        {"dev_login_enabled": False},
        {"auth_mail_provider": "smtp"},
    ):
        assert not demo_enabled(demo.model_copy(update=change))


@pytest.mark.parametrize("dbname", ["demo", "nova", "nova_demo_other", "other_demo", "nova_test"])
def test_other_databases_are_denied(dbname: str) -> None:
    settings = Settings(
        app_env="development",
        dev_login_enabled=True,
        database_url=f"postgresql+psycopg://localhost/{dbname}",
        auth_otp_hmac_secret="unit-test-only-" * 4,
        auth_mail_provider="console",
    )
    assert not demo_enabled(settings)
