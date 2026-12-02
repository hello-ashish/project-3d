-- STARK INTERFACE PostgreSQL Initialization
-- Ensures UUID generation helpers are available at cluster initialization.
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
