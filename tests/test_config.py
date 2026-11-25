from analyst.config import DbSettings


def _settings(**overrides) -> DbSettings:
    base = dict(
        server="localhost",
        database="ERPAnalyst",
        driver="ODBC Driver 18 for SQL Server",
        trusted_connection=True,
        user="",
        password="",
        trust_server_certificate=True,
    )
    base.update(overrides)
    return DbSettings(**base)


def test_windows_auth_string_has_no_credentials() -> None:
    s = _settings().odbc_string()
    assert "Trusted_Connection=yes" in s
    assert "UID=" not in s and "PWD=" not in s
    assert "DRIVER={ODBC Driver 18 for SQL Server}" in s


def test_sql_login_and_database_override() -> None:
    s = _settings(trusted_connection=False, user="u", password="p").odbc_string("master")
    assert "DATABASE=master" in s
    assert "UID=u" in s and "PWD=p" in s
