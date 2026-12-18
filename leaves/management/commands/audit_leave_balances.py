import json

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Exists, F, OuterRef, Q, Sum

from leaves.models import LeaveBalance, LeaveRequest


class Command(BaseCommand):
    help = "Read-only aggregate leave reconciliation by start year. Outputs no employee identifiers."

    def add_arguments(self, parser):
        parser.add_argument('--year', required=True, type=int)

    def handle(self, *args, **options):
        year = options['year']
        if not 1 <= year <= 9998:
            raise CommandError('Specify a valid calendar year.')
        requests = LeaveRequest.objects.filter(start_date__year=year)
        balances = LeaveBalance.objects.filter(year=year)
        deductible = requests.filter(status='approved', leave_type__is_deductible=True)
        active = LeaveRequest.objects.filter(status__in=LeaveRequest.ACTIVE_STATUSES)
        conflicts = active.filter(
            employee_id=OuterRef('employee_id'), start_date__lte=OuterRef('end_date'),
            end_date__gte=OuterRef('start_date'),
        ).exclude(pk=OuterRef('pk'))
        used = deductible.aggregate(days=Sum('total_days'))['days'] or 0
        available = balances.aggregate(days=Sum(F('total_entitlement') + F('carried_forward')))['days'] or 0
        missing = deductible.filter(~Exists(balances.filter(employee_id=OuterRef('employee_id'))))
        missing_days = missing.aggregate(days=Sum('total_days'))['days'] or 0
        self.stdout.write(json.dumps({
            'start_year': year,
            'balance_rows': balances.count(),
            'available_days': available,
            'approved_deductible_days': used,
            'days_without_balance': missing_days,
            'remaining_days_on_existing_balances': available - (used - missing_days),
            'employees_missing_balance_with_deductions': missing.order_by().values('employee_id').distinct().count(),
            'invalid_date_ranges': requests.filter(end_date__lt=F('start_date')).count(),
            'cross_year_requests': requests.filter(end_date__year__gt=year).count(),
            'active_requests_with_overlap': requests.filter(
                status__in=LeaveRequest.ACTIVE_STATUSES,
            ).filter(Exists(conflicts)).count(),
            'pending_requests': requests.filter(
                Q(status__in=LeaveRequest.ACTIVE_STATUSES) & ~Q(status='approved')
            ).count(),
        }, sort_keys=True))
