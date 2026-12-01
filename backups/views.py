"""
Backup & Disaster Recovery — Views
====================================
All views require superuser or HR role access.
"""
import os
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, FileResponse, Http404
from django.utils import timezone
from django.db.models import Sum, Count, Q

from .models import (
    BackupJob, BackupSchedule, BackupDestination,
    RetentionPolicy, RestoreJob, BackupAuditLog, EncryptionKeyRef,
)


def _require_backup_admin(request):
    """Check if user has backup admin privileges."""
    if request.user.is_superuser:
        return True
    emp = getattr(request.user, 'employee', None)
    return emp and emp.is_hr()


def _deny(request):
    messages.error(request, "Access denied. Backup management requires administrator privileges.")
    return redirect('dashboard:home')


def _audit(user, action, description, backup_job=None, restore_job=None, request=None):
    ip = None
    if request:
        ip = request.META.get('HTTP_X_FORWARDED_FOR', request.META.get('REMOTE_ADDR', ''))
        if ip and ',' in ip:
            ip = ip.split(',')[0].strip()
    BackupAuditLog.objects.create(
        user=user, action=action, description=description,
        backup_job=backup_job, restore_job=restore_job,
        ip_address=ip or None,
    )


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@login_required
def dashboard(request):
    if not _require_backup_admin(request):
        return _deny(request)

    from .engine import get_storage_stats

    now = timezone.now()
    recent_jobs = BackupJob.objects.all()[:10]
    running_jobs = BackupJob.objects.filter(
        status__in=[
            BackupJob.STATUS_REQUESTED, BackupJob.STATUS_PREPARING,
            BackupJob.STATUS_EXPORTING, BackupJob.STATUS_COLLECTING,
            BackupJob.STATUS_COMPRESSING, BackupJob.STATUS_ENCRYPTING,
            BackupJob.STATUS_UPLOADING, BackupJob.STATUS_VERIFYING,
        ]
    )

    # Stats
    completed = BackupJob.objects.filter(status=BackupJob.STATUS_COMPLETED)
    failed_7d = BackupJob.objects.filter(
        status=BackupJob.STATUS_FAILED,
        created_at__gte=now - timezone.timedelta(days=7),
    ).count()

    last_full = completed.filter(scope=BackupJob.SCOPE_FULL).order_by('-completed_at').first()
    last_db = completed.filter(
        scope__in=[BackupJob.SCOPE_FULL, BackupJob.SCOPE_DB]
    ).order_by('-completed_at').first()
    last_verified = completed.filter(
        verification__in=[BackupJob.VERIFY_CHECKSUM, BackupJob.VERIFY_TESTED]
    ).order_by('-verified_at').first()

    # Storage stats
    storage_stats = get_storage_stats()

    # Destinations health
    destinations = BackupDestination.objects.filter(is_active=True)

    # Schedules
    schedules = BackupSchedule.objects.filter(is_enabled=True)
    next_scheduled = schedules.filter(next_run_at__isnull=False).order_by('next_run_at').first()

    # DR readiness indicators
    dr_checks = []
    dr_checks.append({
        'name': 'Last full backup',
        'ok': last_full and (now - last_full.completed_at).days < 2,
        'detail': last_full.completed_at.strftime('%d %b %Y %H:%M') if last_full else 'Never',
        'icon': 'bi-database-fill-check',
    })
    dr_checks.append({
        'name': 'Last database backup',
        'ok': last_db and (now - last_db.completed_at).days < 1,
        'detail': last_db.completed_at.strftime('%d %b %Y %H:%M') if last_db else 'Never',
        'icon': 'bi-hdd-stack-fill',
    })
    dr_checks.append({
        'name': 'Backup verification',
        'ok': last_verified and (now - last_verified.verified_at).days < 7,
        'detail': last_verified.verified_at.strftime('%d %b %Y') if last_verified else 'Never',
        'icon': 'bi-shield-fill-check',
    })
    dr_checks.append({
        'name': 'Active schedules',
        'ok': schedules.exists(),
        'detail': f'{schedules.count()} schedule(s)',
        'icon': 'bi-clock-history',
    })
    dr_checks.append({
        'name': 'Storage destinations',
        'ok': destinations.exists(),
        'detail': f'{destinations.count()} destination(s)',
        'icon': 'bi-cloud-arrow-up-fill',
    })
    dr_checks.append({
        'name': 'Encryption keys',
        'ok': EncryptionKeyRef.objects.filter(is_active=True).exists(),
        'detail': f'{EncryptionKeyRef.objects.filter(is_active=True).count()} active key(s)',
        'icon': 'bi-key-fill',
    })
    dr_checks.append({
        'name': 'Recent failures (7d)',
        'ok': failed_7d == 0,
        'detail': f'{failed_7d} failure(s)',
        'icon': 'bi-exclamation-triangle-fill',
    })

    dr_score = sum(1 for c in dr_checks if c['ok'])
    dr_total = len(dr_checks)

    return render(request, 'backups/dashboard.html', {
        'recent_jobs': recent_jobs,
        'running_jobs': running_jobs,
        'last_full': last_full,
        'last_db': last_db,
        'last_verified': last_verified,
        'failed_7d': failed_7d,
        'storage_stats': storage_stats,
        'destinations': destinations,
        'schedules': schedules,
        'next_scheduled': next_scheduled,
        'dr_checks': dr_checks,
        'dr_score': dr_score,
        'dr_total': dr_total,
        'total_backups': completed.count(),
    })


