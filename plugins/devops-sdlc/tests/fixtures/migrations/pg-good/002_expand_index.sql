-- phase: expand
-- release: 3
-- CONCURRENTLY cannot run in a transaction, so this file has no SET LOCAL.
CREATE INDEX CONCURRENTLY orders_note_idx ON orders (note);
