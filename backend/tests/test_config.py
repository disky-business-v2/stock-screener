from app.core.config import Settings


def test_defaults_need_no_environment():
    settings = Settings(_env_file=None)

    assert settings.database_url.startswith("sqlite:///")
    assert settings.app_env == "development"


def test_environment_variables_override_defaults(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@localhost/screener")
    monkeypatch.setenv("APP_ENV", "production")

    settings = Settings(_env_file=None)

    assert settings.database_url == "postgresql+psycopg://u:p@localhost/screener"
    assert settings.app_env == "production"


def test_cors_origins_are_split_and_trimmed():
    settings = Settings(_env_file=None, cors_origins=" http://a.test , http://b.test,, ")

    assert settings.cors_origin_list == ["http://a.test", "http://b.test"]