# ---------------------------------------------------------------------------
# Create Backup
# ---------------------------------------------------------------------------
@login_required
def create_backup(request):
    if not _require_backup_admin(request):
        return _deny(request)

    if request.method == 'POST':
        from .engine import run_backup_async, _generate_reference

        scope = request.POST.get('scope', 'full')
        name = request.POST.get('name', '').strip()
        encrypt = request.POST.get('encrypt') != '0'
        dest_id = request.POST.get('destination', '')

        dest = None
        if dest_id:
            dest = BackupDestination.objects.filter(pk=dest_id, is_active=True).first()

        ref = _generate_reference(scope)
        job = BackupJob.objects.create(
            reference=ref,
            name=name or f'Manual {scope} backup',
            scope=scope,
            trigger=BackupJob.TRIGGER_MANUAL,
            initiated_by=request.user,
            is_encrypted=encrypt,
            destination=dest,
        )

        _audit(request.user, 'backup_created',
               f'Backup {ref} created ({scope}, encrypt={encrypt})',
               backup_job=job, request=request)

        run_backup_async(job)
        messages.success(request, f"Backup {ref} started. You'll be notified when it completes.")
        return redirect('backups:job_detail', backup_id=job.backup_id)

    destinations = BackupDestination.objects.filter(is_active=True)
    return render(request, 'backups/create_backup.html', {
        'destinations': destinations,
    })


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------
@login_required
def catalogue(request):
    if not _require_backup_admin(request):
        return _deny(request)

    qs = BackupJob.objects.all()

    # Filters
    scope = request.GET.get('scope', '')
    if scope:
        qs = qs.filter(scope=scope)
    status = request.GET.get('status', '')
    if status:
        qs = qs.filter(status=status)
    search = request.GET.get('q', '').strip()
    if search:
        qs = qs.filter(Q(reference__icontains=search) | Q(name__icontains=search))

    # Counts
    total = qs.count()
    total_size = qs.filter(status=BackupJob.STATUS_COMPLETED).aggregate(s=Sum('file_size'))['s'] or 0

    return render(request, 'backups/catalogue.html', {
        'backups': qs[:100],
        'total': total,
        'total_size': total_size,
        'current_scope': scope,
        'current_status': status,
        'search_query': search,
    })


# ---------------------------------------------------------------------------
# Job Detail
# ---------------------------------------------------------------------------
@login_required
def job_detail(request, backup_id):
    if not _require_backup_admin(request):
        return _deny(request)

    job = get_object_or_404(BackupJob, backup_id=backup_id)
    audit_logs = BackupAuditLog.objects.filter(backup_job=job)[:20]
    return render(request, 'backups/job_detail.html', {
        'job': job,
        'audit_logs': audit_logs,
    })


