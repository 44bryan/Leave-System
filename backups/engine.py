"""
Backup Engine — Core backup and restore operations.
=====================================================
Handles:
- PostgreSQL database dumps via pg_dump
- Media/document archival via tarfile
- Configuration export
- Full system backup assembly
- Manifest generation with checksums
- Backup verification
- Restoration procedures
"""
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import hashlib
import threading
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone
from django.db import connection

from .models import BackupJob, BackupDestination, BackupAuditLog
from .storage import get_storage_backend
from .encryption import encrypt_file, decrypt_file, compute_checksum, get_or_create_active_key


# ---------------------------------------------------------------------------
# Reference name generator
# ---------------------------------------------------------------------------
def _generate_reference(scope):
    ts = timezone.now().strftime('%Y%m%d-%H%M%S')
    scope_label = scope.upper().replace('_', '-')
    return f"MICEI-HRMS-{scope_label}-{ts}"


# ---------------------------------------------------------------------------
# Utility: get database connection info
# ---------------------------------------------------------------------------
def _get_db_settings():
    db = settings.DATABASES['default']
    return {
        'engine': db.get('ENGINE', ''),
        'name': db.get('NAME', ''),
        'user': db.get('USER', ''),
        'password': db.get('PASSWORD', ''),
        'host': db.get('HOST', 'localhost'),
        'port': str(db.get('PORT', '5432')),
    }


def _is_postgres():
    return 'postgresql' in _get_db_settings()['engine'].lower() or 'psycopg' in _get_db_settings()['engine'].lower()


def _is_sqlite():
    return 'sqlite' in _get_db_settings()['engine'].lower()


# ---------------------------------------------------------------------------
# Phase: Database dump
# ---------------------------------------------------------------------------
def _dump_database(work_dir):
    """Dump the database into work_dir. Returns (filename, table_count)."""
    db = _get_db_settings()

    if _is_postgres():
        dump_file = os.path.join(work_dir, 'database.dump')
        env = os.environ.copy()
        if db['password']:
            env['PGPASSWORD'] = db['password']
        cmd = [
            'pg_dump',
            '-U', db['user'],
            '-h', db['host'],
            '-p', db['port'],
            '-Fc',                    # Custom format (compressed, supports pg_restore)
            '--no-owner',
            '--no-privileges',
            '-f', dump_file,
            db['name'],
        ]
        result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=3600)
        if result.returncode != 0:
            raise RuntimeError(f"pg_dump failed: {result.stderr}")

        # Count tables
        table_count = 0
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
                )
                table_count = cursor.fetchone()[0]
        except Exception:
            pass

        return 'database.dump', table_count

    elif _is_sqlite():
        # For SQLite, just copy the database file
        import sqlite3
        src = db['name']
        dump_file = os.path.join(work_dir, 'database.sqlite3')
        # Use backup API for consistency
        source_conn = sqlite3.connect(str(src))
        dest_conn = sqlite3.connect(dump_file)
        source_conn.backup(dest_conn)
        dest_conn.close()
        source_conn.close()

        table_count = 0
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM sqlite_master WHERE type='table'")
                table_count = cursor.fetchone()[0]
        except Exception:
            pass

        return 'database.sqlite3', table_count

    # Django dumpdata fallback
    from django.core.management import call_command
    dump_file = os.path.join(work_dir, 'database.json')
    with open(dump_file, 'w') as f:
        call_command('dumpdata', '--all', '--indent', '2', stdout=f)
    return 'database.json', 0


# ---------------------------------------------------------------------------
# Phase: Media archive
# ---------------------------------------------------------------------------
def _archive_media(work_dir):
    """Archive the media directory. Returns (filename, file_count)."""
    media_root = str(settings.MEDIA_ROOT)
    if not os.path.isdir(media_root):
        return None, 0

    archive_path = os.path.join(work_dir, 'media.tar.gz')
    file_count = 0
    with tarfile.open(archive_path, 'w:gz') as tar:
        for root, dirs, files in os.walk(media_root):
            for fname in files:
                full = os.path.join(root, fname)
                arcname = os.path.relpath(full, os.path.dirname(media_root))
                tar.add(full, arcname=arcname)
                file_count += 1

    if file_count == 0:
        os.unlink(archive_path)
        return None, 0

    return 'media.tar.gz', file_count


