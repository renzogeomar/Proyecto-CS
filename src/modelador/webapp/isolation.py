"""Verificación de las credenciales efectivas antes de migrar en producción."""

import psycopg

IDENTITY = """
SELECT current_database(), current_user,
       (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls)
       OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member = r.oid)
FROM pg_roles r WHERE r.rolname = current_user
"""


def _can_connect(connection, database):
    return connection.execute(
        "SELECT EXISTS (SELECT 1 FROM pg_database WHERE datname = %s AND has_database_privilege(oid, 'CONNECT'))",
        (database,),
    ).fetchone()[0]


def verify_database_isolation(app_dsn, validation_dsn):
    try:
        with (
            psycopg.connect(app_dsn, connect_timeout=5, autocommit=True) as app,
            psycopg.connect(validation_dsn, connect_timeout=5, autocommit=True) as validator,
        ):
            app_db, app_role, app_elevated = app.execute(IDENTITY).fetchone()
            validation_db, validation_role, validation_elevated = validator.execute(IDENTITY).fetchone()
            if app_db == validation_db or app_role == validation_role:
                raise RuntimeError("PostgreSQL requiere bases y roles efectivos diferentes.")
            if app_elevated or validation_elevated:
                raise RuntimeError("Las credenciales de producción deben usar roles sin privilegios elevados ni membresías.")
            if _can_connect(validator, app_db) or _can_connect(app, validation_db):
                raise RuntimeError("Revoca CONNECT cruzado, incluidos los permisos de PUBLIC.")
            accepts_ddl = validator.execute("""SELECT
                has_database_privilege(current_database(), 'CREATE')
                AND NOT pg_has_role(datdba, 'MEMBER')
                AND NOT EXISTS (SELECT 1 FROM pg_namespace
                    WHERE nspname = 'public' AND has_schema_privilege(oid, 'CREATE'))
                FROM pg_database WHERE datname = current_database()""").fetchone()[0]
            if not accepts_ddl:
                raise RuntimeError("El validador requiere CREATE en su base, sin propiedad ni CREATE sobre public.")
    except (psycopg.Error, ValueError):
        raise RuntimeError("No se pudieron verificar las credenciales y la separación de PostgreSQL.") from None
