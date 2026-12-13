-- phase: migrate
-- release: 3
UPDATE users SET bio = '' WHERE bio IS NULL;