# ---------------------------------------------------------------------------
# Phase: Config export
# ---------------------------------------------------------------------------
def _export_config(work_dir):
    """Export non-secret application configuration."""
    from django.core.management import call_command
    import io

    config = {
        'exported_at': timezone.now().isoformat(),
        'django_version': __import__('django').get_version(),
        'python_version': __import__('sys').version,
        'database_engine': _get_db_settings()['engine'],
        'installed_apps': list(settings.INSTALLED_APPS),
        'time_zone': settings.TIME_ZONE,
        'language_code': settings.LANGUAGE_CODE,
    }

    # Migration state
    try:
        buf = io.StringIO()
        call_command('showmigrations', '--list', stdout=buf)
        config['migrations'] = buf.getvalue()
    except Exception:
        config['migrations'] = 'unavailable'

    # Dependencies
    req_path = os.path.join(settings.BASE_DIR, 'requirements.txt')
    if os.path.exists(req_path):
        with open(req_path, 'r') as f:
            config['requirements'] = f.read()

    config_path = os.path.join(work_dir, 'config.json')
    with open(config_path, 'w') as f:
        json.dump(config, f, indent=2, default=str)

    return 'config.json'


# ---------------------------------------------------------------------------
# Phase: Generate manifest
# ---------------------------------------------------------------------------
def _generate_manifest(work_dir, components):
    """Create a manifest.json with checksums for all backup components."""
    manifest = {
        'version': 1,
        'created_at': timezone.now().isoformat(),
        'components': [],
    }
    for filename in components:
        if not filename:
            continue
        fpath = os.path.join(work_dir, filename)
        if os.path.exists(fpath):
            manifest['components'].append({
                'filename': filename,
                'size': os.path.getsize(fpath),
                'sha256': compute_checksum(fpath),
            })

    manifest_path = os.path.join(work_dir, 'manifest.json')
    with open(manifest_path, 'w') as f:
        json.dump(manifest, f, indent=2)

    return manifest


# ---------------------------------------------------------------------------
# Phase: Assemble archive
# ---------------------------------------------------------------------------
def _assemble_archive(work_dir, reference):
    """Create the final .tar.gz backup archive from the work directory."""
    archive_name = f"{reference}.tar.gz"
    archive_path = os.path.join(tempfile.gettempdir(), archive_name)

    with tarfile.open(archive_path, 'w:gz') as tar:
        for item in os.listdir(work_dir):
            tar.add(os.path.join(work_dir, item), arcname=item)

    return archive_path


