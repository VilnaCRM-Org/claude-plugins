-- phase: expand
-- release: 3
SET LOCAL lock_timeout = '2s';
ALTER TABLE orders ADD COLUMN note TEXT;
ALTER TABLE orders ADD CONSTRAINT note_len CHECK (length(note) < 200) NOT VALID;
