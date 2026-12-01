"""
Management command: verify_backup
==================================
Verify backup integrity by checking checksums and file availability.
Usage:
    python manage.py verify_backup MICEI-HRMS-FULL-20261201-020000
    python manage.py verify_backup --all        # Verify all completed backups
    python manage.py verify_backup --latest     # Verify the latest backup
"""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Verify the integrity of backup archives.'

    def add_arguments(self, parser):
        parser.add_argument(
            'reference', nargs='?', default='',
            help='Backup reference to verify',
        )
        parser.add_argument(
            '--all', action='store_true',
            help='Verify all completed backups',
        )
        parser.add_argument(
            '--latest', action='store_true',
            help='Verify the latest completed backup',
        )

    def handle(self, *args, **options):
        from backups.models import BackupJob
        from backups.engine import verify_backup

        if options['all']:
            jobs = BackupJob.objects.filter(status=BackupJob.STATUS_COMPLETED)
        elif options['latest']:
            job = BackupJob.objects.filter(
                status=BackupJob.STATUS_COMPLETED
            ).order_by('-completed_at').first()
            jobs = [job] if job else []
        elif options['reference']:
            job = BackupJob.objects.filter(reference=options['reference']).first()
            if not job:
                self.stderr.write(self.style.ERROR(f"Backup '{options['reference']}' not found"))
                return
            jobs = [job]
        else:
            self.stderr.write(self.style.ERROR("Specify a reference, --latest, or --all"))
            return

        ok_count = 0
        fail_count = 0
        for job in jobs:
            self.stdout.write(f"Verifying {job.reference}...")
            success, message = verify_backup(job)
            if success:
                self.stdout.write(self.style.SUCCESS(f"  OK: {message}"))
                ok_count += 1
            else:
                self.stderr.write(self.style.ERROR(f"  FAILED: {message}"))
                fail_count += 1

        self.stdout.write(f"\nResults: {ok_count} passed, {fail_count} failed")