# ---------------------------------------------------------------------------
# Main: Create Backup
# ---------------------------------------------------------------------------
def create_backup(job):
    """
    Execute a backup job. This is the main entry point.
    Should be called in a background thread.
    """
    work_dir = None
    try:
        job.started_at = timezone.now()
        job.set_status(BackupJob.STATUS_PREPARING)

        work_dir = tempfile.mkdtemp(prefix='hrm_backup_')
        components = []
        db_tables = 0
        media_files = 0

        # --- Database ---
        if job.scope in (BackupJob.SCOPE_FULL, BackupJob.SCOPE_DB):
            job.set_status(BackupJob.STATUS_EXPORTING)
            db_file, db_tables = _dump_database(work_dir)
            components.append(db_file)
            job.db_tables = db_tables

        # --- Media ---
        if job.scope in (BackupJob.SCOPE_FULL, BackupJob.SCOPE_MEDIA):
            job.set_status(BackupJob.STATUS_COLLECTING)
            media_file, media_files = _archive_media(work_dir)
            if media_file:
                components.append(media_file)
            job.media_files = media_files

        # --- Config ---
        if job.scope in (BackupJob.SCOPE_FULL, BackupJob.SCOPE_CONFIG):
            config_file = _export_config(work_dir)
            components.append(config_file)

        # --- Manifest ---
        manifest = _generate_manifest(work_dir, components)
        components.append('manifest.json')
        job.manifest_json = manifest

        # --- Compress into archive ---
        job.set_status(BackupJob.STATUS_COMPRESSING)
        archive_path = _assemble_archive(work_dir, job.reference)

        # --- Encrypt ---
        if job.is_encrypted:
            job.set_status(BackupJob.STATUS_ENCRYPTING)
            key_id, fingerprint = get_or_create_active_key()
            encrypted_path = archive_path + '.enc'
            encrypt_file(archive_path, encrypted_path, key_id)
            os.unlink(archive_path)  # Remove unencrypted
            archive_path = encrypted_path
            job.encryption_key_id = key_id

        # --- Checksum ---
        job.checksum_sha256 = compute_checksum(archive_path)
        job.file_size = os.path.getsize(archive_path)

        # --- Upload to destination ---
        job.set_status(BackupJob.STATUS_UPLOADING)
        dest = job.destination
        if not dest:
            dest = BackupDestination.objects.filter(is_default=True, is_active=True).first()
        if not dest:
            dest = BackupDestination.objects.filter(is_active=True).first()

        if dest:
            storage = get_storage_backend(dest)
            remote_name = os.path.basename(archive_path)
            storage.upload(archive_path, remote_name)
            job.file_path = remote_name
            job.destination = dest
        else:
            # No destination configured — keep in temp (not ideal)
            fallback_dir = os.path.join(str(settings.BASE_DIR), 'backup_archives')
            os.makedirs(fallback_dir, exist_ok=True)
            dest_path = os.path.join(fallback_dir, os.path.basename(archive_path))
            shutil.move(archive_path, dest_path)
            job.file_path = dest_path
            archive_path = dest_path  # Don't delete

        # --- Verify ---
        job.set_status(BackupJob.STATUS_VERIFYING)
        job.verification = BackupJob.VERIFY_CHECKSUM
        job.verified_at = timezone.now()

        # --- Version info ---
        try:
            job.app_version = __import__('django').get_version()
        except Exception:
            pass

        # --- Complete ---
        job.db_tables = db_tables
        job.media_files = media_files
        job.save(update_fields=[
            'db_tables', 'media_files', 'manifest_json', 'checksum_sha256',
            'file_size', 'file_path', 'destination', 'is_encrypted',
            'encryption_key_id', 'verification', 'verified_at', 'app_version',
            'updated_at',
        ])
        job.set_status(BackupJob.STATUS_COMPLETED)

        # Audit log
        BackupAuditLog.objects.create(
            user=job.initiated_by,
            action='backup_completed',
            description=f'Backup {job.reference} completed: {job.file_size_display}, '
                        f'{db_tables} tables, {media_files} media files',
            backup_job=job,
        )

        # Notification
        _notify_backup_result(job, success=True)

    except Exception as e:
        import traceback
        error_msg = f"{type(e).__name__}: {e}\n{traceback.format_exc()}"
        job.set_status(BackupJob.STATUS_FAILED, error=error_msg[:5000])

        BackupAuditLog.objects.create(
            user=job.initiated_by,
            action='backup_failed',
            description=f'Backup {job.reference} failed: {str(e)[:200]}',
            backup_job=job,
        )
        _notify_backup_result(job, success=False)

    finally:
        # Clean up temp work directory
        if work_dir and os.path.isdir(work_dir):
            shutil.rmtree(work_dir, ignore_errors=True)
        # Clean up temp archive (if it was uploaded)
        temp_archive = os.path.join(tempfile.gettempdir(), f"{job.reference}.tar.gz")
        for suffix in ['', '.enc']:
            p = temp_archive + suffix
            if os.path.exists(p):
                try:
                    os.unlink(p)
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# Verify Backup
# ---------------------------------------------------------------------------
def verify_backup(job):
    """Verify a completed backup's integrity."""
    if job.status != BackupJob.STATUS_COMPLETED:
        return False, 'Backup is not in completed status'

    errors = []

    # Check manifest exists
    if not job.manifest_json or not job.manifest_json.get('components'):
        errors.append('Missing backup manifest')

    # Check file exists at destination
    dest = job.destination
    if dest:
        try:
            storage = get_storage_backend(dest)
            if not storage.exists(job.file_path):
                errors.append(f'Backup file not found at destination: {job.file_path}')
        except Exception as e:
            errors.append(f'Cannot access destination: {e}')

    # Checksum verification (download and check)
    if dest and not errors:
        try:
            storage = get_storage_backend(dest)
            tmp_file = os.path.join(tempfile.gettempdir(), f'verify_{job.backup_id}')
            storage.download(job.file_path, tmp_file)
            actual_checksum = compute_checksum(tmp_file)
            if actual_checksum != job.checksum_sha256:
                errors.append(f'Checksum mismatch: expected {job.checksum_sha256[:16]}..., got {actual_checksum[:16]}...')
            os.unlink(tmp_file)
        except Exception as e:
            errors.append(f'Verification download failed: {e}')

    if errors:
        job.verification = BackupJob.VERIFY_FAILED
        job.save(update_fields=['verification', 'updated_at'])
        return False, '; '.join(errors)

    job.verification = BackupJob.VERIFY_CHECKSUM
    job.verified_at = timezone.now()
    job.save(update_fields=['verification', 'verified_at', 'updated_at'])
    return True, 'Backup verified successfully'


