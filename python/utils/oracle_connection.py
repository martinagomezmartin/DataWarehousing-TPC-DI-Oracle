import os
from pathlib import Path


# Find the project root
ROOT = Path(__file__).resolve().parents[2]

# Look for a local configuration file
ENV_FILE = ROOT / "oracle.env"

if not ENV_FILE.is_file():
    ENV_FILE = ROOT / ".env"


# Load the file only if Oracle settings are missing
if ENV_FILE.is_file() and not all(
    os.environ.get(key)
    for key in ("ORACLE_USER", "ORACLE_PASSWORD", "ORACLE_DSN")
):
    from dotenv import load_dotenv

    load_dotenv(ENV_FILE, override=False)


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
