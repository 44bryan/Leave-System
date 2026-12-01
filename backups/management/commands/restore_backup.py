"""
Management command: restore_backup
===================================
CLI restore tool that works independently of the web interface.
Usage:
    python manage.py restore_backup MICEI-HRMS-FULL-20261201-020000
    python manage.py restore_backup MICEI-HRMS-FULL-20261201-020000 --scope database
    python manage.py restore_backup --latest
    python manage.py restore_backup --latest --scope database
"""
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = 'Restore the HRM system from a backup archive.'

    def add_arguments(self, parser):
        parser.add_argument(
            'reference', nargs='?', default='',
            help='Backup reference (e.g. MICEI-HRMS-FULL-20261201-020000)',
        )
        parser.add_argument(
            '--latest', action='store_true',
            help='Restore from the latest completed backup',
        )
        parser.add_argument(
            '--scope', type=str, default='full',
            choices=['full', 'database', 'media', 'config'],
            help='Restore scope (default: full)',
        )
        parser.add_argument(
            '--skip-pre-backup', action='store_true',
            help='Skip creating a pre-restore backup (dangerous)',
        )
        parser.add_argument(
            '--yes', action='store_true',
            help='Skip confirmation prompt',
        )

    def handle(self, *args, **options):
        from backups.models import BackupJob, RestoreJob
        from backups.engine import (
            validate_backup_for_restore, execute_restore,
            create_backup, _generate_reference,
        )

        # Find backup
        if options['latest']:
            job = BackupJob.objects.filter(
                status=BackupJob.STATUS_COMPLETED
            ).order_by('-completed_at').first()
            if not job:
                self.stderr.write(self.style.ERROR("No completed backups found"))
                return
        elif options['reference']:
            job = BackupJob.objects.filter(reference=options['reference']).first()
            if not job:
                self.stderr.write(self.style.ERROR(f"Backup '{options['reference']}' not found"))
                return
        else:
            self.stderr.write(self.style.ERROR("Specify a backup reference or use --latest"))
            return

        self.stdout.write(f"Backup: {job.reference}")
        self.stdout.write(f"  Created: {job.completed_at}")
        self.stdout.write(f"  Scope: {job.get_scope_display()}")
        self.stdout.write(f"  Size: {job.file_size_display}")
        self.stdout.write(f"  Encrypted: {job.is_encrypted}")
        self.stdout.write("")

        # Validate
        self.stdout.write("Validating backup...")
        is_valid, details = validate_backup_for_restore(job)
        for check in details.get('checks', []):
            status = self.style.SUCCESS('OK') if check['ok'] else self.style.ERROR('FAIL')
            self.stdout.write(f"  [{status}] {check['name']}: {check.get('detail', '')}")

        if not is_valid:
            self.stderr.write(self.style.ERROR("\nBackup validation failed. Aborting."))
            return

        # Confirmation
        if not options['yes']:
            self.stdout.write(self.style.WARNING(
                f"\nWARNING: This will restore the {options['scope']} from {job.reference}."
            ))
            self.stdout.write(self.style.WARNING(
                "Current data may be overwritten. This is a DESTRUCTIVE operation."
            ))
            answer = input("\nType 'RESTORE' to confirm: ")
            if answer != 'RESTORE':
                self.stdout.write("Aborted.")
                return

        # Pre-restore backup
        if not options['skip_pre_backup']:
            self.stdout.write("\nCreating pre-restore backup...")
            pre_ref = _generate_reference('full')
            pre_job = BackupJob.objects.create(
                reference=pre_ref,
                name=f'Pre-restore backup before restoring {job.reference}',
                scope=BackupJob.SCOPE_FULL,
                trigger=BackupJob.TRIGGER_PRE_RESTORE,
                is_encrypted=False,
            )
            create_backup(pre_job)
            pre_job.refresh_from_db()
            if pre_job.status != BackupJob.STATUS_COMPLETED:
                self.stderr.write(self.style.ERROR(
                    "Pre-restore backup failed! Use --skip-pre-backup to override (dangerous)."
                ))
                return
            self.stdout.write(self.style.SUCCESS(f"  Pre-restore backup: {pre_ref}"))

        # Execute restore
        restore_job = RestoreJob.objects.create(
            backup=job,
            scope=options['scope'],
            status=RestoreJob.STATUS_APPROVED,
            reason='CLI restore',
        )

        self.stdout.write(f"\nRestoring {options['scope']}...")
        execute_restore(restore_job)

        restore_job.refresh_from_db()
        if restore_job.status == 'completed':
            self.stdout.write(self.style.SUCCESS("\nRestore completed successfully!"))
            if restore_job.post_validation_json:
                for check in restore_job.post_validation_json.get('checks', []):
                    status = self.style.SUCCESS('OK') if check['ok'] else self.style.ERROR('FAIL')
                    self.stdout.write(f"  [{status}] {check['name']}: {check.get('detail', '')}")
        else:
            self.stderr.write(self.style.ERROR(f"\nRestore FAILED: {restore_job.error_message[:500]}"))