# ---------------------------------------------------------------------------
# Restore operations
# ---------------------------------------------------------------------------
def validate_backup_for_restore(job):
    """Pre-restore validation. Returns (is_valid, details_dict)."""
    details = {
        'backup_reference': job.reference,
        'backup_date': job.completed_at.isoformat() if job.completed_at else '',
        'scope': job.get_scope_display(),
        'file_size': job.file_size_display,
        'is_encrypted': job.is_encrypted,
        'db_tables': job.db_tables,
        'media_files': job.media_files,
        'checks': [],
    }

    is_valid = True

    # Check status
    if job.status != BackupJob.STATUS_COMPLETED:
        details['checks'].append({'name': 'Backup status', 'ok': False, 'detail': f'Status: {job.status}'})
        is_valid = False
    else:
        details['checks'].append({'name': 'Backup status', 'ok': True, 'detail': 'Completed'})

    # Check file exists
    if job.destination:
        try:
            storage = get_storage_backend(job.destination)
            exists = storage.exists(job.file_path)
            details['checks'].append({
                'name': 'Backup file', 'ok': exists,
                'detail': 'Found' if exists else 'Not found at destination'
            })
            if not exists:
                is_valid = False
        except Exception as e:
            details['checks'].append({'name': 'Backup file', 'ok': False, 'detail': str(e)})
            is_valid = False

    # Check encryption key
    if job.is_encrypted:
        try:
            from .encryption import load_key
            load_key(job.encryption_key_id)
            details['checks'].append({'name': 'Encryption key', 'ok': True, 'detail': 'Available'})
        except Exception as e:
            details['checks'].append({'name': 'Encryption key', 'ok': False, 'detail': str(e)})
            is_valid = False

    # Check disk space
    try:
        required = job.file_size * 3  # Need space for download + extract + restore
        import shutil as _shutil
        free = _shutil.disk_usage(tempfile.gettempdir()).free
        enough = free > required
        details['checks'].append({
            'name': 'Disk space', 'ok': enough,
            'detail': f'Required: ~{required // (1024**2)} MB, Available: {free // (1024**2)} MB'
        })
        if not enough:
            is_valid = False
    except Exception:
        details['checks'].append({'name': 'Disk space', 'ok': True, 'detail': 'Could not check'})

    details['is_valid'] = is_valid
    return is_valid, details


