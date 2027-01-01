"""PostgreSQL integrity triggers for the Files domain.

These triggers are the database backstop for private file immutability,
append-only version/checksum history, no hard deletion, one-way upload session
and processing job transitions, single-use download grants and idempotency
record immutability. Application services enforce permissions, locking and
storage rules; residual direct-superuser bypass remains documented debt.
"""

from django.db import migrations


FORWARD_SQL = [
    # Design files: no delete, immutable identity/display metadata, sequential
    # current version pointer and order/owner/item membership consistency.
    """
    CREATE OR REPLACE FUNCTION files_designfile_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        order_customer uuid;
        item_order uuid;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Design files cannot be deleted';
        END IF;

        IF TG_OP = 'UPDATE' THEN
            IF NEW.order_id IS DISTINCT FROM OLD.order_id
               OR NEW.order_item_id IS DISTINCT FROM OLD.order_item_id
               OR NEW.owner_id IS DISTINCT FROM OLD.owner_id
               OR NEW.display_name IS DISTINCT FROM OLD.display_name
               OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
               OR NEW.request_id IS DISTINCT FROM OLD.request_id
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'Design file identity and display metadata are immutable';
            END IF;
            IF NEW.current_version_number IS DISTINCT FROM OLD.current_version_number THEN
                IF NEW.current_version_number <> OLD.current_version_number + 1 THEN
                    RAISE EXCEPTION 'Design file current version can only advance by one';
                END IF;
                IF NOT EXISTS (
                    SELECT 1
                      FROM files_fileversion v
                     WHERE v.design_file_id = NEW.id
                       AND v.version_number = NEW.current_version_number
                ) THEN
                    RAISE EXCEPTION 'Design file current version must reference an existing version';
                END IF;
            END IF;
        END IF;

        SELECT customer_id INTO order_customer
          FROM orders_order
         WHERE id = NEW.order_id;
        IF order_customer IS NULL OR order_customer IS DISTINCT FROM NEW.owner_id THEN
            RAISE EXCEPTION 'Design file owner must match the order customer';
        END IF;
        IF NEW.order_item_id IS NOT NULL THEN
            SELECT order_id INTO item_order
              FROM orders_orderitem
             WHERE id = NEW.order_item_id;
            IF item_order IS DISTINCT FROM NEW.order_id THEN
                RAISE EXCEPTION 'Design file order item must belong to the order';
            END IF;
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER files_designfile_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON files_designfile
    FOR EACH ROW EXECUTE FUNCTION files_designfile_guard();
    """,
    # File versions: append-only, sequential per design file and server-generated
    # storage key under the order prefix matching the exact version id/extension.
    """
    CREATE OR REPLACE FUNCTION files_version_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        df_order uuid;
        df_current integer;
        existing_versions integer;
        expected_key text;
        expected_ext text;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'File versions are immutable and cannot be deleted';
        END IF;

        SELECT order_id, current_version_number
          INTO df_order, df_current
          FROM files_designfile
         WHERE id = NEW.design_file_id;
        IF df_order IS NULL THEN
            RAISE EXCEPTION 'File version must reference a design file';
        END IF;

        IF NEW.version_number = 1 THEN
            IF df_current <> 1 THEN
                RAISE EXCEPTION 'First file version requires design file version pointer 1';
            END IF;
            SELECT count(*) INTO existing_versions
              FROM files_fileversion
             WHERE design_file_id = NEW.design_file_id;
            IF existing_versions <> 0 THEN
                RAISE EXCEPTION 'First file version must be unique for the design file';
            END IF;
        ELSIF NEW.version_number = df_current + 1 THEN
            IF NOT EXISTS (
                SELECT 1
                  FROM files_fileversion
                 WHERE design_file_id = NEW.design_file_id
                   AND version_number = df_current
            ) THEN
                RAISE EXCEPTION 'Previous file version must exist before creating the next version';
            END IF;
        ELSE
            RAISE EXCEPTION 'File version number must be sequential';
        END IF;

        expected_ext := CASE NEW.detected_format
            WHEN 'pdf' THEN 'pdf'
            WHEN 'png' THEN 'png'
            WHEN 'jpeg' THEN 'jpg'
            WHEN 'tiff' THEN 'tif'
            ELSE NULL
        END;
        IF expected_ext IS NULL THEN
            RAISE EXCEPTION 'File version format is not supported';
        END IF;
        expected_key := 'files/' || df_order::text || '/'
            || replace(NEW.id::text, '-', '') || '.' || expected_ext;
        IF NEW.storage_key IS DISTINCT FROM expected_key THEN
            RAISE EXCEPTION 'File version storage key must match the server-generated key pattern';
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER files_version_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON files_fileversion
    FOR EACH ROW EXECUTE FUNCTION files_version_guard();
    """,
    # Checksums: append-only and bound to the exact file version digest/size.
    """
    CREATE OR REPLACE FUNCTION files_checksum_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        version_hash text;
        version_size bigint;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'File checksums are immutable and cannot be deleted';
        END IF;

        SELECT checksum_sha256, size_bytes
          INTO version_hash, version_size
          FROM files_fileversion
         WHERE id = NEW.file_version_id;
        IF version_hash IS NULL THEN
            RAISE EXCEPTION 'File checksum must reference a file version';
        END IF;
        IF NEW.value IS DISTINCT FROM version_hash
           OR NEW.size_bytes IS DISTINCT FROM version_size THEN
            RAISE EXCEPTION 'File checksum must match its file version digest and size';
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER files_checksum_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON files_filechecksum
    FOR EACH ROW EXECUTE FUNCTION files_checksum_guard();
    """,
    # Upload sessions: no delete, immutable request/content, one-way status and
    # completion metadata bound to a version of the same order.
    """
    CREATE OR REPLACE FUNCTION files_upload_session_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        df_order uuid;
        item_order uuid;
        completed_df uuid;
        completed_order uuid;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Upload sessions cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'in_progress' THEN
                RAISE EXCEPTION 'New upload sessions must be in progress';
            END IF;
            IF NEW.completed_version_id IS NOT NULL OR NEW.completed_at IS NOT NULL THEN
                RAISE EXCEPTION 'New upload sessions cannot be completed';
            END IF;
            IF NEW.design_file_id IS NOT NULL THEN
                SELECT order_id INTO df_order
                  FROM files_designfile
                 WHERE id = NEW.design_file_id;
                IF df_order IS DISTINCT FROM NEW.order_id THEN
                    RAISE EXCEPTION 'Upload session design file must belong to the order';
                END IF;
            END IF;
            IF NEW.order_item_id IS NOT NULL THEN
                SELECT order_id INTO item_order
                  FROM orders_orderitem
                 WHERE id = NEW.order_item_id;
                IF item_order IS DISTINCT FROM NEW.order_id THEN
                    RAISE EXCEPTION 'Upload session order item must belong to the order';
                END IF;
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.order_id IS DISTINCT FROM OLD.order_id
           OR NEW.order_item_id IS DISTINCT FROM OLD.order_item_id
           OR NEW.design_file_id IS DISTINCT FROM OLD.design_file_id
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.original_filename IS DISTINCT FROM OLD.original_filename
           OR NEW.total_size_bytes IS DISTINCT FROM OLD.total_size_bytes
           OR NEW.chunk_size_bytes IS DISTINCT FROM OLD.chunk_size_bytes
           OR NEW.total_chunks IS DISTINCT FROM OLD.total_chunks
           OR NEW.expected_checksum_sha256 IS DISTINCT FROM OLD.expected_checksum_sha256
           OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
           OR NEW.request_id IS DISTINCT FROM OLD.request_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Upload session request content and expiry are immutable';
        END IF;

        IF NEW.status IS DISTINCT FROM OLD.status THEN
            IF OLD.status <> 'in_progress'
               OR NEW.status NOT IN ('completed', 'failed', 'cancelled') THEN
                RAISE EXCEPTION 'Invalid upload session status transition';
            END IF;
        END IF;

        IF NEW.status = 'completed' THEN
            IF NEW.completed_version_id IS NULL
               OR NEW.completed_at IS NULL
               OR NEW.failure_code <> '' THEN
                RAISE EXCEPTION 'Completed upload sessions require a version and completion timestamp';
            END IF;
            SELECT design_file_id INTO completed_df
              FROM files_fileversion
             WHERE id = NEW.completed_version_id;
            IF completed_df IS NULL THEN
                RAISE EXCEPTION 'Completed upload session must reference a file version';
            END IF;
            SELECT order_id INTO completed_order
              FROM files_designfile
             WHERE id = completed_df;
            IF completed_order IS DISTINCT FROM NEW.order_id THEN
                RAISE EXCEPTION 'Completed upload version must belong to the session order';
            END IF;
            IF NEW.design_file_id IS NOT NULL AND NEW.design_file_id IS DISTINCT FROM completed_df THEN
                RAISE EXCEPTION 'Completed upload version must belong to the session design file';
            END IF;
        ELSE
            IF NEW.completed_version_id IS NOT NULL OR NEW.completed_at IS NOT NULL THEN
                RAISE EXCEPTION 'Only completed upload sessions may reference a completed version';
            END IF;
            IF NEW.status = 'failed' AND NEW.failure_code = '' THEN
                RAISE EXCEPTION 'Failed upload sessions require a failure code';
            END IF;
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER files_upload_session_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON files_fileuploadsession
    FOR EACH ROW EXECUTE FUNCTION files_upload_session_guard();
    """,
    # Download grants: no delete, immutable identity/token/expiry, single-use.
    """
    CREATE OR REPLACE FUNCTION files_access_grant_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Download grants cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.used_at IS NOT NULL THEN
                RAISE EXCEPTION 'New download grants must be unused';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.file_version_id IS DISTINCT FROM OLD.file_version_id
           OR NEW.user_id IS DISTINCT FROM OLD.user_id
           OR NEW.token_hash IS DISTINCT FROM OLD.token_hash
           OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.request_id IS DISTINCT FROM OLD.request_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Download grant identity, token and expiry are immutable';
        END IF;
        IF OLD.used_at IS NOT NULL THEN
            RAISE EXCEPTION 'Used download grants are immutable and single-use';
        END IF;
        IF NEW.used_at IS NOT NULL AND NEW.used_at > OLD.expires_at THEN
            RAISE EXCEPTION 'Download grants cannot be used after expiry';
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER files_access_grant_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON files_fileaccessgrant
    FOR EACH ROW EXECUTE FUNCTION files_access_grant_guard();
    """,
    # Processing jobs: no delete, immutable identity, one-way status and bounded
    # attempts; succeeded jobs are immutable.
    """
    CREATE OR REPLACE FUNCTION files_processing_job_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'File processing jobs cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'pending'
               OR NEW.attempts <> 0
               OR NEW.started_at IS NOT NULL
               OR NEW.finished_at IS NOT NULL THEN
                RAISE EXCEPTION 'New processing jobs must be pending without attempts';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.file_version_id IS DISTINCT FROM OLD.file_version_id
           OR NEW.job_type IS DISTINCT FROM OLD.job_type
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Processing job identity is immutable';
        END IF;
        IF NEW.attempts < OLD.attempts THEN
            RAISE EXCEPTION 'Processing job attempts cannot decrease';
        END IF;

        IF OLD.status = 'succeeded' THEN
            RAISE EXCEPTION 'Succeeded processing jobs are immutable';
        END IF;

        IF NEW.status IS DISTINCT FROM OLD.status THEN
            IF NEW.status = 'running' THEN
                IF OLD.status NOT IN ('pending', 'running', 'failed') THEN
                    RAISE EXCEPTION 'Invalid processing job transition to running';
                END IF;
                IF NEW.attempts <= OLD.attempts THEN
                    RAISE EXCEPTION 'Running a processing job must increment attempts';
                END IF;
                IF NEW.attempts > 3 THEN
                    RAISE EXCEPTION 'Processing job attempts exceed the configured maximum';
                END IF;
            ELSIF NEW.status IN ('succeeded', 'failed') THEN
                IF OLD.status NOT IN ('pending', 'running', 'failed') THEN
                    RAISE EXCEPTION 'Invalid processing job terminal transition';
                END IF;
            ELSE
                RAISE EXCEPTION 'Invalid processing job status transition';
            END IF;
        END IF;

        IF NEW.status = 'succeeded' THEN
            IF NEW.error_code <> ''
               OR NEW.error_message <> ''
               OR NEW.finished_at IS NULL THEN
                RAISE EXCEPTION 'Succeeded processing jobs cannot carry errors';
            END IF;
        ELSIF NEW.status = 'failed' THEN
            IF NEW.error_code = '' OR NEW.finished_at IS NULL THEN
                RAISE EXCEPTION 'Failed processing jobs require an error code and finish timestamp';
            END IF;
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER files_processing_job_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON files_fileprocessingjob
    FOR EACH ROW EXECUTE FUNCTION files_processing_job_guard();
    """,
    # Idempotency records: append-only.
    """
    CREATE OR REPLACE FUNCTION files_idempotency_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'File idempotency records are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER files_idempotency_guard_trg
    BEFORE UPDATE OR DELETE ON files_fileidempotencyrecord
    FOR EACH ROW EXECUTE FUNCTION files_idempotency_guard();
    """,
]


REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS files_idempotency_guard_trg ON files_fileidempotencyrecord;",
    "DROP FUNCTION IF EXISTS files_idempotency_guard();",
    "DROP TRIGGER IF EXISTS files_processing_job_guard_trg ON files_fileprocessingjob;",
    "DROP FUNCTION IF EXISTS files_processing_job_guard();",
    "DROP TRIGGER IF EXISTS files_access_grant_guard_trg ON files_fileaccessgrant;",
    "DROP FUNCTION IF EXISTS files_access_grant_guard();",
    "DROP TRIGGER IF EXISTS files_upload_session_guard_trg ON files_fileuploadsession;",
    "DROP FUNCTION IF EXISTS files_upload_session_guard();",
    "DROP TRIGGER IF EXISTS files_checksum_guard_trg ON files_filechecksum;",
    "DROP FUNCTION IF EXISTS files_checksum_guard();",
    "DROP TRIGGER IF EXISTS files_version_guard_trg ON files_fileversion;",
    "DROP FUNCTION IF EXISTS files_version_guard();",
    "DROP TRIGGER IF EXISTS files_designfile_guard_trg ON files_designfile;",
    "DROP FUNCTION IF EXISTS files_designfile_guard();",
]


class Migration(migrations.Migration):

    dependencies = [
        ("files", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(FORWARD_SQL, REVERSE_SQL),
    ]
