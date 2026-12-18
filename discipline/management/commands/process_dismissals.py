"""
Management command: process_dismissals

Deactivates Django User accounts of dismissed employees past their 14-day
grace period. Also marks overdue corrective actions.

Usage:
    python manage.py process_dismissals
    python manage.py process_dismissals --dry-run
"""
from datetime import date, timedelta

from django.core.management.base import BaseCommand

from accounts.models import Employee
from discipline.models import CorrectiveAction


class Command(BaseCommand):
    help = 'Deactivate dismissed employee accounts past 14 days and mark overdue corrective actions.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true',
                            help='Show what would change without saving')

    def handle(self, *args, **options):
        dry = options['dry_run']
        today = date.today()

        # ── Deactivate dismissed employees ──
        cutoff = today - timedelta(days=14)
        pending = Employee.objects.filter(
            dismissal_date__lte=cutoff,
            user__is_active=True,
        ).select_related('user')

        deactivated = 0
        for emp in pending:
            self.stdout.write(
                f"  {'[DRY]' if dry else 'DEACTIVATE'} "
                f"{emp.get_full_name()} (dismissed {emp.dismissal_date})"
            )
            if not dry:
                emp.user.is_active = False
                emp.user.save(update_fields=['is_active'])
            deactivated += 1

        # ── Mark overdue corrective actions ──
        overdue_qs = CorrectiveAction.objects.filter(
            status__in=('pending', 'in_progress'),
            due_date__lt=today,
        )
        overdue_count = overdue_qs.count()
        if not dry:
            overdue_qs.update(status='overdue')

        action = 'Would process' if dry else 'Processed'
        self.stdout.write(self.style.SUCCESS(
            f'{action}: {deactivated} dismissal(s) deactivated, '
            f'{overdue_count} corrective action(s) marked overdue.'
        ))