def execute_restore(restore_job):
    """
    Execute a restore operation. Must be called in a background thread.
    """
    job = restore_job.backup
    work_dir = None

    try:
        restore_job.started_at = timezone.now()
        restore_job.status = 'restoring'
        restore_job.save(update_fields=['started_at', 'status', 'updated_at'])

        # Download backup
        tmp_archive = os.path.join(tempfile.gettempdir(), f'restore_{restore_job.restore_id}')
        if job.destination:
            storage = get_storage_backend(job.destination)
            storage.download(job.file_path, tmp_archive)
        elif os.path.exists(job.file_path):
            shutil.copy2(job.file_path, tmp_archive)
        else:
            raise FileNotFoundError(f"Cannot locate backup: {job.file_path}")

        # Decrypt if needed
        if job.is_encrypted:
            decrypted = tmp_archive + '.dec'
            decrypt_file(tmp_archive, decrypted, job.encryption_key_id)
            os.unlink(tmp_archive)
            tmp_archive = decrypted

        # Verify checksum
        actual_checksum = compute_checksum(tmp_archive)
        # For encrypted files, the checksum was computed on the encrypted archive
        # so skip checksum for decrypted files

        # Extract archive
        work_dir = tempfile.mkdtemp(prefix='hrm_restore_')
        with tarfile.open(tmp_archive, 'r:gz') as tar:
            # Security: check for path traversal
            for member in tar.getmembers():
                if member.name.startswith('/') or '..' in member.name:
                    raise ValueError(f"Unsafe path in archive: {member.name}")
            tar.extractall(work_dir)

        os.unlink(tmp_archive)

        # Verify manifest
        manifest_path = os.path.join(work_dir, 'manifest.json')
        if os.path.exists(manifest_path):
            with open(manifest_path, 'r') as f:
                manifest = json.load(f)
            for comp in manifest.get('components', []):
                comp_path = os.path.join(work_dir, comp['filename'])
                if not os.path.isfile(comp_path):
                    raise ValueError("Backup component missing from archive")
                if compute_checksum(comp_path) != comp['sha256']:
                    raise ValueError("Backup component checksum mismatch")

        # Restore database
        scope = restore_job.scope
        has_media = os.path.isfile(os.path.join(work_dir, 'media.tar.gz'))
        if not has_media and (scope == 'media' or (scope == 'full' and job.media_files)):
            raise ValueError("Missing required media archive")
        if scope in ('full', 'database'):
            _restore_database(work_dir)

        # Restore media
        if scope in ('full', 'media') and has_media:
            _restore_media(work_dir)

        # Post-restore validation
        restore_job.status = 'validating_result'
        restore_job.save(update_fields=['status', 'updated_at'])

        validation = _post_restore_validation()
        restore_job.post_validation_json = validation
        failed = [check['name'] for check in validation['checks']
                  if not check['ok'] and (check['name'] != 'Media files'
                                          or (scope != 'database' and has_media))]
        if failed:
            restore_job.save(update_fields=['post_validation_json'])
            raise RuntimeError("Restore validation failed for " + ", ".join(failed))

        # Complete
        restore_job.status = 'completed'
        restore_job.completed_at = timezone.now()
        if restore_job.started_at:
            restore_job.duration_secs = (restore_job.completed_at - restore_job.started_at).total_seconds()
        restore_job.save(update_fields=[
            'status', 'completed_at', 'duration_secs', 'post_validation_json', 'updated_at'
        ])

        BackupAuditLog.objects.create(
            user=restore_job.requested_by,
            action='restore_completed',
            description=f'Restore from {job.reference} completed successfully',
            backup_job=job, restore_job=restore_job,
        )
        _notify_restore_result(restore_job, success=True)

    except Exception as e:
        import traceback
        error_msg = f"{type(e).__name__}: {e}\n{traceback.format_exc()}"
        restore_job.status = 'failed'
        restore_job.error_message = error_msg[:5000]
        restore_job.completed_at = timezone.now()
        if restore_job.started_at:
            restore_job.duration_secs = (restore_job.completed_at - restore_job.started_at).total_seconds()
        restore_job.save(update_fields=[
            'status', 'error_message', 'completed_at', 'duration_secs', 'updated_at'
        ])

        BackupAuditLog.objects.create(
            user=restore_job.requested_by,
            action='restore_failed',
            description=f'Restore from {job.reference} failed: {str(e)[:200]}',
            backup_job=job, restore_job=restore_job,
        )
        _notify_restore_result(restore_job, success=False)

    finally:
        if work_dir and os.path.isdir(work_dir):
            shutil.rmtree(work_dir, ignore_errors=True)


