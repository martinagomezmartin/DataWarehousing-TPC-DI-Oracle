import os


def get_connection():
    """Create an Oracle connection using ORACLE_USER, ORACLE_PASSWORD, ORACLE_DSN."""
    setting_names = ("ORACLE_USER", "ORACLE_PASSWORD", "ORACLE_DSN")
    settings = {name: os.environ.get(name) for name in setting_names}
    missing = [name for name, value in settings.items() if not value]
    if missing:
        raise RuntimeError(
            "Missing Oracle connection environment variable(s): "
            + ", ".join(missing)
        )

    try:
        import oracledb
    except ImportError as error:
        raise RuntimeError(
            "The python-oracledb package is required to load staging data"
        ) from error

    return oracledb.connect(
        user=settings["ORACLE_USER"],
        password=settings["ORACLE_PASSWORD"],
        dsn=settings["ORACLE_DSN"],
    )