@login_required
def job_status_api(request, backup_id):
    """AJAX endpoint for polling job status."""
    if not _require_backup_admin(request):
        return JsonResponse({'error': 'denied'}, status=403)

    job = get_object_or_404(BackupJob, backup_id=backup_id)
    return JsonResponse({
        'status': job.status,
        'status_display': job.get_status_display(),
        'is_running': job.is_running,
        'file_size': job.file_size_display,
        'duration': job.duration_display,
        'error': job.error_message[:200] if job.error_message else '',
    })


# ---------------------------------------------------------------------------
# Verify
# ---------------------------------------------------------------------------
@login_required
def verify_job(request, backup_id):
    if not _require_backup_admin(request):
        return _deny(request)

    job = get_object_or_404(BackupJob, backup_id=backup_id)
    if request.method == 'POST':
        from .engine import verify_backup
        success, message = verify_backup(job)
        _audit(request.user, 'backup_verified',
               f'Verification of {job.reference}: {"OK" if success else "FAILED"} — {message}',
               backup_job=job, request=request)
        if success:
            messages.success(request, f"Backup verified: {message}")
        else:
            messages.error(request, f"Verification failed: {message}")
    return redirect('backups:job_detail', backup_id=backup_id)


# ---------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------
@login_required
def download_backup(request, backup_id):
    if not request.user.is_superuser:
        messages.error(request, "Only superusers can download backup archives.")
        return redirect('backups:dashboard')

    job = get_object_or_404(BackupJob, backup_id=backup_id, status=BackupJob.STATUS_COMPLETED)

    _audit(request.user, 'backup_downloaded',
           f'Backup {job.reference} downloaded',
           backup_job=job, request=request)

    # For local storage, serve directly
    if job.destination and job.destination.dest_type == BackupDestination.TYPE_LOCAL:
        file_path = os.path.join(job.destination.local_path, job.file_path)
        if os.path.exists(file_path):
            return FileResponse(
                open(file_path, 'rb'),
                as_attachment=True,
                filename=job.file_path,
            )

    # For non-local or fallback
    if os.path.exists(job.file_path):
        return FileResponse(
            open(job.file_path, 'rb'),
            as_attachment=True,
            filename=os.path.basename(job.file_path),
        )

    messages.error(request, "Backup file not accessible for direct download. Use CLI tools.")
    return redirect('backups:job_detail', backup_id=backup_id)


# ---------------------------------------------------------------------------
# Delete
# ---------------------------------------------------------------------------
@login_required
def delete_backup(request, backup_id):
    if not request.user.is_superuser:
        messages.error(request, "Only superusers can delete backups.")
        return redirect('backups:dashboard')

    job = get_object_or_404(BackupJob, backup_id=backup_id)

    if job.is_protected:
        messages.error(request, "This backup is protected and cannot be deleted.")
        return redirect('backups:job_detail', backup_id=backup_id)

    if request.method == 'POST':
        from .storage import get_storage_backend
        try:
            if job.destination and job.file_path:
                storage = get_storage_backend(job.destination)
                storage.delete(job.file_path)
        except Exception:
            pass

        _audit(request.user, 'backup_deleted',
               f'Backup {job.reference} deleted',
               request=request)

        ref = job.reference
        job.delete()
        messages.success(request, f"Backup {ref} deleted.")
        return redirect('backups:catalogue')

    return redirect('backups:job_detail', backup_id=backup_id)


# ---------------------------------------------------------------------------
# Schedules
# ---------------------------------------------------------------------------
@login_required
def schedules(request):
    if not _require_backup_admin(request):
        return _deny(request)

    all_schedules = BackupSchedule.objects.all()
    return render(request, 'backups/schedules.html', {
        'schedules': all_schedules,
    })


