-- phase: migrate
-- release: 3
SET search_path = app;
SELECT pg_advisory_lock(42);
