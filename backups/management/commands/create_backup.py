"""
Management command: create_backup
=================================
CLI backup tool that works independently of the web interface.
Usage:
    python manage.py create_backup                    # Full system backup
    python manage.py create_backup --scope database   # Database only
    python manage.py create_backup --scope media      # Media only
    python manage.py create_backup --no-encrypt       # Skip encryption
    python manage.py create_backup --name "Pre-deploy backup"
"""
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = 'Create a backup of the HRM system (database, media, config).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--scope', type=str, default='full',
            choices=['full', 'database', 'media', 'config'],
            help='Backup scope (default: full)',
        )
        parser.add_argument(
            '--name', type=str, default='',
            help='Optional backup name/description',
        )
        parser.add_argument(
            '--trigger', type=str, default='manual',
            choices=['manual', 'scheduled', 'pre_update', 'pre_restore', 'emergency'],
            help='Trigger source (default: manual)',
        )
        parser.add_argument(
            '--no-encrypt', action='store_true',
            help='Skip encryption (not recommended for production)',
        )
        parser.add_argument(
            '--destination', type=str, default='',
            help='Destination name (uses default if not specified)',
        )

    def handle(self, *args, **options):
        from backups.models import BackupJob, BackupDestination
        from backups.engine import create_backup, _generate_reference

        scope = options['scope']
        encrypt = not options['no_encrypt']

        # Find destination
        dest = None
        if options['destination']:
            dest = BackupDestination.objects.filter(
                name__iexact=options['destination'], is_active=True
            ).first()
            if not dest:
                self.stderr.write(self.style.ERROR(f"Destination '{options['destination']}' not found"))
                return
        else:
            dest = BackupDestination.objects.filter(is_default=True, is_active=True).first()
            if not dest:
                dest = BackupDestination.objects.filter(is_active=True).first()

        # Create job
        ref = _generate_reference(scope)
        job = BackupJob.objects.create(
            reference=ref,
            name=options['name'] or f'CLI {scope} backup',
            scope=scope,
            trigger=options['trigger'],
            is_encrypted=encrypt,
            destination=dest,
        )

        self.stdout.write(f"Starting backup: {ref}")
        self.stdout.write(f"  Scope: {scope}")
        self.stdout.write(f"  Encrypted: {encrypt}")
        self.stdout.write(f"  Destination: {dest or 'local fallback'}")
        self.stdout.write("")

        # Run synchronously (we're in a management command)
        create_backup(job)

        # Reload
        job.refresh_from_db()

        if job.status == BackupJob.STATUS_COMPLETED:
            self.stdout.write(self.style.SUCCESS(f"\nBackup completed successfully!"))
            self.stdout.write(f"  Reference: {job.reference}")
            self.stdout.write(f"  Size: {job.file_size_display}")
            self.stdout.write(f"  Duration: {job.duration_display}")
            self.stdout.write(f"  Tables: {job.db_tables}")
            self.stdout.write(f"  Media files: {job.media_files}")
            self.stdout.write(f"  Checksum: {job.checksum_sha256[:32]}...")
            self.stdout.write(f"  File: {job.file_path}")
        else:
            self.stderr.write(self.style.ERROR(f"\nBackup FAILED!"))
            self.stderr.write(f"  Error: {job.error_message[:500]}")