@login_required
def schedule_create(request):
    if not _require_backup_admin(request):
        return _deny(request)

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        scope = request.POST.get('scope', 'full')
        frequency = request.POST.get('frequency', 'daily')
        time_utc = request.POST.get('time_utc', '02:00')
        encrypt = request.POST.get('encrypt') != '0'
        dest_id = request.POST.get('destination', '')

        if not name:
            messages.error(request, "Schedule name is required.")
            return redirect('backups:schedules')

        dest = None
        if dest_id:
            dest = BackupDestination.objects.filter(pk=dest_id).first()

        sched = BackupSchedule.objects.create(
            name=name, scope=scope, frequency=frequency,
            time_utc=time_utc, encrypt=encrypt,
            destination=dest, created_by=request.user,
        )
        sched.compute_next_run()

        _audit(request.user, 'schedule_changed',
               f'Schedule "{name}" created ({frequency} {scope})',
               request=request)

        messages.success(request, f"Schedule '{name}' created.")
        return redirect('backups:schedules')

    destinations = BackupDestination.objects.filter(is_active=True)
    return render(request, 'backups/schedule_create.html', {
        'destinations': destinations,
    })


@login_required
def schedule_toggle(request, pk):
    if not _require_backup_admin(request):
        return _deny(request)
    sched = get_object_or_404(BackupSchedule, pk=pk)
    if request.method == 'POST':
        sched.is_enabled = not sched.is_enabled
        sched.save(update_fields=['is_enabled', 'updated_at'])
        if sched.is_enabled:
            sched.compute_next_run()
        status = 'enabled' if sched.is_enabled else 'disabled'
        messages.success(request, f"Schedule '{sched.name}' {status}.")
    return redirect('backups:schedules')


@login_required
def schedule_run_now(request, pk):
    if not _require_backup_admin(request):
        return _deny(request)
    sched = get_object_or_404(BackupSchedule, pk=pk)
    if request.method == 'POST':
        from .engine import run_backup_async, _generate_reference
        ref = _generate_reference(sched.scope)
        job = BackupJob.objects.create(
            reference=ref,
            name=f'Manual run: {sched.name}',
            scope=sched.scope,
            trigger=BackupJob.TRIGGER_SCHEDULED,
            schedule=sched,
            initiated_by=request.user,
            is_encrypted=sched.encrypt,
            destination=sched.destination,
        )
        run_backup_async(job)
        messages.success(request, f"Schedule '{sched.name}' triggered. Backup {ref} started.")
        return redirect('backups:job_detail', backup_id=job.backup_id)
    return redirect('backups:schedules')


@login_required
def schedule_delete(request, pk):
    if not _require_backup_admin(request):
        return _deny(request)
    sched = get_object_or_404(BackupSchedule, pk=pk)
    if request.method == 'POST':
        name = sched.name
        sched.delete()
        messages.success(request, f"Schedule '{name}' deleted.")
    return redirect('backups:schedules')


# ---------------------------------------------------------------------------
# Storage Destinations
# ---------------------------------------------------------------------------
@login_required
def destinations(request):
    if not _require_backup_admin(request):
        return _deny(request)

    all_dests = BackupDestination.objects.all()
    return render(request, 'backups/destinations.html', {
        'destinations': all_dests,
    })


@login_required
def destination_create(request):
    if not _require_backup_admin(request):
        return _deny(request)

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        dest_type = request.POST.get('dest_type', 'local')
        is_default = request.POST.get('is_default') == '1'

        if not name:
            messages.error(request, "Destination name is required.")
            return redirect('backups:destinations')

        dest = BackupDestination(name=name, dest_type=dest_type, is_default=is_default)

        if dest_type == 'local':
            dest.local_path = request.POST.get('local_path', '/var/backups/hrm').strip()
        elif dest_type == 'sftp':
            dest.sftp_host = request.POST.get('sftp_host', '').strip()
            dest.sftp_port = int(request.POST.get('sftp_port', '22') or '22')
            dest.sftp_username = request.POST.get('sftp_username', '').strip()
            dest.sftp_password = request.POST.get('sftp_password', '').strip()
            dest.sftp_key_path = request.POST.get('sftp_key_path', '').strip()
            dest.sftp_path = request.POST.get('sftp_path', '/backups/hrm').strip()
        elif dest_type == 's3':
            dest.s3_endpoint = request.POST.get('s3_endpoint', '').strip()
            dest.s3_bucket = request.POST.get('s3_bucket', '').strip()
            dest.s3_access_key = request.POST.get('s3_access_key', '').strip()
            dest.s3_secret_key = request.POST.get('s3_secret_key', '').strip()
            dest.s3_region = request.POST.get('s3_region', '').strip()
            dest.s3_prefix = request.POST.get('s3_prefix', 'hrm-backups/').strip()

        dest.save()

        if is_default:
            BackupDestination.objects.exclude(pk=dest.pk).update(is_default=False)

        _audit(request.user, 'destination_changed',
               f'Destination "{name}" created ({dest_type})',
               request=request)

        messages.success(request, f"Destination '{name}' created.")
        return redirect('backups:destinations')

    return render(request, 'backups/destination_create.html')


