-- Ejecutar como administrador conectado a la base de aplicación dedicada.
-- Las contraseñas se asignan aparte con \password. No se reciben por argumentos.
\set ON_ERROR_STOP on

DO $$
BEGIN
    IF current_database() = 'modelador_validation' THEN
        RAISE EXCEPTION 'Conecta primero a la base dedicada de la aplicación.';
    END IF;
END
$$;
SELECT current_database() AS app_database \gset

SELECT 'CREATE ROLE modelador_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'modelador_app') \gexec
SELECT 'CREATE ROLE modelador_validator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'modelador_validator') \gexec
SELECT 'CREATE DATABASE modelador_validation'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'modelador_validation') \gexec

REVOKE ALL ON DATABASE :"app_database" FROM PUBLIC, modelador_validator;
GRANT CONNECT ON DATABASE :"app_database" TO modelador_app;
REVOKE ALL ON DATABASE modelador_validation FROM PUBLIC, modelador_app;
GRANT CONNECT, CREATE ON DATABASE modelador_validation TO modelador_validator;

CREATE SCHEMA IF NOT EXISTS modelador_app_data;
REVOKE ALL ON SCHEMA modelador_app_data FROM PUBLIC, modelador_validator;
GRANT USAGE, CREATE ON SCHEMA modelador_app_data TO modelador_app;
ALTER ROLE modelador_app IN DATABASE :"app_database" SET search_path TO modelador_app_data;
ALTER ROLE modelador_validator SET statement_timeout TO '8s';
ALTER ROLE modelador_validator SET lock_timeout TO '2s';
ALTER ROLE modelador_validator SET idle_in_transaction_session_timeout TO '15s';
ALTER ROLE modelador_validator CONNECTION LIMIT 3;

\connect modelador_validation
REVOKE ALL ON SCHEMA public FROM PUBLIC, modelador_app, modelador_validator;
