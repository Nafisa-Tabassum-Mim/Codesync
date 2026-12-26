-- Additive migration for Complete Room Member Management.
ALTER TABLE users ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT 1;
ALTER TABLE room_access ADD COLUMN require_approval BOOLEAN NOT NULL DEFAULT 1;
ALTER TABLE room_access ADD COLUMN created_at DATETIME;
ALTER TABLE room_access ADD COLUMN updated_at DATETIME;
ALTER TABLE room_removed_members ADD COLUMN removed_by INTEGER;
