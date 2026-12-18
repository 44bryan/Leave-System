from django.core.management.base import BaseCommand
from datetime import date
from leaves.models import LeaveBalance, LeaveTransaction
from leaves.seniority import seniority_entitlement


class Command(BaseCommand):
    help = 'Carry forward unused deductible leave to the next year and record transactions.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--from-year',
            type=int,
            default=date.today().year - 1,
            help='Source year to carry forward from (default: last year)',
        )

    def handle(self, *args, **options):
        from_year = options['from_year']
        to_year = from_year + 1

        balances = LeaveBalance.objects.filter(year=from_year).select_related('employee')
        if not balances.exists():
            self.stdout.write(self.style.WARNING(
                f'No leave balances found for {from_year}. Nothing to carry forward.'
            ))
            return

        count = 0
        total_days = 0
        for bal in balances:
            carry = bal.remaining_days
            entitlement = seniority_entitlement(bal.employee, to_year)
            next_bal, created = LeaveBalance.objects.get_or_create(
                employee=bal.employee,
                year=to_year,
                defaults={
                    'total_entitlement': entitlement,
                    'carried_forward': carry,
                },
            )
            if not created:
                next_bal.carried_forward = carry
                next_bal.total_entitlement = entitlement
                next_bal.save()

            # Record ledger transactions for the new year
            # 1) Annual accrual
            existing_accrual = LeaveTransaction.objects.filter(
                employee=bal.employee, year=to_year, txn_type=LeaveTransaction.TXN_ACCRUAL,
            ).exists()
            if not existing_accrual:
                LeaveTransaction.record(
                    employee=bal.employee,
                    year=to_year,
                    txn_type=LeaveTransaction.TXN_ACCRUAL,
                    days=entitlement,
                    description=f'Annual accrual for {to_year} ({entitlement}d entitlement)',
                )
            # 2) Carry forward (if any)
            if carry != 0:
                existing_carry = LeaveTransaction.objects.filter(
                    employee=bal.employee, year=to_year, txn_type=LeaveTransaction.TXN_CARRY_FORWARD,
                ).exists()
                if not existing_carry:
                    LeaveTransaction.record(
                        employee=bal.employee,
                        year=to_year,
                        txn_type=LeaveTransaction.TXN_CARRY_FORWARD,
                        days=carry,
                        description=f'Carry forward from {from_year} ({carry}d)',
                    )

            total_days += carry
            count += 1

        self.stdout.write(self.style.SUCCESS(
            f'Carry-forward complete: {count} employees, '
            f'{total_days} days carried from {from_year} → {to_year}.'
        ))