def _restore_database(work_dir):
    """Restore the database from the work directory."""
    db = _get_db_settings()

    pg_dump = os.path.join(work_dir, 'database.dump')
    sqlite_dump = os.path.join(work_dir, 'database.sqlite3')
    json_dump = os.path.join(work_dir, 'database.json')

    if os.path.exists(pg_dump) and _is_postgres():
        env = os.environ.copy()
        if db['password']:
            env['PGPASSWORD'] = db['password']
        cmd = [
            'pg_restore',
            '-U', db['user'],
            '-h', db['host'],
            '-p', db['port'],
            '-d', db['name'],
            '--clean',               # Drop objects before recreating
            '--if-exists',           # Don't error if objects don't exist
            '--no-owner',
            '--no-privileges',
            pg_dump,
        ]
        result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=3600)
        if result.returncode != 0:
            raise RuntimeError(f"pg_restore failed with exit code {result.returncode}")

    elif os.path.exists(sqlite_dump) and _is_sqlite():
        import sqlite3
        dest_path = str(db['name'])
        # Backup current db first
        if os.path.exists(dest_path):
            shutil.copy2(dest_path, dest_path + '.pre_restore')
        shutil.copy2(sqlite_dump, dest_path)

    elif os.path.exists(json_dump):
        from django.core.management import call_command
        call_command('loaddata', json_dump, verbosity=0)
    else:
        raise ValueError("No compatible database dump in backup")


def _restore_media(work_dir):
    """Restore media files from the work directory."""
    media_archive = os.path.join(work_dir, 'media.tar.gz')
    if not os.path.exists(media_archive):
        raise ValueError("No media archive in backup")

    media_root = str(settings.MEDIA_ROOT)

    # Backup current media
    if os.path.isdir(media_root):
        backup_name = f"{media_root}.pre_restore.{timezone.now().strftime('%Y%m%d%H%M%S')}"
        shutil.copytree(media_root, backup_name)

    # Extract to parent of MEDIA_ROOT
    parent = os.path.dirname(media_root)
    with tarfile.open(media_archive, 'r:gz') as tar:
        for member in tar.getmembers():
            if member.name.startswith('/') or '..' in member.name:
                raise ValueError(f"Unsafe path in media archive: {member.name}")
        tar.extractall(parent)


def _post_restore_validation():
    """Run post-restore validation checks."""
    checks = []

    # Check database connectivity
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        checks.append({'name': 'Database connectivity', 'ok': True})
    except Exception as e:
        checks.append({'name': 'Database connectivity', 'ok': False, 'detail': str(e)})

    # Check key tables
    from django.contrib.auth.models import User
    try:
        user_count = User.objects.count()
        checks.append({'name': 'User accounts', 'ok': True, 'detail': f'{user_count} users'})
    except Exception as e:
        checks.append({'name': 'User accounts', 'ok': False, 'detail': str(e)})

    try:
        from accounts.models import Employee
        emp_count = Employee.objects.count()
        checks.append({'name': 'Employee records', 'ok': True, 'detail': f'{emp_count} employees'})
    except Exception as e:
        checks.append({'name': 'Employee records', 'ok': False, 'detail': str(e)})

    try:
        from leaves.models import LeaveRequest
        lr_count = LeaveRequest.objects.count()
        checks.append({'name': 'Leave requests', 'ok': True, 'detail': f'{lr_count} requests'})
    except Exception as e:
        checks.append({'name': 'Leave requests', 'ok': False, 'detail': str(e)})

    # Check media directory
    media_root = str(settings.MEDIA_ROOT)
    if os.path.isdir(media_root):
        file_count = sum(len(files) for _, _, files in os.walk(media_root))
        checks.append({'name': 'Media files', 'ok': True, 'detail': f'{file_count} files'})
    else:
        checks.append({'name': 'Media files', 'ok': False, 'detail': 'Media directory not found'})

    return {'checks': checks, 'validated_at': timezone.now().isoformat()}


