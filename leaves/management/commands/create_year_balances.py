"""
Management command: create_year_balances

Pre-creates LeaveBalance records for all active employees for a given year.
Uses seniority-based entitlements and records an accrual transaction in the ledger.

Usage:
    python manage.py create_year_balances              # next year
    python manage.py create_year_balances --year 2027
    python manage.py create_year_balances --dry-run
"""
from datetime import date

from django.core.management.base import BaseCommand

from accounts.models import Employee
from leaves.models import LeaveBalance, LeaveTransaction
from leaves.seniority import seniority_entitlement


class Command(BaseCommand):
    help = 'Create leave balance records for all active employees for a given year.'

    def add_arguments(self, parser):
        parser.add_argument('--year', type=int, default=date.today().year + 1,
                            help='Year to create balances for (default: next year)')
        parser.add_argument('--dry-run', action='store_true',
                            help='Show what would be created without saving')

    def handle(self, *args, **options):
        year = options['year']
        dry = options['dry_run']

        employees = Employee.objects.filter(is_active=True).select_related('user')
        created_count = 0
        exists_count = 0

        for emp in employees:
            entitlement = seniority_entitlement(emp, year)
            existing = LeaveBalance.objects.filter(employee=emp, year=year).first()

            if existing:
                exists_count += 1
                continue

            self.stdout.write(
                f"  {'[DRY]' if dry else 'CREATE'} "
                f"{emp.get_full_name()}: {entitlement} days for {year}"
            )

            if not dry:
                LeaveBalance.objects.create(
                    employee=emp,
                    year=year,
                    total_entitlement=entitlement,
                    carried_forward=0,
                )
                # Record accrual transaction
                LeaveTransaction.record(
                    employee=emp,
                    year=year,
                    txn_type=LeaveTransaction.TXN_ACCRUAL,
                    days=entitlement,
                    description=f'Annual accrual for {year} ({entitlement}d entitlement)',
                )
            created_count += 1

        action = 'Would create' if dry else 'Created'
        self.stdout.write(self.style.SUCCESS(
            f'{action} {created_count} balance(s) for {year}. '
            f'{exists_count} already existed.'
        ))