@login_required
def destination_test(request, pk):
    if not _require_backup_admin(request):
        return _deny(request)
    dest = get_object_or_404(BackupDestination, pk=pk)
    if request.method == 'POST':
        from .storage import get_storage_backend
        try:
            storage = get_storage_backend(dest)
            ok, msg = storage.test_connection()
            dest.last_tested_at = timezone.now()
            dest.last_test_ok = ok
            dest.last_test_error = '' if ok else msg
            dest.save(update_fields=['last_tested_at', 'last_test_ok', 'last_test_error', 'updated_at'])
            if ok:
                messages.success(request, f"Connection test passed: {msg}")
            else:
                messages.error(request, f"Connection test failed: {msg}")
        except Exception as e:
            dest.last_tested_at = timezone.now()
            dest.last_test_ok = False
            dest.last_test_error = str(e)
            dest.save(update_fields=['last_tested_at', 'last_test_ok', 'last_test_error', 'updated_at'])
            messages.error(request, f"Test error: {e}")
    return redirect('backups:destinations')


@login_required
def destination_delete(request, pk):
    if not request.user.is_superuser:
        return _deny(request)
    dest = get_object_or_404(BackupDestination, pk=pk)
    if request.method == 'POST':
        name = dest.name
        dest.delete()
        messages.success(request, f"Destination '{name}' deleted.")
    return redirect('backups:destinations')


# ---------------------------------------------------------------------------
# Restore Centre
# ---------------------------------------------------------------------------
@login_required
def restore_centre(request):
    if not _require_backup_admin(request):
        return _deny(request)

    completed = BackupJob.objects.filter(status=BackupJob.STATUS_COMPLETED).order_by('-completed_at')[:50]
    return render(request, 'backups/restore_centre.html', {
        'backups': completed,
    })


@login_required
def restore_wizard(request, backup_id):
    if not request.user.is_superuser:
        messages.error(request, "Only superusers can perform restoration.")
        return redirect('backups:restore')

    job = get_object_or_404(BackupJob, backup_id=backup_id, status=BackupJob.STATUS_COMPLETED)

    from .engine import validate_backup_for_restore

    is_valid, details = validate_backup_for_restore(job)

    if request.method == 'POST':
        if not is_valid:
            messages.error(request, "Backup validation failed. Cannot restore.")
            return redirect('backups:restore_wizard', backup_id=backup_id)

        scope = request.POST.get('scope', 'full')
        reason = request.POST.get('reason', '').strip()
        confirm = request.POST.get('confirm', '')

        if confirm != 'RESTORE':
            messages.error(request, "You must type RESTORE to confirm.")
            return redirect('backups:restore_wizard', backup_id=backup_id)

        # Create pre-restore backup
        from .engine import create_backup as _create_backup, _generate_reference, run_restore_async
        pre_ref = _generate_reference('full')
        pre_job = BackupJob.objects.create(
            reference=pre_ref,
            name=f'Pre-restore safety backup',
            scope=BackupJob.SCOPE_FULL,
            trigger=BackupJob.TRIGGER_PRE_RESTORE,
            initiated_by=request.user,
            is_encrypted=False,
        )
        _create_backup(pre_job)
        pre_job.refresh_from_db()

        if pre_job.status != BackupJob.STATUS_COMPLETED:
            messages.error(request, "Pre-restore backup failed. Restoration aborted for safety.")
            return redirect('backups:restore_wizard', backup_id=backup_id)

        # Create restore job
        restore_job = RestoreJob.objects.create(
            backup=job,
            scope=scope,
            status=RestoreJob.STATUS_APPROVED,
            requested_by=request.user,
            approved_by=request.user,
            reason=reason,
            pre_restore_backup=pre_job,
            validation_json=details,
        )

        _audit(request.user, 'restore_started',
               f'Restore from {job.reference} ({scope}) started',
               backup_job=job, restore_job=restore_job, request=request)

        run_restore_async(restore_job)
        messages.success(request, f"Restoration from {job.reference} started.")
        return redirect('backups:restore_history')

    return render(request, 'backups/restore_wizard.html', {
        'job': job,
        'validation': details,
        'is_valid': is_valid,
    })


