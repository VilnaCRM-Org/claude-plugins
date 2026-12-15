-- phase: expand
-- release: 3
ALTER TABLE orders ADD COLUMN note TEXT;
ALTER TABLE orders ADD CONSTRAINT note_len CHECK (length(note) < 200);
CREATE INDEX orders_note_idx ON orders (note);