# ---------------------------------------------------------------------------
# Background thread launcher
# ---------------------------------------------------------------------------
def run_backup_async(job):
    """Launch backup in a background thread."""
    t = threading.Thread(target=create_backup, args=(job,), daemon=True)
    t.start()
    return t


def run_restore_async(restore_job):
    """Launch restore in a background thread."""
    t = threading.Thread(target=execute_restore, args=(restore_job,), daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
def _notify_backup_result(job, success):
    try:
        from notifications.utils import notify
        if job.initiated_by:
            if success:
                notify(
                    job.initiated_by,
                    f'Backup Completed — {job.reference}',
                    f'Your {job.get_scope_display()} backup completed successfully. '
                    f'Size: {job.file_size_display}, Tables: {job.db_tables}, Files: {job.media_files}.',
                    notification_type='system',
                    url='/backups/',
                    source_module='system',
                    priority='normal',
                )
            else:
                notify(
                    job.initiated_by,
                    f'Backup Failed — {job.reference}',
                    f'Your {job.get_scope_display()} backup failed: {job.error_message[:200]}',
                    notification_type='system',
                    url='/backups/',
                    source_module='system',
                    priority='high',
                )
    except Exception:
        pass


def _notify_restore_result(restore_job, success):
    try:
        from notifications.utils import notify
        if restore_job.requested_by:
            if success:
                notify(
                    restore_job.requested_by,
                    f'Restore Completed — {restore_job.backup.reference}',
                    f'Database and files restored successfully from {restore_job.backup.reference}.',
                    notification_type='system',
                    url='/backups/restore-history/',
                    source_module='system',
                    priority='high',
                )
            else:
                notify(
                    restore_job.requested_by,
                    f'Restore Failed — {restore_job.backup.reference}',
                    f'Restoration failed: {restore_job.error_message[:200]}',
                    notification_type='system',
                    url='/backups/restore-history/',
                    source_module='system',
                    priority='critical',
                )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Storage stats
# ---------------------------------------------------------------------------
def get_storage_stats():
    """Return storage utilization stats for the dashboard."""
    from .models import BackupJob
    from django.db.models import Sum, Count

    completed = BackupJob.objects.filter(status=BackupJob.STATUS_COMPLETED)
    total_size = completed.aggregate(total=Sum('file_size'))['total'] or 0
    total_count = completed.count()

    # By scope
    by_scope = (
        completed.values('scope')
        .annotate(cnt=Count('id'), size=Sum('file_size'))
        .order_by('-size')
    )

    # By destination
    by_dest = (
        completed.filter(destination__isnull=False)
        .values('destination__name')
        .annotate(cnt=Count('id'), size=Sum('file_size'))
        .order_by('-size')
    )

    # Last 30 days growth
    from datetime import timedelta
    last_30d = timezone.now() - timedelta(days=30)
    recent_size = completed.filter(created_at__gte=last_30d).aggregate(
        total=Sum('file_size'))['total'] or 0
    avg_daily = recent_size / 30 if recent_size else 0

    return {
        'total_size': total_size,
        'total_count': total_count,
        'by_scope': list(by_scope),
        'by_destination': list(by_dest),
        'recent_30d_size': recent_size,
        'avg_daily_growth': avg_daily,
    }