@login_required
def restore_history(request):
    if not _require_backup_admin(request):
        return _deny(request)

    restores = RestoreJob.objects.all()[:50]
    return render(request, 'backups/restore_history.html', {
        'restores': restores,
    })


# ---------------------------------------------------------------------------
# Retention
# ---------------------------------------------------------------------------
@login_required
def retention(request):
    if not _require_backup_admin(request):
        return _deny(request)

    policies = RetentionPolicy.objects.all()
    return render(request, 'backups/retention.html', {
        'policies': policies,
    })


@login_required
def retention_create(request):
    if not _require_backup_admin(request):
        return _deny(request)

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        if not name:
            messages.error(request, "Policy name is required.")
            return redirect('backups:retention')

        policy = RetentionPolicy.objects.create(
            name=name,
            keep_daily_days=int(request.POST.get('keep_daily_days', '30') or '30'),
            keep_weekly_weeks=int(request.POST.get('keep_weekly_weeks', '12') or '12'),
            keep_monthly_months=int(request.POST.get('keep_monthly_months', '12') or '12'),
            keep_yearly_years=int(request.POST.get('keep_yearly_years', '5') or '5'),
            is_default=request.POST.get('is_default') == '1',
        )
        if policy.is_default:
            RetentionPolicy.objects.exclude(pk=policy.pk).update(is_default=False)

        _audit(request.user, 'retention_changed',
               f'Retention policy "{name}" created',
               request=request)

        messages.success(request, f"Policy '{name}' created.")
        return redirect('backups:retention')

    return redirect('backups:retention')


# ---------------------------------------------------------------------------
# Audit Log
# ---------------------------------------------------------------------------
@login_required
def audit_log(request):
    if not _require_backup_admin(request):
        return _deny(request)

    logs = BackupAuditLog.objects.all()[:200]
    return render(request, 'backups/audit_log.html', {
        'logs': logs,
    })


# ---------------------------------------------------------------------------
# Disaster Recovery Centre
# ---------------------------------------------------------------------------
@login_required
def disaster_recovery(request):
    if not _require_backup_admin(request):
        return _deny(request)

    now = timezone.now()
    completed = BackupJob.objects.filter(status=BackupJob.STATUS_COMPLETED)

    last_full = completed.filter(scope=BackupJob.SCOPE_FULL).order_by('-completed_at').first()
    last_db = completed.filter(
        scope__in=[BackupJob.SCOPE_FULL, BackupJob.SCOPE_DB]
    ).order_by('-completed_at').first()
    last_media = completed.filter(
        scope__in=[BackupJob.SCOPE_FULL, BackupJob.SCOPE_MEDIA]
    ).order_by('-completed_at').first()
    last_verified = completed.filter(
        verification__in=[BackupJob.VERIFY_CHECKSUM, BackupJob.VERIFY_TESTED]
    ).order_by('-verified_at').first()
    last_restore_test = RestoreJob.objects.filter(status='completed').order_by('-completed_at').first()

    # RPO calculation (data loss window)
    if last_db:
        rpo_hours = (now - last_db.completed_at).total_seconds() / 3600
    else:
        rpo_hours = None

    # Off-site backup check
    offsite_dests = BackupDestination.objects.filter(
        is_active=True, dest_type__in=['sftp', 's3']
    )
    last_offsite = completed.filter(destination__in=offsite_dests).order_by('-completed_at').first()

    return render(request, 'backups/disaster_recovery.html', {
        'last_full': last_full,
        'last_db': last_db,
        'last_media': last_media,
        'last_verified': last_verified,
        'last_restore_test': last_restore_test,
        'last_offsite': last_offsite,
        'rpo_hours': rpo_hours,
        'offsite_dests': offsite_dests,
    })
