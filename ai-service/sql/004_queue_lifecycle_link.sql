-- Link durable ingestion jobs to document_versions and index_versions.
-- Depends on 001_ai_schema.sql, 002_ingestion_queue.sql, and 003_document_lifecycle.sql.

ALTER TABLE ingestion_jobs
    ADD COLUMN IF NOT EXISTS document_version_id uuid REFERENCES document_versions(id) ON DELETE CASCADE;

ALTER TABLE ingestion_jobs
    ADD COLUMN IF NOT EXISTS index_version_id uuid REFERENCES index_versions(id) ON DELETE SET NULL;
