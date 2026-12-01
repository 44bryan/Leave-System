"""
Management command: run_scheduled_backups
==========================================
Checks all enabled backup schedules and runs any that are due.
Should be called via cron every 15 minutes:
    */15 * * * * cd /var/www/hrm && venv/bin/python manage.py run_scheduled_backups
"""
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = 'Run any backup schedules that are due for execution.'

    def handle(self, *args, **options):
        from backups.models import BackupJob, BackupSchedule
        from backups.engine import create_backup, _generate_reference

        now = timezone.now()
        schedules = BackupSchedule.objects.filter(is_enabled=True)
        ran = 0

        for sched in schedules:
            # Compute next run if not set
            if not sched.next_run_at:
                sched.compute_next_run()
                continue

            if sched.next_run_at > now:
                continue

            # Check if already running
            running = BackupJob.objects.filter(
                schedule=sched,
                status__in=[
                    BackupJob.STATUS_REQUESTED, BackupJob.STATUS_PREPARING,
                    BackupJob.STATUS_EXPORTING, BackupJob.STATUS_COLLECTING,
                    BackupJob.STATUS_COMPRESSING, BackupJob.STATUS_ENCRYPTING,
                    BackupJob.STATUS_UPLOADING, BackupJob.STATUS_VERIFYING,
                ],
            ).exists()
            if running:
                self.stdout.write(f"Schedule '{sched.name}' already has a running job, skipping.")
                continue

            self.stdout.write(f"Running schedule: {sched.name} ({sched.get_frequency_display()})")

            ref = _generate_reference(sched.scope)
            job = BackupJob.objects.create(
                reference=ref,
                name=f'Scheduled: {sched.name}',
                scope=sched.scope,
                trigger=BackupJob.TRIGGER_SCHEDULED,
                schedule=sched,
                is_encrypted=sched.encrypt,
                destination=sched.destination,
                retention_policy=sched.retention_policy,
            )

            # Run synchronously in this management command
            create_backup(job)
            job.refresh_from_db()

            if job.status == BackupJob.STATUS_COMPLETED:
                sched.last_run_at = now
                sched.last_run_ok = True
                sched.consecutive_failures = 0
                self.stdout.write(self.style.SUCCESS(
                    f"  Completed: {job.file_size_display} in {job.duration_display}"
                ))
            else:
                sched.last_run_at = now
                sched.last_run_ok = False
                sched.consecutive_failures += 1
                self.stderr.write(self.style.ERROR(
                    f"  Failed: {job.error_message[:200]}"
                ))

            sched.compute_next_run()
            ran += 1

        # Run retention cleanup
        self._cleanup_expired()

        self.stdout.write(self.style.SUCCESS(f"Done. {ran} schedule(s) executed."))

    def _cleanup_expired(self):
        """Delete expired, non-protected backups."""
        from backups.models import BackupJob, BackupAuditLog
        from backups.storage import get_storage_backend

        now = timezone.now()
        expired = BackupJob.objects.filter(
            expires_at__lt=now,
            is_protected=False,
            status=BackupJob.STATUS_COMPLETED,
        )

        for job in expired:
            try:
                if job.destination and job.file_path:
                    storage = get_storage_backend(job.destination)
                    storage.delete(job.file_path)
                job.status = BackupJob.STATUS_CANCELLED
                job.save(update_fields=['status', 'updated_at'])
                BackupAuditLog.objects.create(
                    action='backup_deleted',
                    description=f'Expired backup {job.reference} deleted (retention policy)',
                    backup_job=job,
                )
                self.stdout.write(f"  Expired backup deleted: {job.reference}")
            except Exception as e:
                self.stderr.write(f"  Failed to delete expired backup {job.reference}: {e}")
