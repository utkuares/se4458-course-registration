"""
Shared database helper used by every Lambda function (deployed as a Lambda Layer).

- Reads the RDS master credentials from AWS Secrets Manager (never hard-coded).
- Re-uses one connection per Lambda container, so warm invocations do not open
  a new database connection every time.
"""
import json
import os
import ssl

import boto3
import pg8000.native

_secret = None
_conn = None


def _get_secret(force_refresh=False):
    """Return {"username": ..., "password": ...}.

    Locally (tests) DB_USER / DB_PASSWORD can be used instead of Secrets Manager.
    """
    global _secret
    if os.environ.get("DB_PASSWORD"):
        return {"username": os.environ.get("DB_USER", "postgres"),
                "password": os.environ["DB_PASSWORD"]}
    if _secret is None or force_refresh:
        client = boto3.client("secretsmanager")
        response = client.get_secret_value(SecretId=os.environ["DB_SECRET_ARN"])
        _secret = json.loads(response["SecretString"])
    return _secret


def _ssl_context():
    """Encrypt the connection (RDS requires SSL).

    Certificate verification is disabled because the Lambda runtime does not
    ship the RDS CA bundle - documented as a known limitation in the README.
    """
    if os.environ.get("DB_SSL", "require") == "disable":
        return None
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def _connect(secret):
    return pg8000.native.Connection(
        user=secret["username"],
        password=secret["password"],
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", "5432")),
        database=os.environ.get("DB_NAME", "registration"),
        ssl_context=_ssl_context(),
        timeout=10,
    )


def get_connection():
    """Return a live connection, re-using the cached one when it still works."""
    global _conn
    if _conn is not None:
        try:
            _conn.run("SELECT 1")
            return _conn
        except Exception:
            _conn = None
    try:
        _conn = _connect(_get_secret())
    except pg8000.exceptions.DatabaseError:
        # The managed master password may have been rotated -> fetch it again once.
        _conn = _connect(_get_secret(force_refresh=True))
    return _conn


def query(sql, **params):
    """Run a statement and return the rows as a list of dicts."""
    conn = get_connection()
    rows = conn.run(sql, **params)
    if not conn.columns:
        return []
    names = [c["name"] for c in conn.columns]
    return [dict(zip(names, row)) for row in rows]
