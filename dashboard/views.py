from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponse
from django.db.models import Count, Sum, Q
from datetime import date, timedelta
from accounts.models import Employee, Department
from leaves.models import LeaveRequest, LeaveBalance, LeaveType


def _pending_appraisals_for(emp):
    """Return appraisal records that need action from this employee."""
    try:
        from appraisals.models import AppraisalRecord as _AR
        qs = _AR.objects.none()
        # Employee needs to fill their own form
        own = _AR.objects.filter(status=_AR.STATUS_EMPLOYEE, employee=emp).select_related('cycle')
        # Co-worker selected for this employee
        coworker = _AR.objects.filter(status=_AR.STATUS_COWORKER, coworker_signed_by=emp).select_related('cycle', 'employee__user')
        # Supervisor / line manager (unit_head step) — only the direct line manager fills this
        uh2 = _AR.objects.filter(status=_AR.STATUS_UNIT_HEAD, employee__supervisor=emp).select_related('cycle', 'employee__user')
        # Manager rating step
        mgr = _AR.objects.filter(status=_AR.STATUS_MANAGER, employee__supervisor=emp).select_related('cycle', 'employee__user')
        # HR
        hr_q = _AR.objects.filter(status=_AR.STATUS_HR).select_related('cycle', 'employee__user') if emp.is_hr() else _AR.objects.none()
        # Director
        dir_q = _AR.objects.filter(status=_AR.STATUS_DIRECTOR).select_related('cycle', 'employee__user') if emp.is_director() else _AR.objects.none()
        # CEO
        ceo_q = _AR.objects.filter(status=_AR.STATUS_CEO).select_related('cycle', 'employee__user') if emp.is_ceo() else _AR.objects.none()

        combined = {r.pk: r for r in list(own) + list(coworker) + list(uh2) + list(mgr) + list(hr_q) + list(dir_q) + list(ceo_q)}
        return list(combined.values())
    except Exception:
        return []


def get_employee(request):
    try:
        return request.user.employee
    except Employee.DoesNotExist:
        return None


def _build_contract_analytics(today, year):
    """Return contract analytics context dict — shared by admin, HR, and director dashboards."""
    from contracts.models import Contract as _Contract
    from collections import defaultdict as _dd

    _base_qs = _Contract.objects.filter(status='active').select_related(
        'employee', 'employee__user', 'employee__department'
    )
    _active_cdd    = list(_base_qs.filter(contract_type='CDD'))
    _active_cdi    = list(_base_qs.filter(contract_type='CDI'))
    _active_intern = list(_base_qs.filter(contract_type='INTERN'))
    _active_wacs   = list(_base_qs.filter(contract_type='WACS'))
    _all_active    = _active_cdd + _active_cdi + _active_intern + _active_wacs

    contracts_expired_active = sorted(
        [c for c in _active_cdd if c.is_expired], key=lambda c: c.end_date
    )
    contracts_expiring_30 = sorted(
        [c for c in _active_cdd if c.days_remaining is not None and 0 < c.days_remaining <= 30],
        key=lambda c: c.days_remaining
    )
    contracts_expiring_60 = sorted(
        [c for c in _active_cdd if c.days_remaining is not None and 30 < c.days_remaining <= 60],
        key=lambda c: c.days_remaining
    )
    contracts_expiring_90 = sorted(
        [c for c in _active_cdd if c.days_remaining is not None and 60 < c.days_remaining <= 90],
        key=lambda c: c.days_remaining
    )

    _all_emp = list(Employee.objects.filter(is_active=True).select_related('user', 'department'))
    contracts_near_retirement = sorted(
        [e for e in _all_emp if e.is_near_retirement()],
        key=lambda e: (e.years_to_retirement() or 99)
    )

    _ct_total = len(_all_active)

    # Staff category distribution — numeric system (1–12 with optional letter suffixes)
    import re as _re

    def _cat_num(cat):
        m = _re.match(r'^(\d+)', cat or '')
        return int(m.group(1)) if m else 0

    _cat_qs = (
        Employee.objects.filter(is_active=True, staff_category__gt='')
        .values('staff_category')
        .annotate(count=Count('id'))
    )
    staff_category_detail = sorted(
        [{'cat': row['staff_category'], 'count': row['count'],
          'color': '#0284c7' if _cat_num(row['staff_category']) <= 6 else '#7c3aed'}
         for row in _cat_qs],
        key=lambda x: (_cat_num(x['cat']), x['cat'])
    )
    _total_categorised = sum(x['count'] for x in staff_category_detail)

    def _pct(n):
        return round(n / _total_categorised * 100) if _total_categorised else 0

    _lower = sum(x['count'] for x in staff_category_detail if 1 <= _cat_num(x['cat']) <= 6)
    _upper = sum(x['count'] for x in staff_category_detail if 7 <= _cat_num(x['cat']) <= 12)
    staff_category_groups = [
        {'label': 'Category 1–6', 'count': _lower, 'pct': _pct(_lower), 'color': '#0284c7'},
        {'label': 'Category 7–12', 'count': _upper, 'pct': _pct(_upper), 'color': '#7c3aed'},
    ]
    _dept_map = _dd(lambda: _dd(int))
    for c in _all_active:
        dn = str(c.employee.department) if c.employee.department else 'No Department'
        _dept_map[dn][c.contract_type] += 1
        _dept_map[dn]['total'] += 1
    contract_dept_breakdown = sorted(
        [{'dept': k, 'CDI': v.get('CDI', 0), 'CDD': v.get('CDD', 0),
          'INTERN': v.get('INTERN', 0), 'WACS': v.get('WACS', 0),
          'total': v.get('total', 0)} for k, v in _dept_map.items()],
        key=lambda x: -x['total']
    )
    # Long service: ALL active employees ranked by date_joined_company (not CDI-only)
    from accounts.models import Employee as _EmpAll
    _all_staff = list(
        _EmpAll.objects.filter(is_active=True, date_joined_company__isnull=False)
        .select_related('user', 'department')
        .order_by('date_joined_company')[:10]
    )
    contract_long_service = _all_staff  # renamed in template context for backward compat
    contract_recent_activity = list(
        _Contract.objects.select_related('employee', 'employee__user', 'created_by').order_by('-created_at')[:10]
    )
    contract_issued_year = _Contract.objects.filter(created_at__year=year).count()
    contract_renewed_year = _Contract.objects.filter(status='renewed', updated_at__year=year).count()
    contract_terminated_year = _Contract.objects.filter(status='terminated', updated_at__year=year).count()

    return {
        'contracts_expired_active': contracts_expired_active,
        'contracts_expiring_30': contracts_expiring_30,
        'contracts_expiring_60': contracts_expiring_60,
        'contracts_expiring_90': contracts_expiring_90,
        'contracts_near_retirement': contracts_near_retirement,
        'contract_total_active': _ct_total,
        'contract_total_cdi': len(_active_cdi),
        'contract_total_cdd': len(_active_cdd),
        'contract_total_intern': len(_active_intern),
        'contract_total_wacs': len(_active_wacs),
        'staff_category_groups': staff_category_groups,
        'staff_category_detail': staff_category_detail,
        'contract_dept_breakdown': contract_dept_breakdown,
        'contract_long_service': contract_long_service,
        'contract_recent_activity': contract_recent_activity,
        'contract_issued_year': contract_issued_year,
        'contract_renewed_year': contract_renewed_year,
        'contract_terminated_year': contract_terminated_year,
    }


def admin_dashboard(request):
    from django.contrib.auth.models import User
    from django.contrib.admin.models import LogEntry
    from discipline.models import DisciplineRecord
    from datetime import datetime
    today = date.today()
    year = today.year

    # ── Own employee self-service data (skip for superuser — they are not staff) ──
    admin_employee = None if request.user.is_superuser else get_employee(request)
    my_balance = None
    my_recent_requests = []
    my_pending_count = 0
    my_on_leave = None
    my_active_suspension = None
    my_is_birthday = False
    if admin_employee:
        my_balance, _ = LeaveBalance.objects.get_or_create(
            employee=admin_employee, year=today.year,
            defaults={'total_entitlement': 18}
        )
        my_recent_requests = admin_employee.leave_requests.all()[:5]
        my_pending_count = admin_employee.leave_requests.filter(
            status__in=['pending', 'unit_head_approved', 'manager_approved', 'hr_approved']
        ).count()
        my_on_leave = admin_employee.leave_requests.filter(
            status='approved', start_date__lte=today, end_date__gte=today
        ).first()
        my_active_suspension = DisciplineRecord.objects.filter(
            employee=admin_employee,
            action_type='suspension',
            suspension_start__lte=today,
            suspension_end__gte=today,
        ).first()
        my_is_birthday = (
            admin_employee.date_of_birth is not None
            and admin_employee.date_of_birth.month == today.month
            and admin_employee.date_of_birth.day == today.day
        )

    # ── System counts ──
    total_employees = Employee.objects.filter(is_active=True).count()
    total_departments = Department.objects.count()
    total_users = User.objects.count()
    approved_year = LeaveRequest.objects.filter(status='approved', start_date__year=year).count()
    rejected_year = LeaveRequest.objects.filter(
        status__in=['rejected_unit_head', 'rejected_manager', 'rejected_nurse_supt', 'rejected_hr', 'rejected_director'],
        start_date__year=year
    ).count()
    pending_manager = LeaveRequest.objects.filter(status='pending').count()
    pending_hr = LeaveRequest.objects.filter(status='manager_approved').count()
    pending_director = LeaveRequest.objects.filter(status='hr_approved').count()
    pending_all = LeaveRequest.objects.filter(
        status__in=['pending', 'unit_head_approved', 'manager_approved', 'hr_approved']
    ).count()

    # ── Role breakdown ──
    role_counts = {
        'Employees': Employee.objects.filter(role='employee').count(),
        'Managers': Employee.objects.filter(role='manager').count(),
        'HR Admins': Employee.objects.filter(role='hr').count(),
        'Directors': Employee.objects.filter(role='admin_director').count(),
    }

    # ── Recent admin log entries ──
    try:
        recent_logs = LogEntry.objects.select_related('user', 'content_type').order_by('-action_time')[:15]
    except Exception:
        recent_logs = []

    # ── Departments with employee counts ──
    departments = Department.objects.annotate(emp_count=Count('employee'))

    # ── Recently added employees ──
    recent_employees = Employee.objects.select_related('user', 'department').order_by('-user__date_joined')[:8]

    # ── Discipline stats ──
    discipline_warned = DisciplineRecord.objects.filter(
        action_type__in=['verbal_warning', 'written_caution', 'final_warning'],
        is_proposal=False,
    ).values('employee').distinct().count()
    discipline_suspended = DisciplineRecord.objects.filter(
        action_type='suspension', is_proposal=False,
    ).values('employee').distinct().count()
    discipline_dismissed = DisciplineRecord.objects.filter(
        action_type='dismissal', is_proposal=False,
    ).values('employee').distinct().count()
    dismissal_alert = DisciplineRecord.objects.filter(
        action_type='dismissal', is_proposal=False,
    ).select_related('employee__user').order_by('-date_issued')[:10]

    # ── Currently on leave ──
    on_leave_now = LeaveRequest.objects.filter(
        status='approved', start_date__lte=today, end_date__gte=today
    ).select_related('employee__user', 'employee__department', 'leave_type')

    # ── Pending approvals at each stage ──
    pending_hr_requests = LeaveRequest.objects.filter(
        status='manager_approved'
    ).select_related('employee__user', 'leave_type', 'manager_action_by__user')[:10]

    awaiting_director = LeaveRequest.objects.filter(
        status='hr_approved'
    ).select_related('employee__user', 'employee__department', 'leave_type', 'hr_action_by__user')[:10]

    # ── Monthly chart ──
    monthly_data = []
    month_labels = []
    for m in range(1, 13):
        count = LeaveRequest.objects.filter(
            status='approved', start_date__year=year, start_date__month=m
        ).count()
        monthly_data.append(count)
        month_labels.append(datetime(year, m, 1).strftime('%b'))

    # ── Department leave activity ──
    dept_stats = Department.objects.annotate(
        total_requests=Count(
            'employee__leave_requests',
            filter=Q(employee__leave_requests__start_date__year=year)
        ),
        approved_requests=Count(
            'employee__leave_requests',
            filter=Q(
                employee__leave_requests__status='approved',
                employee__leave_requests__start_date__year=year
            )
        )
    )

    # ── Low leave balance ──
    all_balances = LeaveBalance.objects.filter(year=year).select_related('employee__user', 'employee__department')
    low_balance = [b for b in all_balances if b.remaining_days <= 3]

    # ── Contract analytics ──────────────────────────────────────────────────
    _contract_ctx = _build_contract_analytics(today, year)

    return render(request, 'dashboard/admin_dashboard.html', {
        'employee': admin_employee,
        'balance': my_balance,
        'my_recent_requests': my_recent_requests,
        'my_pending_count': my_pending_count,
        'on_leave': my_on_leave,
        'active_suspension': my_active_suspension,
        'is_own_birthday': my_is_birthday,
        'today': today,
        'total_employees': total_employees,
        'total_departments': total_departments,
        'total_users': total_users,
        'approved_year': approved_year,
        'rejected_year': rejected_year,
        'pending_manager': pending_manager,
        'pending_hr': pending_hr,
        'pending_director': pending_director,
        'pending_all': pending_all,
        'role_counts': role_counts,
        'recent_logs': recent_logs,
        'departments': departments,
        'recent_employees': recent_employees,
        'year': year,
        'discipline_warned': discipline_warned,
        'discipline_suspended': discipline_suspended,
        'discipline_dismissed': discipline_dismissed,
        'dismissal_alert': dismissal_alert,
        'on_leave_now': on_leave_now,
        'pending_hr_requests': pending_hr_requests,
        'awaiting_director': awaiting_director,
        'monthly_data': monthly_data,
        'month_labels': month_labels,
        'dept_stats': dept_stats,
        'low_balance': low_balance,
        **_contract_ctx,
    })


def _send_birthday_notifications():
    """Send a Happy Birthday notification to every employee whose birthday is today.
    Only fires once per year — checked by looking for an existing birthday notification
    sent today for that employee.
    """
    try:
        from accounts.models import Employee as _Emp
        from notifications.utils import notify
        from notifications.models import Notification

        today = date.today()
        birthday_employees = _Emp.objects.filter(
            is_active=True,
            date_of_birth__isnull=False,
            date_of_birth__month=today.month,
            date_of_birth__day=today.day,
        ).select_related('user')

        for emp in birthday_employees:
            # Skip if already sent today
            already_sent = Notification.objects.filter(
                recipient=emp.user,
                notification_type='birthday',
                created_at__date=today,
            ).exists()
            if already_sent:
                continue

            age = today.year - emp.date_of_birth.year
            notify(
                emp.user,
                title='🎂 Happy Birthday!',
                message=(
                    f"Wishing you a very Happy Birthday, {emp.user.first_name or emp.get_full_name()}! "
                    f"On behalf of the entire Africa Eye Foundation family, "
                    f"we hope your {age}{'st' if age == 1 else 'nd' if age == 2 else 'rd' if age == 3 else 'th'} birthday is filled with joy and wonderful memories. "
                    f"Thank you for your dedication and hard work. "
                    f"Have a fantastic day! 🎉"
                ),
                notification_type='birthday',
                url='/accounts/profile/',
            )
    except Exception:
        pass


def _process_expired_interns():
    """Deactivate intern/WACS accounts whose contract end_date has passed and contract is not renewed/extended."""
    try:
        from contracts.models import Contract as _Contract
        expired_contracts = _Contract.objects.filter(
            contract_type__in=['INTERN', 'WACS'],
            status='active',
            end_date__lt=date.today(),
        ).select_related('employee', 'employee__user')
        for contract in expired_contracts:
            contract.status = 'expired'
            contract.save(update_fields=['status'])
            emp = contract.employee
            if emp.user.is_active:
                emp.user.is_active = False
                emp.user.save(update_fields=['is_active'])
    except Exception:
        pass


@login_required
def home(request):
    _process_expired_interns()
    _send_birthday_notifications()
    # After a full factory reset the admin password is 'admin' — force change immediately
    if request.user.is_superuser and request.user.check_password('admin'):
        from django.contrib import messages
        messages.warning(
            request,
            "Your password is the default 'admin'. Please change it now before continuing."
        )
        return redirect('accounts:change_password')

    if request.user.is_superuser:
        return admin_dashboard(request)

    employee = get_employee(request)
    if not employee:
        return render(request, 'dashboard/no_profile.html')

    if employee.is_director():
        return director_dashboard(request, employee)
    elif employee.is_ceo():
        return ceo_dashboard(request, employee)
    elif employee.is_hr():
        return hr_dashboard(request, employee)
    elif employee.is_manager():
        return manager_dashboard(request, employee)
    elif employee.is_unit_head():
        return unit_head_dashboard(request, employee)
    else:
        return employee_dashboard(request, employee)


def employee_dashboard(request, employee):
    from discipline.models import DisciplineRecord
    from contracts.models import Contract
    today = date.today()
    balance, _ = LeaveBalance.objects.get_or_create(
        employee=employee, year=today.year,
        defaults={'total_entitlement': 18}
    )
    recent_requests = employee.leave_requests.all()[:5]
    approved_requests = employee.leave_requests.filter(
        status='approved', start_date__year=today.year
    ).select_related('leave_type')
    pending_count = employee.leave_requests.filter(
        status__in=['pending', 'manager_approved', 'hr_approved']
    ).count()

    on_leave = employee.leave_requests.filter(
        status='approved',
        start_date__lte=today,
        end_date__gte=today
    ).first()

    discipline_notices = DisciplineRecord.objects.filter(
        employee=employee
    ).order_by('-date_issued')
    active_suspension = DisciplineRecord.objects.filter(
        employee=employee,
        action_type='suspension',
        suspension_start__lte=today,
        suspension_end__gte=today,
    ).first()

    is_own_birthday = (
        employee.date_of_birth is not None
        and employee.date_of_birth.month == today.month
        and employee.date_of_birth.day == today.day
    )

    active_contract = Contract.objects.filter(
        employee=employee, status='active'
    ).order_by('-start_date').first()

    return render(request, 'dashboard/employee_dashboard.html', {
        'employee': employee,
        'balance': balance,
        'recent_requests': recent_requests,
        'approved_requests': approved_requests,
        'pending_count': pending_count,
        'on_leave': on_leave,
        'today': today,
        'discipline_notices': discipline_notices,
        'active_suspension': active_suspension,
        'is_own_birthday': is_own_birthday,
        'active_contract': active_contract,
        'pending_appraisals': _pending_appraisals_for(employee),
    })


def manager_dashboard(request, employee):
    from django.db.models import Q
    from discipline.models import DisciplineRecord
    today = date.today()
    balance, _ = LeaveBalance.objects.get_or_create(
        employee=employee, year=today.year,
        defaults={'total_entitlement': 18}
    )
    my_recent_requests = employee.leave_requests.all()[:5]
    my_pending_count = employee.leave_requests.filter(
        status__in=['pending', 'unit_head_approved', 'manager_approved', 'hr_approved']
    ).count()
    my_on_leave = employee.leave_requests.filter(
        status='approved', start_date__lte=today, end_date__gte=today
    ).first()
    my_active_suspension = DisciplineRecord.objects.filter(
        employee=employee,
        action_type='suspension',
        suspension_start__lte=today,
        suspension_end__gte=today,
    ).first()
    my_is_birthday = (
        employee.date_of_birth is not None
        and employee.date_of_birth.month == today.month
        and employee.date_of_birth.day == today.day
    )

    # Show 'pending' for employees without unit_head + 'unit_head_approved' for those with unit_head
    pending_approvals = LeaveRequest.objects.filter(
        employee__supervisor=employee
    ).filter(
        Q(status='pending', employee__unit_head__isnull=True) |
        Q(status='unit_head_approved')
    ).select_related('employee__user', 'leave_type')

    subordinates = employee.subordinates.select_related('user').all()
    on_leave_today = LeaveRequest.objects.filter(
        status='approved',
        employee__supervisor=employee,
        start_date__lte=today,
        end_date__gte=today
    ).select_related('employee__user', 'leave_type')

    # Build team leave balance list
    on_leave_ids = set(on_leave_today.values_list('employee_id', flat=True))
    team_balances = []
    for sub in subordinates:
        sub_balance, _ = LeaveBalance.objects.get_or_create(
            employee=sub, year=today.year,
            defaults={'total_entitlement': 18}
        )
        team_balances.append({
            'employee': sub,
            'balance': sub_balance,
            'on_leave': sub.id in on_leave_ids,
        })
    team_balances.sort(key=lambda x: x['balance'].remaining_days)

    discipline_proposals_count = DisciplineRecord.objects.filter(
        issued_by=request.user, is_proposal=True
    ).count()

    return render(request, 'dashboard/manager_dashboard.html', {
        'employee': employee,
        'balance': balance,
        'my_recent_requests': my_recent_requests,
        'my_pending_count': my_pending_count,
        'on_leave': my_on_leave,
        'active_suspension': my_active_suspension,
        'is_own_birthday': my_is_birthday,
        'today': today,
        'pending_approvals': pending_approvals,
        'subordinates': subordinates,
        'on_leave_today': on_leave_today,
        'team_balances': team_balances,
        'year': today.year,
        'pending_appraisals': _pending_appraisals_for(employee),
        'discipline_proposals_count': discipline_proposals_count,
    })


def unit_head_dashboard(request, employee):
    from discipline.models import DisciplineRecord
    today = date.today()

    # ── own employee data (same as employee_dashboard) ────────────────────────
    balance, _ = LeaveBalance.objects.get_or_create(
        employee=employee, year=today.year,
        defaults={'total_entitlement': 18}
    )
    recent_requests = employee.leave_requests.all()[:5]
    pending_count = employee.leave_requests.filter(
        status__in=['pending', 'manager_approved', 'hr_approved']
    ).count()
    on_leave = employee.leave_requests.filter(
        status='approved',
        start_date__lte=today,
        end_date__gte=today
    ).first()
    discipline_notices = DisciplineRecord.objects.filter(employee=employee).order_by('-date_issued')
    active_suspension = DisciplineRecord.objects.filter(
        employee=employee,
        action_type='suspension',
        suspension_start__lte=today,
        suspension_end__gte=today,
    ).first()
    is_own_birthday = (
        employee.date_of_birth is not None
        and employee.date_of_birth.month == today.month
        and employee.date_of_birth.day == today.day
    )

    # ── unit approval data ────────────────────────────────────────────────────
    pending_approvals = LeaveRequest.objects.filter(
        status='pending',
        employee__unit_head=employee,
    ).select_related('employee__user', 'leave_type')

    unit_members = Employee.objects.filter(unit_head=employee, is_active=True).select_related('user')
    unit_on_leave_today = LeaveRequest.objects.filter(
        status='approved',
        employee__unit_head=employee,
        start_date__lte=today,
        end_date__gte=today
    ).select_related('employee__user', 'leave_type')

    unit_on_leave_ids = set(unit_on_leave_today.values_list('employee_id', flat=True))
    unit_balances = []
    for mem in unit_members:
        mem_balance, _ = LeaveBalance.objects.get_or_create(
            employee=mem, year=today.year,
            defaults={'total_entitlement': 18}
        )
        unit_balances.append({
            'employee': mem,
            'balance': mem_balance,
            'on_leave': mem.id in unit_on_leave_ids,
        })
    unit_balances.sort(key=lambda x: x['balance'].remaining_days)

    return render(request, 'dashboard/unit_head_dashboard.html', {
        # employee self-service
        'employee': employee,
        'balance': balance,
        'recent_requests': recent_requests,
        'pending_count': pending_count,
        'on_leave': on_leave,
        'discipline_notices': discipline_notices,
        'active_suspension': active_suspension,
        'is_own_birthday': is_own_birthday,
        'today': today,
        # unit approval
        'pending_approvals': pending_approvals,
        'unit_members': unit_members,
        'unit_on_leave_today': unit_on_leave_today,
        'unit_balances': unit_balances,
        'year': today.year,
        'pending_appraisals': _pending_appraisals_for(employee),
    })


def director_dashboard(request, employee):
    from discipline.models import DisciplineRecord
    today = date.today()
    year = today.year

    # ── Own employee self-service data ──
    my_balance, _ = LeaveBalance.objects.get_or_create(
        employee=employee, year=today.year,
        defaults={'total_entitlement': 18}
    )
    my_recent_requests = employee.leave_requests.all()[:5]
    my_pending_count = employee.leave_requests.filter(
        status__in=['pending', 'unit_head_approved', 'manager_approved', 'hr_approved']
    ).count()
    my_on_leave = employee.leave_requests.filter(
        status='approved', start_date__lte=today, end_date__gte=today
    ).first()
    my_active_suspension = DisciplineRecord.objects.filter(
        employee=employee,
        action_type='suspension',
        suspension_start__lte=today,
        suspension_end__gte=today,
    ).first()
    my_is_birthday = (
        employee.date_of_birth is not None
        and employee.date_of_birth.month == today.month
        and employee.date_of_birth.day == today.day
    )

    total_employees = Employee.objects.filter(is_active=True).count()
    pending_director = LeaveRequest.objects.filter(status='hr_approved').count()
    approved_year = LeaveRequest.objects.filter(status='approved', start_date__year=year).count()
    rejected_year = LeaveRequest.objects.filter(
        status__in=['rejected_manager', 'rejected_nurse_supt', 'rejected_hr', 'rejected_director'],
        start_date__year=year
    ).count()

    on_leave_now = LeaveRequest.objects.filter(
        status='approved',
        start_date__lte=today,
        end_date__gte=today
    ).select_related('employee__user', 'employee__department', 'leave_type')

    # Requests awaiting director sign-off
    awaiting_director = LeaveRequest.objects.filter(
        status='hr_approved'
    ).select_related('employee__user', 'employee__department', 'leave_type', 'manager_action_by__user', 'hr_action_by__user')[:10]

    monthly_data = []
    month_labels = []
    for m in range(1, 13):
        count = LeaveRequest.objects.filter(
            status='approved',
            start_date__year=year,
            start_date__month=m
        ).count()
        monthly_data.append(count)
        from datetime import datetime
        month_labels.append(datetime(year, m, 1).strftime('%b'))

    discipline_warned = DisciplineRecord.objects.filter(
        action_type__in=['verbal_warning', 'written_caution', 'final_warning'],
        is_proposal=False,
    ).values('employee').distinct().count()
    discipline_suspended = DisciplineRecord.objects.filter(
        action_type='suspension', is_proposal=False,
    ).values('employee').distinct().count()
    discipline_dismissed = DisciplineRecord.objects.filter(
        action_type='dismissal', is_proposal=False,
    ).values('employee').distinct().count()

    dept_stats = Department.objects.annotate(
        approved_requests=Count(
            'employee__leave_requests',
            filter=Q(
                employee__leave_requests__status='approved',
                employee__leave_requests__start_date__year=year
            )
        )
    ).filter(approved_requests__gt=0).order_by('-approved_requests')

    type_stats = LeaveType.objects.annotate(
        total=Count(
            'leaverequest',
            filter=Q(leaverequest__start_date__year=year, leaverequest__status='approved')
        )
    ).filter(total__gt=0).order_by('-total')

    on_leave_count = on_leave_now.count()
    _total_decided = approved_year + rejected_year
    approval_rate = round(approved_year / _total_decided * 100) if _total_decided > 0 else 0
    on_leave_pct  = round(on_leave_count / total_employees * 100) if total_employees > 0 else 0

    _contract_ctx = _build_contract_analytics(today, year)

    return render(request, 'dashboard/director_dashboard.html', {
        'employee': employee,
        'balance': my_balance,
        'my_recent_requests': my_recent_requests,
        'my_pending_count': my_pending_count,
        'on_leave': my_on_leave,
        'active_suspension': my_active_suspension,
        'is_own_birthday': my_is_birthday,
        'today': today,
        'total_employees': total_employees,
        'pending_director': pending_director,
        'approved_year': approved_year,
        'rejected_year': rejected_year,
        'on_leave_now': on_leave_now,
        'on_leave_count': on_leave_count,
        'awaiting_director': awaiting_director,
        'monthly_data': monthly_data,
        'month_labels': month_labels,
        'year': year,
        'discipline_warned': discipline_warned,
        'discipline_suspended': discipline_suspended,
        'discipline_dismissed': discipline_dismissed,
        'dept_stats': dept_stats,
        'type_stats': type_stats,
        'approval_rate': approval_rate,
        'on_leave_pct': on_leave_pct,
        'pending_appraisals': _pending_appraisals_for(employee),
        **_contract_ctx,
    })


def ceo_dashboard(request, employee):
    from discipline.models import DisciplineRecord
    today = date.today()
    year = today.year

    # ── Own employee self-service data ──
    my_balance, _ = LeaveBalance.objects.get_or_create(
        employee=employee, year=today.year,
        defaults={'total_entitlement': 18}
    )
    my_recent_requests = employee.leave_requests.all()[:5]
    my_pending_count = employee.leave_requests.filter(
        status__in=['pending', 'unit_head_approved', 'manager_approved', 'hr_approved']
    ).count()
    my_on_leave = employee.leave_requests.filter(
        status='approved', start_date__lte=today, end_date__gte=today
    ).first()
    my_active_suspension = DisciplineRecord.objects.filter(
        employee=employee,
        action_type='suspension',
        suspension_start__lte=today,
        suspension_end__gte=today,
    ).first()
    my_is_birthday = (
        employee.date_of_birth is not None
        and employee.date_of_birth.month == today.month
        and employee.date_of_birth.day == today.day
    )

    total_employees = Employee.objects.filter(is_active=True).count()
    approved_year = LeaveRequest.objects.filter(status='approved', start_date__year=year).count()
    rejected_year = LeaveRequest.objects.filter(
        status__in=['rejected_manager', 'rejected_nurse_supt', 'rejected_hr', 'rejected_director'],
        start_date__year=year
    ).count()
    pending_all = LeaveRequest.objects.filter(
        status__in=['pending', 'unit_head_approved', 'manager_approved', 'hr_approved']
    ).count()

    on_leave_now = LeaveRequest.objects.filter(
        status='approved',
        start_date__lte=today,
        end_date__gte=today
    ).select_related('employee__user', 'employee__department', 'leave_type')

    monthly_data = []
    month_labels = []
    for m in range(1, 13):
        count = LeaveRequest.objects.filter(
            status='approved',
            start_date__year=year,
            start_date__month=m
        ).count()
        monthly_data.append(count)
        from datetime import datetime
        month_labels.append(datetime(year, m, 1).strftime('%b'))

    discipline_warned = DisciplineRecord.objects.filter(
        action_type__in=['verbal_warning', 'written_caution', 'final_warning'],
        is_proposal=False,
    ).values('employee').distinct().count()
    discipline_suspended = DisciplineRecord.objects.filter(
        action_type='suspension', is_proposal=False,
    ).values('employee').distinct().count()
    discipline_dismissed = DisciplineRecord.objects.filter(
        action_type='dismissal', is_proposal=False,
    ).values('employee').distinct().count()

    dept_stats = Department.objects.annotate(
        approved_requests=Count(
            'employee__leave_requests',
            filter=Q(
                employee__leave_requests__status='approved',
                employee__leave_requests__start_date__year=year
            )
        )
    ).filter(approved_requests__gt=0).order_by('-approved_requests')

    type_stats = LeaveType.objects.annotate(
        total=Count(
            'leaverequest',
            filter=Q(leaverequest__start_date__year=year, leaverequest__status='approved')
        )
    ).filter(total__gt=0).order_by('-total')

    on_leave_count = on_leave_now.count()
    _total_decided = approved_year + rejected_year
    approval_rate = round(approved_year / _total_decided * 100) if _total_decided > 0 else 0
    on_leave_pct  = round(on_leave_count / total_employees * 100) if total_employees > 0 else 0

    _contract_ctx = _build_contract_analytics(today, year)

    return render(request, 'dashboard/ceo_dashboard.html', {
        'employee': employee,
        'balance': my_balance,
        'my_recent_requests': my_recent_requests,
        'my_pending_count': my_pending_count,
        'on_leave': my_on_leave,
        'active_suspension': my_active_suspension,
        'is_own_birthday': my_is_birthday,
        'today': today,
        'total_employees': total_employees,
        'approved_year': approved_year,
        'rejected_year': rejected_year,
        'pending_all': pending_all,
        'on_leave_now': on_leave_now,
        'on_leave_count': on_leave_count,
        'monthly_data': monthly_data,
        'month_labels': month_labels,
        'year': year,
        'discipline_warned': discipline_warned,
        'discipline_suspended': discipline_suspended,
        'discipline_dismissed': discipline_dismissed,
        'dept_stats': dept_stats,
        'type_stats': type_stats,
        'approval_rate': approval_rate,
        'on_leave_pct': on_leave_pct,
        'pending_appraisals': _pending_appraisals_for(employee),
        **_contract_ctx,
    })


def hr_dashboard(request, employee):
    from discipline.models import DisciplineRecord
    today = date.today()
    year = today.year

    # ── Own employee self-service data ──
    my_balance, _ = LeaveBalance.objects.get_or_create(
        employee=employee, year=today.year,
        defaults={'total_entitlement': 18}
    )
    my_recent_requests = employee.leave_requests.all()[:5]
    my_pending_count = employee.leave_requests.filter(
        status__in=['pending', 'unit_head_approved', 'manager_approved', 'hr_approved']
    ).count()
    my_on_leave = employee.leave_requests.filter(
        status='approved', start_date__lte=today, end_date__gte=today
    ).first()
    my_active_suspension = DisciplineRecord.objects.filter(
        employee=employee,
        action_type='suspension',
        suspension_start__lte=today,
        suspension_end__gte=today,
    ).first()
    my_is_birthday = (
        employee.date_of_birth is not None
        and employee.date_of_birth.month == today.month
        and employee.date_of_birth.day == today.day
    )

    # Discipline stats
    discipline_warned = DisciplineRecord.objects.filter(
        action_type__in=['verbal_warning', 'written_caution', 'final_warning'],
        is_proposal=False,
    ).values('employee').distinct().count()
    discipline_suspended = DisciplineRecord.objects.filter(
        action_type='suspension', is_proposal=False,
    ).values('employee').distinct().count()
    discipline_dismissed = DisciplineRecord.objects.filter(
        action_type='dismissal', is_proposal=False,
    ).values('employee').distinct().count()

    # Key stats
    total_employees = Employee.objects.filter(is_active=True).count()
    total_requests_year = LeaveRequest.objects.filter(start_date__year=year).count()
    pending_manager = LeaveRequest.objects.filter(status='pending').count()
    pending_unit_approved = LeaveRequest.objects.filter(status='unit_head_approved').count()
    pending_hr = LeaveRequest.objects.filter(status='manager_approved').count()
    pending_director = LeaveRequest.objects.filter(status='hr_approved').count()
    approved_year = LeaveRequest.objects.filter(status='approved', start_date__year=year).count()
    rejected_year = LeaveRequest.objects.filter(
        status__in=['rejected_manager', 'rejected_nurse_supt', 'rejected_hr', 'rejected_director'],
        start_date__year=year
    ).count()

    # Currently on leave
    on_leave_now = LeaveRequest.objects.filter(
        status='approved',
        start_date__lte=today,
        end_date__gte=today
    ).select_related('employee__user', 'employee__department', 'leave_type')

    # Department breakdown
    dept_stats = Department.objects.annotate(
        total_requests=Count(
            'employee__leave_requests',
            filter=Q(employee__leave_requests__start_date__year=year)
        ),
        approved_requests=Count(
            'employee__leave_requests',
            filter=Q(
                employee__leave_requests__status='approved',
                employee__leave_requests__start_date__year=year
            )
        )
    )

    # Monthly trend (current year)
    monthly_data = []
    month_labels = []
    for m in range(1, 13):
        count = LeaveRequest.objects.filter(
            status='approved',
            start_date__year=year,
            start_date__month=m
        ).count()
        monthly_data.append(count)
        from datetime import datetime
        month_labels.append(datetime(year, m, 1).strftime('%b'))

    # Leave type breakdown
    type_stats = LeaveType.objects.annotate(
        total=Count(
            'leaverequest',
            filter=Q(leaverequest__start_date__year=year, leaverequest__status='approved')
        )
    ).filter(total__gt=0)

    # Recent requests
    recent_requests = LeaveRequest.objects.filter(
        status='manager_approved'
    ).select_related('employee__user', 'leave_type', 'manager_action_by__user')[:10]

    # Low balance employees
    all_balances = LeaveBalance.objects.filter(year=year).select_related('employee__user', 'employee__department')
    low_balance = []
    for b in all_balances:
        if b.remaining_days <= 3:
            low_balance.append(b)

    _contract_ctx = _build_contract_analytics(today, year)

    # Birthday data for HR dashboard
    from accounts.models import Employee as _EmpBday
    today_birthdays = list(
        _EmpBday.objects.filter(
            is_active=True,
            date_of_birth__isnull=False,
            date_of_birth__month=today.month,
            date_of_birth__day=today.day,
        ).select_related('user', 'department')
    )
    this_month_birthdays = sorted(
        _EmpBday.objects.filter(
            is_active=True,
            date_of_birth__isnull=False,
            date_of_birth__month=today.month,
        ).exclude(date_of_birth__day=today.day).select_related('user', 'department'),
        key=lambda e: e.date_of_birth.day
    )

    on_leave_count = on_leave_now.count()
    _total_decided = approved_year + rejected_year
    approval_rate = round(approved_year / _total_decided * 100) if _total_decided > 0 else 0
    on_leave_pct  = round(on_leave_count / total_employees * 100) if total_employees > 0 else 0

    return render(request, 'dashboard/hr_dashboard.html', {
        'employee': employee,
        'balance': my_balance,
        'my_recent_requests': my_recent_requests,
        'my_pending_count': my_pending_count,
        'on_leave': my_on_leave,
        'active_suspension': my_active_suspension,
        'is_own_birthday': my_is_birthday,
        'today': today,
        'total_employees': total_employees,
        'total_requests_year': total_requests_year,
        'pending_manager': pending_manager,
        'pending_unit_approved': pending_unit_approved,
        'pending_hr': pending_hr,
        'pending_director': pending_director,
        'approved_year': approved_year,
        'rejected_year': rejected_year,
        'on_leave_now': on_leave_now,
        'on_leave_count': on_leave_count,
        'dept_stats': dept_stats,
        'monthly_data': monthly_data,
        'month_labels': month_labels,
        'type_stats': type_stats,
        'recent_requests': recent_requests,
        'low_balance': low_balance,
        'year': year,
        'discipline_warned': discipline_warned,
        'discipline_suspended': discipline_suspended,
        'discipline_dismissed': discipline_dismissed,
        'approval_rate': approval_rate,
        'on_leave_pct': on_leave_pct,
        'today_birthdays': today_birthdays,
        'this_month_birthdays': this_month_birthdays,
        'all_departments': Department.objects.order_by('name'),
        'all_employees': Employee.objects.filter(is_active=True).select_related('user', 'department').order_by('user__last_name'),
        'pending_appraisals': _pending_appraisals_for(employee),
        **_contract_ctx,
    })


@login_required
def retirement_dashboard(request):
    """HR-only: list of employees approaching retirement (within 3 years)."""
    emp = get_employee(request)
    is_super = request.user.is_superuser
    if not is_super and (not emp or not (emp.is_hr() or emp.is_director() or emp.is_ceo())):
        return redirect('dashboard:home')

    from accounts.models import Employee as _Emp
    today = date.today()
    retirement_age = 60

    # All active employees with DOB set
    all_employees = _Emp.objects.filter(
        is_active=True, date_of_birth__isnull=False
    ).select_related('user', 'department').order_by('date_of_birth')

    # Compute years to retirement and filter < 3 years
    near_retirement = []
    for e in all_employees:
        age = e.age()
        if age is None:
            continue
        ytr = retirement_age - age
        if 0 <= ytr <= 3:
            retirement_date = e.date_of_birth.replace(year=e.date_of_birth.year + retirement_age)
            near_retirement.append({
                'employee': e,
                'age': age,
                'years_to_retirement': ytr,
                'retirement_date': retirement_date,
                'months_remaining': max(0, (retirement_date.year - today.year) * 12 + (retirement_date.month - today.month)),
            })

    # Sort by soonest retirement first
    near_retirement.sort(key=lambda x: x['years_to_retirement'])

    return render(request, 'dashboard/retirement_dashboard.html', {
        'near_retirement': near_retirement,
        'total': len(near_retirement),
        'retirement_age': retirement_age,
    })


@login_required
def leave_tracker(request):
    """HR leave balance tracker for all employees"""
    emp = get_employee(request)
    if not emp or (not emp.is_hr() and not emp.is_director() and not emp.is_ceo()):
        return redirect('dashboard:home')

    try:
        year = int(request.GET.get('year', date.today().year))
    except (ValueError, TypeError):
        year = date.today().year
    dept_filter = request.GET.get('dept', '')

    employees = Employee.objects.filter(is_active=True).select_related('user', 'department')
    if dept_filter:
        employees = employees.filter(department_id=dept_filter)

    if not 1 <= year <= 9998:
        year = date.today().year
    rows = LeaveBalance.objects.filter(year=year, employee__in=employees).annotate(
        tracker_used_days=Sum(
            'employee__leave_requests__total_days',
            filter=Q(employee__leave_requests__status='approved',
                     employee__leave_requests__start_date__year=year,
                     employee__leave_requests__leave_type__is_deductible=True),
            default=0,
        )
    )
    by_employee = {row.employee_id: row for row in rows}
    balances = [{'employee': employee, 'balance': by_employee.get(employee.pk)}
                for employee in employees]

    departments = Department.objects.all()

    return render(request, 'dashboard/leave_tracker.html', {
        'balances': balances,
        'year': year,
        'years': range(2000, date.today().year + 11),
        'departments': departments,
        'dept_filter': dept_filter,
    })


@login_required
def birthday_dashboard(request):
    """HR-only: staff birthdays organised by month, with current month highlighted."""
    emp = get_employee(request)
    is_super = request.user.is_superuser
    if not is_super and (not emp or not (emp.is_hr() or emp.is_director() or emp.is_ceo())):
        return redirect('dashboard:home')

    today = date.today()
    try:
        selected_month = int(request.GET.get('month', today.month))
    except (ValueError, TypeError):
        selected_month = today.month

    from accounts.models import Employee as _Emp
    from datetime import datetime

    month_name = datetime(today.year, selected_month, 1).strftime('%B')

    # All active employees with DOB
    all_employees = list(
        _Emp.objects.filter(is_active=True, date_of_birth__isnull=False)
        .select_related('user', 'department')
    )

    # Group by birth month
    months_data = []
    for m in range(1, 13):
        name = datetime(today.year, m, 1).strftime('%B')
        staff = sorted(
            [e for e in all_employees if e.date_of_birth.month == m],
            key=lambda e: e.date_of_birth.day
        )
        months_data.append({'month': m, 'name': name, 'staff': staff, 'count': len(staff)})

    # This month's birthdays, sorted by day
    this_month_staff = months_data[today.month - 1]['staff']

    # Today's birthdays
    todays_birthdays = [e for e in all_employees if e.date_of_birth.month == today.month and e.date_of_birth.day == today.day]

    # Selected month's birthdays
    selected_staff = months_data[selected_month - 1]['staff']

    return render(request, 'dashboard/birthday_dashboard.html', {
        'today': today,
        'months_data': months_data,
        'this_month_staff': this_month_staff,
        'todays_birthdays': todays_birthdays,
        'selected_month': selected_month,
        'selected_month_name': month_name,
        'selected_staff': selected_staff,
    })


@login_required
def search(request):
    """Live search endpoint — returns JSON results for the topbar search."""
    q = request.GET.get('q', '').strip()
    if len(q) < 2:
        return JsonResponse({'results': []})

    emp = get_employee(request)
    is_super = request.user.is_superuser
    is_privileged = is_super or (emp and (emp.is_hr() or emp.is_director()))

    results = []

    # ── Employees ──────────────────────────────────────────────
    if is_privileged:
        emp_qs = Employee.objects.filter(
            Q(user__first_name__icontains=q) |
            Q(user__last_name__icontains=q) |
            Q(employee_id__icontains=q) |
            Q(position__icontains=q) |
            Q(user__email__icontains=q)
        ).select_related('user', 'department')[:6]
    elif emp and emp.is_manager():
        emp_qs = emp.subordinates.filter(
            Q(user__first_name__icontains=q) |
            Q(user__last_name__icontains=q) |
            Q(employee_id__icontains=q)
        ).select_related('user', 'department')[:4]
    else:
        emp_qs = []

    for e in emp_qs:
        results.append({
            'type': 'employee',
            'icon': 'person',
            'title': e.get_full_name(),
            'subtitle': f"{e.employee_id} · {e.department or 'No dept'} · {e.get_role_display()}",
            'url': f"/accounts/employees/{e.pk}/edit/",
            'initials': (e.user.first_name[:1] + e.user.last_name[:1]).upper(),
        })

    # ── Leave Requests ─────────────────────────────────────────
    if is_privileged:
        lr_qs = LeaveRequest.objects.filter(
            Q(employee__user__first_name__icontains=q) |
            Q(employee__user__last_name__icontains=q) |
            Q(employee__employee_id__icontains=q) |
            Q(leave_type__name__icontains=q) |
            Q(reason__icontains=q)
        ).select_related('employee__user', 'leave_type')[:5]
    elif emp and emp.is_manager():
        lr_qs = LeaveRequest.objects.filter(
            Q(employee__supervisor=emp),
            Q(employee__user__first_name__icontains=q) |
            Q(employee__user__last_name__icontains=q) |
            Q(leave_type__name__icontains=q)
        ).select_related('employee__user', 'leave_type')[:4]
    elif emp:
        lr_qs = LeaveRequest.objects.filter(
            employee=emp
        ).filter(
            Q(leave_type__name__icontains=q) |
            Q(reason__icontains=q)
        ).select_related('leave_type')[:4]
    else:
        lr_qs = []

    status_labels = {
        'pending': 'Pending',
        'manager_approved': 'Pending HR',
        'hr_approved': 'Pending Director',
        'approved': 'Approved',
        'rejected_manager': 'Rejected',
        'rejected_hr': 'Rejected',
        'rejected_director': 'Rejected',
        'cancelled': 'Cancelled',
    }
    for lr in lr_qs:
        results.append({
            'type': 'leave',
            'icon': 'calendar-check',
            'title': f"{lr.employee.get_full_name()} — {lr.leave_type.name}",
            'subtitle': f"{lr.start_date} → {lr.end_date} · {status_labels.get(lr.status, lr.status)}",
            'url': f"/leaves/detail/{lr.pk}/",
            'initials': None,
        })

    # ── Departments ────────────────────────────────────────────
    if is_privileged:
        dept_qs = Department.objects.filter(
            Q(name__icontains=q) | Q(code__icontains=q)
        )[:3]
        for d in dept_qs:
            results.append({
                'type': 'department',
                'icon': 'building',
                'title': d.name,
                'subtitle': f"Code: {d.code}",
                'url': '/accounts/departments/',
                'initials': None,
            })

    return JsonResponse({'results': results, 'query': q})


# ─────────────────────────────────────────────────────────────
#  ADMIN SYSTEM SETTINGS
# ─────────────────────────────────────────────────────────────

def superuser_required_view(view_func):
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_superuser:
            from django.contrib import messages
            messages.error(request, "Access denied. Superuser only.")
            return redirect('dashboard:home')
        return view_func(request, *args, **kwargs)
    return wrapper


@superuser_required_view
def admin_settings(request):
    try:
        year = int(request.GET.get('year', date.today().year))
    except (ValueError, TypeError):
        year = date.today().year
    employees = Employee.objects.filter(is_active=True).select_related('user', 'department')
    balances = []
    for emp in employees:
        bal, _ = LeaveBalance.objects.get_or_create(
            employee=emp, year=year,
            defaults={'total_entitlement': 18}
        )
        balances.append({'employee': emp, 'balance': bal})
    return render(request, 'dashboard/admin_settings.html', {
        'balances': balances,
        'year': year,
        'years': range(2000, date.today().year + 11),
    })


@superuser_required_view
def reset_leave_balances(request):
    """Reset total_entitlement to 18 for all active employees for the chosen year."""
    from django.contrib import messages
    if request.method != 'POST':
        return redirect('dashboard:admin_settings')
    year = int(request.POST.get('year', date.today().year))
    employees = Employee.objects.filter(is_active=True)
    count = 0
    for emp in employees:
        bal, created = LeaveBalance.objects.get_or_create(
            employee=emp, year=year,
            defaults={'total_entitlement': 18}
        )
        if not created:
            bal.total_entitlement = 18
            bal.save()
        count += 1
    messages.success(request, f"Leave balances reset to 18 days for {count} employees ({year}).")
    return redirect('dashboard:admin_settings')


@superuser_required_view
def carry_forward_leave(request):
    """Carry unused deductible leave from one year into the next as accumulated leave."""
    if request.method != 'POST':
        return redirect('dashboard:admin_settings')
    from_year = int(request.POST.get('from_year', date.today().year - 1))
    to_year = from_year + 1

    balances = LeaveBalance.objects.filter(year=from_year).select_related('employee')
    count = 0
    total_days = 0
    for bal in balances:
        carry = bal.remaining_days
        next_bal, created = LeaveBalance.objects.get_or_create(
            employee=bal.employee,
            year=to_year,
            defaults={'total_entitlement': 18, 'carried_forward': carry},
        )
        if not created:
            next_bal.carried_forward = carry
            next_bal.save()
        total_days += carry
        count += 1

    messages.success(
        request,
        f"Carry-forward complete: {count} employees — {total_days} days moved from {from_year} to {to_year}."
    )
    from django.urls import reverse
    return redirect(reverse('dashboard:admin_settings') + f'?year={to_year}')


def _hr_required(request):
    """Return True if request.user is HR, superuser, or director."""
    if request.user.is_superuser:
        return True
    try:
        emp = request.user.employee
        return emp.is_hr() or emp.is_director() or emp.is_ceo()
    except Exception:
        return False


def _pdf_report_header(canvas, doc, title, subtitle=''):
    """Executive PDF header/footer — white header with logo, teal footer, AEF brand."""
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    import os
    from django.conf import settings as _s

    W = doc.pagesize[0]
    H = doc.pagesize[1]

    TEAL       = colors.HexColor('#2db4c3')   # logo brand color
    TEAL_DARK  = colors.HexColor('#1a8fa0')   # darker shade for divider
    DARK       = colors.HexColor('#0a2540')   # title text
    GRAY       = colors.HexColor('#6b7280')   # subtitle text
    WHITE      = colors.white

    HEADER_H   = 28 * mm   # white header band
    ACCENT_H   = 3 * mm    # teal stripe below header
    FOOTER_H   = 10 * mm   # teal footer band (matches logo color)

    canvas.saveState()

    # ══════════════════════════════════════════════════
    # HEADER — white background (logo breathes naturally)
    # ══════════════════════════════════════════════════
    canvas.setFillColor(WHITE)
    canvas.rect(0, H - HEADER_H, W, HEADER_H, fill=1, stroke=0)

    # Logo — left-aligned, vertically centred in header
    logo_path = os.path.join(_s.BASE_DIR, 'static', 'LOGO.png')
    logo_w, logo_h = 40 * mm, 22 * mm
    logo_x = 10 * mm
    logo_y = H - HEADER_H + (HEADER_H - logo_h) / 2
    if os.path.exists(logo_path):
        canvas.drawImage(logo_path, logo_x, logo_y,
                         width=logo_w, height=logo_h,
                         preserveAspectRatio=True, mask='auto')

    # Vertical teal divider after logo
    divider_x = logo_x + logo_w + 5 * mm
    canvas.setStrokeColor(TEAL)
    canvas.setLineWidth(1)
    canvas.line(divider_x, H - HEADER_H + 5*mm, divider_x, H - 4*mm)

    # Report title — dark, bold
    text_x = divider_x + 6 * mm
    canvas.setFillColor(DARK)
    canvas.setFont('Helvetica-Bold', 16)
    canvas.drawString(text_x, H - 12 * mm, title)

    # System name + subtitle
    canvas.setFillColor(TEAL)
    canvas.setFont('Helvetica-Bold', 8)
    canvas.drawString(text_x, H - 19 * mm, 'AEF HRM  ·  Human Resource Management System')

    if subtitle:
        canvas.setFillColor(GRAY)
        canvas.setFont('Helvetica', 7.5)
        canvas.drawString(text_x, H - 25 * mm, subtitle)

    # Date — top-right, dark
    canvas.setFillColor(GRAY)
    canvas.setFont('Helvetica', 7.5)
    canvas.drawRightString(W - 12 * mm, H - 15 * mm, date.today().strftime('%d %B %Y'))

    # ── Teal accent stripe below header ────────────────────────────
    canvas.setFillColor(TEAL)
    canvas.rect(0, H - HEADER_H - ACCENT_H, W, ACCENT_H, fill=1, stroke=0)

    # Thin darker teal line under stripe
    canvas.setFillColor(TEAL_DARK)
    canvas.rect(0, H - HEADER_H - ACCENT_H - 0.8*mm, W, 0.8*mm, fill=1, stroke=0)

    # ══════════════════════════════════════════════════
    # FOOTER — teal band (matches logo / accent color)
    # ══════════════════════════════════════════════════
    canvas.setFillColor(TEAL)
    canvas.rect(0, 0, W, FOOTER_H, fill=1, stroke=0)

    # Thin darker teal line on top of footer
    canvas.setFillColor(TEAL_DARK)
    canvas.rect(0, FOOTER_H, W, 0.8 * mm, fill=1, stroke=0)

    # Footer left — AEF HRM
    canvas.setFillColor(WHITE)
    canvas.setFont('Helvetica-Bold', 7.5)
    canvas.drawString(12 * mm, 3.5 * mm, 'AEF HRM')

    # Footer center — note
    canvas.setFillColor(colors.HexColor('#d0f0f5'))
    canvas.setFont('Helvetica', 7)
    canvas.drawCentredString(W / 2, 3.5 * mm, 'Official HR Document  ·  For Internal Use Only')

    # Footer right — page number
    canvas.setFillColor(WHITE)
    canvas.setFont('Helvetica-Bold', 7.5)
    canvas.drawRightString(W - 12 * mm, 3.5 * mm, f'Page {doc.page}')

    canvas.restoreState()


@login_required
def export_leaves_excel(request):
    """Export leave requests for the year as PDF."""
    if not _hr_required(request):
        return redirect('dashboard:home')
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Spacer
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    import io

    try:
        year = int(request.GET.get('year', date.today().year))
    except (ValueError, TypeError):
        year = date.today().year
    dept_id       = request.GET.get('department', '')
    emp_id        = request.GET.get('employee', '')
    status_filter = request.GET.get('status', '')

    records = LeaveRequest.objects.filter(
        start_date__year=year
    ).select_related('employee__user', 'employee__department', 'leave_type').order_by('-start_date')

    if status_filter:
        records = records.filter(status=status_filter)

    # Apply filters
    filter_label = f'Year {year}'
    if emp_id:
        records = records.filter(employee__pk=emp_id)
        try:
            emp_obj = Employee.objects.get(pk=emp_id)
            filter_label = f'{emp_obj.get_full_name()} — {year}'
        except Employee.DoesNotExist:
            pass
    elif dept_id:
        records = records.filter(employee__department__pk=dept_id)
        try:
            dept_obj = Department.objects.get(pk=dept_id)
            filter_label = f'{dept_obj} Department — {year}'
        except Department.DoesNotExist:
            pass

    status_map = {
        'pending': 'Pending', 'unit_head_approved': 'Unit Head Appr.',
        'manager_approved': 'Mgr Approved', 'hr_approved': 'HR Approved',
        'approved': 'Approved', 'rejected_manager': 'Rejected (Mgr)',
        'rejected_hr': 'Rejected (HR)', 'rejected_director': 'Rejected (Dir)',
        'cancelled': 'Cancelled',
    }

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            topMargin=40 * mm, bottomMargin=16 * mm,
                            leftMargin=15 * mm, rightMargin=15 * mm)

    header_row = ['#', 'Employee', 'Department', 'Leave Type', 'Start', 'End', 'Days', 'Status', 'Applied On']
    rows = [header_row]
    for i, lr in enumerate(records, 1):
        rows.append([
            str(i),
            lr.employee.get_full_name(),
            str(lr.employee.department) if lr.employee.department else '—',
            str(lr.leave_type),
            lr.start_date.strftime('%d/%m/%Y'),
            lr.end_date.strftime('%d/%m/%Y'),
            str(lr.total_days),
            status_map.get(lr.status, lr.status),
            lr.created_at.strftime('%d/%m/%Y'),
        ])

    col_widths = [8*mm, 42*mm, 38*mm, 35*mm, 22*mm, 22*mm, 12*mm, 30*mm, 22*mm]
    t = Table(rows, colWidths=col_widths, repeatRows=1)
    t.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#2db4c3')),
        ('TEXTCOLOR',  (0,0), (-1,0), colors.white),
        ('FONTNAME',   (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTSIZE',   (0,0), (-1,-1), 8),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f0fafa')]),
        ('GRID', (0,0), (-1,-1), 0.4, colors.HexColor('#d1d5db')),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 3),
    ]))

    subtitle = f'Leave Requests Report — {filter_label}  ·  Total: {len(rows)-1} records'
    doc.build([t], onFirstPage=lambda c, d: _pdf_report_header(c, d, 'Leave Report', subtitle),
              onLaterPages=lambda c, d: _pdf_report_header(c, d, 'Leave Report', subtitle))

    buf.seek(0)
    response = HttpResponse(buf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="AEF_HRM_Leaves_{year}.pdf"'
    return response


@login_required
def export_contracts_excel(request):
    """Export active contracts as PDF."""
    if not _hr_required(request):
        return redirect('dashboard:home')
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Spacer
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from contracts.models import Contract
    import io

    contract_type   = request.GET.get('type', '')
    dept_id         = request.GET.get('department', '')
    emp_id          = request.GET.get('employee', '')
    status_filter   = request.GET.get('status', '')
    expiring_filter = request.GET.get('expiring', '')

    qs = Contract.objects.select_related(
        'employee__user', 'employee__department'
    ).order_by('employee__user__last_name')

    if status_filter == 'expired':
        qs = qs.filter(status__in=['expired', 'active'], end_date__lt=date.today())
    elif status_filter in ('terminated', 'renewed'):
        qs = qs.filter(status=status_filter)
    elif expiring_filter == '30':
        from django.utils.timezone import now
        from datetime import timedelta
        cutoff = date.today() + timedelta(days=30)
        qs = qs.filter(status='active', end_date__isnull=False, end_date__lte=cutoff, end_date__gte=date.today())
    elif expiring_filter == '60':
        from django.utils.timezone import now
        from datetime import timedelta
        cutoff = date.today() + timedelta(days=60)
        qs = qs.filter(status='active', end_date__isnull=False, end_date__lte=cutoff, end_date__gte=date.today())
    else:
        qs = qs.filter(status='active')

    type_label_map = {
        'EMPLOYEE': 'Employees (CDI / CDD)',
        'INTERN':   'Interns',
        'WACS':     'WACS Staff',
    }
    if contract_type == 'EMPLOYEE':
        qs = qs.filter(contract_type__in=['CDI', 'CDD'])
        report_title = 'Contracts — Employees'
    elif contract_type in ('INTERN', 'WACS'):
        qs = qs.filter(contract_type=contract_type)
        report_title = f'Contracts — {type_label_map[contract_type]}'
    else:
        report_title = 'Contracts Report'

    filter_label = report_title
    if emp_id:
        qs = qs.filter(employee__pk=emp_id)
        try:
            emp_obj = Employee.objects.get(pk=emp_id)
            filter_label = emp_obj.get_full_name()
            report_title = f'Contracts — {emp_obj.get_full_name()}'
        except Employee.DoesNotExist:
            pass
    elif dept_id:
        qs = qs.filter(employee__department__pk=dept_id)
        try:
            dept_obj = Department.objects.get(pk=dept_id)
            filter_label = f'{dept_obj} Department'
            report_title = f'Contracts — {dept_obj}'
        except Department.DoesNotExist:
            pass

    contracts = list(qs)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            topMargin=40 * mm, bottomMargin=16 * mm,
                            leftMargin=15 * mm, rightMargin=15 * mm)

    header_row = ['#', 'Employee', 'Employee ID', 'Department', 'Type', 'Start Date', 'End Date', 'Days Left', 'Contract No.']
    rows = [header_row]
    for i, c in enumerate(contracts, 1):
        days_left = c.days_remaining
        rows.append([
            str(i),
            c.employee.get_full_name(),
            c.employee.employee_id or '—',
            str(c.employee.department) if c.employee.department else '—',
            c.contract_type,
            c.start_date.strftime('%d/%m/%Y'),
            c.end_date.strftime('%d/%m/%Y') if c.end_date else 'Open-ended',
            str(days_left) if days_left is not None else '—',
            c.contract_number or f'CON-{c.pk:04d}',
        ])

    col_widths = [8*mm, 45*mm, 25*mm, 40*mm, 18*mm, 25*mm, 25*mm, 18*mm, 30*mm]
    t = Table(rows, colWidths=col_widths, repeatRows=1)
    t.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#2db4c3')),
        ('TEXTCOLOR',  (0,0), (-1,0), colors.white),
        ('FONTNAME',   (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTSIZE',   (0,0), (-1,-1), 8),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f0fafa')]),
        ('GRID', (0,0), (-1,-1), 0.4, colors.HexColor('#d1d5db')),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 3),
    ]))

    subtitle = f'{report_title}  ·  Total: {len(rows)-1} contracts'
    doc.build([t], onFirstPage=lambda c, d: _pdf_report_header(c, d, report_title, subtitle),
              onLaterPages=lambda c, d: _pdf_report_header(c, d, report_title, subtitle))

    buf.seek(0)
    filename = f'AEF_HRM_Contracts_{contract_type or "All"}.pdf'
    response = HttpResponse(buf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@login_required
def export_discipline_excel(request):
    """Export all discipline records as PDF."""
    if not _hr_required(request):
        return redirect('dashboard:home')
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.lib.styles import getSampleStyleSheet
    from discipline.models import DisciplineRecord
    import io

    dept_id    = request.GET.get('department', '')
    emp_id     = request.GET.get('employee', '')
    type_filter = request.GET.get('type', '')

    qs = DisciplineRecord.objects.all().select_related(
        'employee__user', 'employee__department', 'issued_by'
    ).order_by('-date_issued')

    filter_label = 'All Staff'
    if emp_id:
        qs = qs.filter(employee__pk=emp_id)
        try:
            emp_obj = Employee.objects.get(pk=emp_id)
            filter_label = emp_obj.get_full_name()
        except Employee.DoesNotExist:
            pass
    elif dept_id:
        qs = qs.filter(employee__department__pk=dept_id)
        try:
            dept_obj = Department.objects.get(pk=dept_id)
            filter_label = f'{dept_obj} Department'
        except Department.DoesNotExist:
            pass

    if type_filter:
        qs = qs.filter(action_type=type_filter)
        filter_label = f'{filter_label} — {type_filter.replace("_", " ").title()}'

    records = list(qs)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            topMargin=40 * mm, bottomMargin=16 * mm,
                            leftMargin=15 * mm, rightMargin=15 * mm)

    header_row = ['#', 'Employee', 'Emp. ID', 'Department', 'Action', 'Date Issued', 'Issued By', 'Suspension Period']
    rows = [header_row]
    for i, d in enumerate(records, 1):
        susp = '—'
        if d.suspension_start and d.suspension_end:
            susp = f'{d.suspension_start.strftime("%d/%m/%Y")} – {d.suspension_end.strftime("%d/%m/%Y")}'
        rows.append([
            str(i),
            d.employee.get_full_name(),
            d.employee.employee_id or '—',
            str(d.employee.department) if d.employee.department else '—',
            d.get_action_type_display(),
            d.date_issued.strftime('%d/%m/%Y') if d.date_issued else '—',
            d.issued_by.get_full_name() if d.issued_by else '—',
            susp,
        ])

    col_widths = [8*mm, 45*mm, 22*mm, 38*mm, 35*mm, 22*mm, 40*mm, 52*mm]
    t = Table(rows, colWidths=col_widths, repeatRows=1)
    t.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#2db4c3')),
        ('TEXTCOLOR',  (0,0), (-1,0), colors.white),
        ('FONTNAME',   (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTSIZE',   (0,0), (-1,-1), 8),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#fff7ed')]),
        ('GRID', (0,0), (-1,-1), 0.4, colors.HexColor('#d1d5db')),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 3),
    ]))

    subtitle = f'Discipline Records — {filter_label}  ·  Total: {len(rows)-1} records'
    doc.build([t], onFirstPage=lambda c, d: _pdf_report_header(c, d, 'Discipline Report', subtitle),
              onLaterPages=lambda c, d: _pdf_report_header(c, d, 'Discipline Report', subtitle))

    buf.seek(0)
    response = HttpResponse(buf, content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="AEF_HRM_Discipline.pdf"'
    return response


@superuser_required_view
def export_data(request):
    """Export ALL system data as a JSON file (full backup)."""
    import json
    from django.core import serializers
    from django.contrib.auth.models import User
    from accounts.models import EmployeeDocument, OnboardingChecklist, DepartmentHistory, HealthDependant
    from leaves.models import LeaveConsultation, LeaveReversal
    from contracts.models import Contract, ContractNotification
    from discipline.models import DisciplineRecord
    from appraisals.models import AppraisalCycle, AppraisalRecord
    from payroll.models import Payslip
    from recognition.models import RecognitionProposal, RecognitionComment
    from recruitment.models import JobPosting, FormFieldConfig, ScoringCriterion, Application, ApplicationAnswer
    from dashboard.models import SystemSettings

    def _s(qs):
        return json.loads(serializers.serialize('json', qs))

    # Serialise in FK dependency order (parents before children)
    datasets = {
        # ── Core identity ────────────────────────────────────────────────
        'users':                _s(User.objects.filter(is_superuser=False)),
        'departments':          _s(Department.objects.all()),
        'employees':            _s(Employee.objects.all()),
        'employee_documents':   _s(EmployeeDocument.objects.all()),
        'onboarding_checklists':_s(OnboardingChecklist.objects.all()),
        'department_history':   _s(DepartmentHistory.objects.all()),
        'health_dependants':    _s(HealthDependant.objects.all()),
        'system_settings':      _s(SystemSettings.objects.all()),
        # ── Leave ────────────────────────────────────────────────────────
        'leave_types':          _s(LeaveType.objects.all()),
        'leave_balances':       _s(LeaveBalance.objects.all()),
        'leave_requests':       _s(LeaveRequest.objects.all()),
        'leave_consultations':  _s(LeaveConsultation.objects.all()),
        'leave_reversals':      _s(LeaveReversal.objects.all()),
        # ── Contracts ────────────────────────────────────────────────────
        'contracts':            _s(Contract.objects.all()),
        'contract_notifications':_s(ContractNotification.objects.all()),
        # ── Discipline ───────────────────────────────────────────────────
        'discipline_records':   _s(DisciplineRecord.objects.all()),
        # ── Appraisals ───────────────────────────────────────────────────
        'appraisal_cycles':     _s(AppraisalCycle.objects.all()),
        'appraisal_records':    _s(AppraisalRecord.objects.all()),
        # ── Payroll ──────────────────────────────────────────────────────
        'payslips':             _s(Payslip.objects.all()),
        # ── Recognition ──────────────────────────────────────────────────
        'recognition_proposals':_s(RecognitionProposal.objects.all()),
        'recognition_comments': _s(RecognitionComment.objects.all()),
        # ── Recruitment ──────────────────────────────────────────────────
        'job_postings':         _s(JobPosting.objects.all()),
        'form_field_configs':   _s(FormFieldConfig.objects.all()),
        'scoring_criteria':     _s(ScoringCriterion.objects.all()),
        'applications':         _s(Application.objects.all()),
        'application_answers':  _s(ApplicationAnswer.objects.all()),
    }

    export = {
        'exported_at': date.today().isoformat(),
        'version': '2.0',
        'data': datasets,
    }

    payload = json.dumps(export, indent=2, default=str)
    response = HttpResponse(payload, content_type='application/json')
    response['Content-Disposition'] = f'attachment; filename="aef-hrm_backup_{date.today()}.json"'
    return response


@superuser_required_view
def import_data(request):
    """Import data from a previously exported JSON backup (v1.0 and v2.0)."""
    from django.contrib import messages
    from django.core import serializers
    from django.db import transaction

    if request.method != 'POST':
        return redirect('dashboard:admin_settings')

    uploaded = request.FILES.get('backup_file')
    if not uploaded:
        messages.error(request, "No file uploaded.")
        return redirect('dashboard:admin_settings')

    import json
    try:
        raw = uploaded.read().decode('utf-8')
        export = json.loads(raw)
        data = export.get('data', {})
        version = export.get('version', '1.0')

        # Full ordered list for v2.0; v1.0 sections are a subset so this is safe either way
        ordered_sections = [
            'users', 'departments', 'employees',
            'employee_documents', 'onboarding_checklists', 'department_history', 'health_dependants',
            'system_settings',
            'leave_types', 'leave_balances', 'leave_requests', 'leave_consultations', 'leave_reversals',
            'contracts', 'contract_notifications',
            'discipline_records',
            'appraisal_cycles', 'appraisal_records',
            'payslips',
            'recognition_proposals', 'recognition_comments',
            'job_postings', 'form_field_configs', 'scoring_criteria', 'applications', 'application_answers',
        ]

        restored = 0
        with transaction.atomic():
            for section in ordered_sections:
                records = data.get(section, [])
                if not records:
                    continue
                json_str = json.dumps(records)
                for obj in serializers.deserialize('json', json_str):
                    obj.save()
                    restored += 1

        messages.success(
            request,
            f"Backup v{version} from {export.get('exported_at', 'unknown date')} imported successfully "
            f"({restored} records restored)."
        )
    except Exception as e:
        messages.error(request, f"Import failed: {e}")

    return redirect('dashboard:admin_settings')


@superuser_required_view
def reset_single_balance(request, pk):
    """Reset one employee's balance to 18 for the given year."""
    from django.contrib import messages
    from django.shortcuts import get_object_or_404
    if request.method != 'POST':
        return redirect('dashboard:admin_settings')
    employee = get_object_or_404(Employee, pk=pk)
    year = int(request.POST.get('year', date.today().year))
    bal, created = LeaveBalance.objects.get_or_create(
        employee=employee, year=year,
        defaults={'total_entitlement': 18}
    )
    if not created:
        bal.total_entitlement = 18
        bal.save()
    messages.success(request, f"Balance for {employee.get_full_name()} reset to 18 days ({year}).")
    return redirect(f"{request.META.get('HTTP_REFERER', '/dashboard/admin-settings/')}#balance-table")


@superuser_required_view
def adjust_entitlement(request, pk):
    """Set a custom total_entitlement for one employee for the given year."""
    from django.contrib import messages
    from django.shortcuts import get_object_or_404
    if request.method != 'POST':
        return redirect('dashboard:admin_settings')
    employee = get_object_or_404(Employee, pk=pk)
    year = int(request.POST.get('year', date.today().year))
    try:
        new_val = int(request.POST.get('entitlement', 18))
        if new_val < 0:
            raise ValueError
    except ValueError:
        messages.error(request, "Invalid entitlement value.")
        return redirect('dashboard:admin_settings')
    bal, _ = LeaveBalance.objects.get_or_create(
        employee=employee, year=year,
        defaults={'total_entitlement': new_val}
    )
    bal.total_entitlement = new_val
    bal.save()
    messages.success(request, f"Entitlement for {employee.get_full_name()} set to {new_val} days ({year}).")
    return redirect('dashboard:admin_settings')


@superuser_required_view
def bulk_set_entitlement(request):
    """Set a custom leave entitlement for ALL active employees at once."""
    if request.method != 'POST':
        return redirect('dashboard:admin_settings')
    from django.contrib import messages
    year = int(request.POST.get('year', date.today().year))
    try:
        days = int(request.POST.get('days', 18))
        if days < 0:
            raise ValueError
    except ValueError:
        messages.error(request, "Invalid number of days.")
        return redirect('dashboard:admin_settings')

    employees = Employee.objects.filter(is_active=True)
    count = 0
    for emp in employees:
        bal, _ = LeaveBalance.objects.get_or_create(
            employee=emp, year=year,
            defaults={'total_entitlement': days}
        )
        bal.total_entitlement = days
        bal.save()
        count += 1
    messages.success(request, f"Leave entitlement set to {days} days for {count} employees ({year}).")
    return redirect('dashboard:admin_settings')


@superuser_required_view
def apply_seniority_entitlements(request):
    """Auto-set each employee's leave entitlement for the given year based on years of service."""
    if request.method != 'POST':
        return redirect('dashboard:admin_settings')
    from django.contrib import messages
    year = int(request.POST.get('year', date.today().year))
    employees = Employee.objects.filter(is_active=True).select_related('user')
    updated = skipped = 0
    for emp in employees:
        days = emp.seniority_leave_entitlement()
        if days is None:
            skipped += 1
            continue
        bal, _ = LeaveBalance.objects.get_or_create(
            employee=emp, year=year,
            defaults={'total_entitlement': days}
        )
        bal.total_entitlement = days
        bal.save()
        updated += 1
    msg = f"Seniority entitlements applied for {updated} employees ({year})."
    if skipped:
        msg += f" {skipped} skipped (no hire date set)."
    messages.success(request, msg)
    return redirect('dashboard:admin_settings')


@superuser_required_view
def factory_reset_full(request):
    """
    Full factory reset: wipes ALL data except the superuser account,
    resets admin username/password to 'admin'/'admin', and forces a
    password change on next login.
    """
    from django.contrib.auth.models import User
    from django.contrib import messages
    from django.db import transaction
    from django.contrib.auth import logout

    if request.method != 'POST':
        return redirect('dashboard:admin_settings')

    confirm = request.POST.get('confirm_text', '').strip()
    if confirm != 'RESET EVERYTHING':
        messages.error(request, "Confirmation text did not match. Reset cancelled.")
        return redirect('dashboard:admin_settings')

    with transaction.atomic():
        # Delete all leave data
        LeaveRequest.objects.all().delete()
        LeaveBalance.objects.all().delete()
        LeaveType.objects.all().delete()
        # Delete all employees and their non-superuser users
        Employee.objects.all().delete()
        Department.objects.all().delete()
        User.objects.filter(is_superuser=False).delete()

        # Reset the superuser account
        admin = User.objects.filter(is_superuser=True).first()
        if admin:
            admin.username = 'admin'
            admin.first_name = ''
            admin.last_name = ''
            admin.email = ''
            admin.set_password('admin')
            admin.save()

        # Re-seed default leave types
        from leaves.views import seed_default_leave_types
        seed_default_leave_types()

    # Force logout so they must log in with the new password
    logout(request)
    messages.success(
        request,
        "Full factory reset complete. Log in with username 'admin' and password 'admin'. "
        "You will be required to change your password immediately."
    )
    return redirect('accounts:login')


@superuser_required_view
def go_live_reset(request):
    """
    Go-Live Reset: clears all test/transactional data before going live.
    KEEPS: employees, users, departments, contracts, employee documents,
           leave types, system settings.
    CLEARS: appraisals, leave requests, leave balances, discipline records,
            notifications, payslips, audit logs, login attempt logs.
    RESETS: onboarding checklists to unchecked.
    """
    from django.contrib import messages
    from django.db import transaction

    if request.method != 'POST':
        return redirect('dashboard:admin_settings')

    confirm = request.POST.get('confirm_text', '').strip()
    if confirm != 'GO LIVE':
        messages.error(request, "Confirmation text did not match. Reset cancelled.")
        return redirect('dashboard:admin_settings')

    from appraisals.models import AppraisalCycle, AppraisalRecord
    from discipline.models import DisciplineRecord
    from notifications.models import Notification
    from payroll.models import Payslip
    from dashboard.models import AuditLog
    from contracts.models import ContractNotification
    from accounts.models import OnboardingChecklist

    with transaction.atomic():
        AppraisalRecord.objects.all().delete()
        AppraisalCycle.objects.all().delete()
        LeaveRequest.objects.all().delete()
        LeaveBalance.objects.all().delete()
        DisciplineRecord.objects.all().delete()
        Notification.objects.all().delete()
        Payslip.objects.all().delete()
        AuditLog.objects.all().delete()
        ContractNotification.objects.all().delete()
        OnboardingChecklist.objects.all().update(
            issue_contract=False,
            set_leave_balance=False,
            assign_manager=False,
            profile_photo=False,
            signature_captured=False,
            credentials_sent=False,
            id_document_uploaded=False,
            notes='',
        )
        try:
            from axes.models import AccessAttempt, AccessLog
            AccessAttempt.objects.all().delete()
            AccessLog.objects.all().delete()
        except Exception:
            pass

    messages.success(
        request,
        "Go-Live Reset complete. All test data cleared. "
        "Employees, contracts, documents and departments are intact."
    )
    return redirect('dashboard:admin_settings')


@superuser_required_view
def factory_reset_soft(request):
    """
    Soft reset: deletes all leave requests, balances, discipline records, and contract data
    but keeps all user accounts, employee profiles, and departments.
    """
    from django.contrib import messages
    from django.db import transaction
    from discipline.models import DisciplineRecord
    from contracts.models import Contract, ContractNotification
    from notifications.models import Notification

    if request.method != 'POST':
        return redirect('dashboard:admin_settings')

    confirm = request.POST.get('confirm_text', '').strip()
    if confirm != 'RESET LEAVE DATA':
        messages.error(request, "Confirmation text did not match. Reset cancelled.")
        return redirect('dashboard:admin_settings')

    with transaction.atomic():
        LeaveRequest.objects.all().delete()
        LeaveBalance.objects.all().delete()
        DisciplineRecord.objects.all().delete()
        ContractNotification.objects.all().delete()
        Contract.objects.all().delete()
        Notification.objects.all().delete()

    messages.success(
        request,
        "Soft reset complete. All leave requests, balances, discipline records, contracts, and notifications have been cleared. "
        "User accounts, employee profiles, departments, and leave types are intact."
    )
    return redirect('dashboard:admin_settings')


@superuser_required_view
def factory_reset_yearend(request):
    """
    Year-End Reset: clears only leave requests and leave balances.
    Keeps all employee profiles, departments, leave types, contracts,
    discipline records, and notifications intact.
    """
    from django.contrib import messages
    from django.db import transaction

    if request.method != 'POST':
        return redirect('dashboard:admin_settings')

    confirm = request.POST.get('confirm_text', '').strip()
    if confirm != 'NEW YEAR RESET':
        messages.error(request, "Confirmation text did not match. Reset cancelled.")
        return redirect('dashboard:admin_settings')

    with transaction.atomic():
        LeaveRequest.objects.all().delete()
        LeaveBalance.objects.all().delete()

    messages.success(
        request,
        "Year-End reset complete. All leave requests and balances have been cleared. "
        "Staff, contracts, discipline records, and notifications are untouched."
    )
    return redirect('dashboard:admin_settings')


@login_required
def activity_log(request):
    """System-wide activity log — superuser only."""
    if not request.user.is_superuser:
        from django.contrib import messages as _msg
        _msg.error(request, "Access denied. System Administrator only.")
        return redirect('dashboard:home')

    from .models import AuditLog
    from django.contrib.auth import get_user_model
    from django.core.paginator import Paginator

    User = get_user_model()

    qs = AuditLog.objects.select_related('user', 'target_user').all()

    # Filters
    action_filter = request.GET.get('action', '')
    emp_filter    = request.GET.get('employee_pk', '')
    date_from     = request.GET.get('date_from', '')
    date_to       = request.GET.get('date_to', '')

    if action_filter:
        qs = qs.filter(action=action_filter)
    if emp_filter:
        qs = qs.filter(user__employee__pk=emp_filter)
    if date_from:
        qs = qs.filter(timestamp__date__gte=date_from)
    if date_to:
        qs = qs.filter(timestamp__date__lte=date_to)

    paginator = Paginator(qs, 50)
    page_obj  = paginator.get_page(request.GET.get('page', 1))

    emp_filter_name = ''
    if emp_filter:
        from accounts.models import Employee as _Emp
        try:
            emp_filter_name = _Emp.objects.get(pk=emp_filter).get_full_name()
        except _Emp.DoesNotExist:
            emp_filter = ''

    return render(request, 'dashboard/activity_log.html', {
        'page_obj':        page_obj,
        'action_choices':  AuditLog.ACTION_CHOICES,
        'action_filter':   action_filter,
        'emp_filter':      emp_filter,
        'emp_filter_name': emp_filter_name,
        'date_from':       date_from,
        'date_to':         date_to,
        'total_count':     qs.count(),
    })


@superuser_required_view
def toggle_module(request):
    """Superuser: enable/disable optional system modules."""
    if request.method != 'POST':
        return redirect('dashboard:admin_settings')
    from django.contrib import messages
    from .models import SystemSettings
    settings_obj = SystemSettings.get()
    module = request.POST.get('module')
    if module == 'payroll':
        settings_obj.payroll_enabled = not settings_obj.payroll_enabled
        settings_obj.save(update_fields=['payroll_enabled'])
        state = "enabled" if settings_obj.payroll_enabled else "disabled"
        messages.success(request, f"Payroll module {state}.")
    elif module == 'signatory':
        settings_obj.signatory_name = request.POST.get('signatory_name', '').strip()
        settings_obj.signatory_title = request.POST.get('signatory_title', '').strip()
        settings_obj.save(update_fields=['signatory_name', 'signatory_title'])
        messages.success(request, "Contract signatory updated.")
    elif module == 'auto_lock':
        if request.POST.get('save_grace'):
            try:
                grace = int(request.POST.get('auto_lock_grace_days', 60))
                settings_obj.contract_auto_lock_grace_days = max(1, grace)
                settings_obj.save(update_fields=['contract_auto_lock_grace_days'])
                messages.success(request, f"Grace period set to {settings_obj.contract_auto_lock_grace_days} days.")
            except (ValueError, TypeError):
                messages.error(request, "Invalid grace period value.")
        else:
            settings_obj.contract_auto_lock_enabled = not settings_obj.contract_auto_lock_enabled
            settings_obj.save(update_fields=['contract_auto_lock_enabled'])
            state = "enabled" if settings_obj.contract_auto_lock_enabled else "disabled"
            messages.success(request, f"Contract auto-lock {state}.")
    return redirect('dashboard:admin_settings')


@login_required
def run_auto_lock(request):
    """Superuser: run the contract auto-lock logic immediately from the browser."""
    if not request.user.is_superuser:
        from django.contrib import messages as _msg
        _msg.error(request, "Access denied.")
        return redirect('dashboard:admin_settings')
    if request.method != 'POST':
        return redirect('dashboard:admin_settings')

    from datetime import date as _date, timedelta
    from .models import SystemSettings
    from contracts.models import Contract

    ss = SystemSettings.get()
    grace_days = ss.contract_auto_lock_grace_days
    cutoff = _date.today() - timedelta(days=grace_days)

    locked_count   = 0
    unlocked_count = 0

    for emp in Employee.objects.filter(is_active=True).select_related('user'):
        contracts = emp.contracts.filter(contract_type__in=('CDD', 'INTERN', 'WACS'))
        if not contracts.exists():
            continue

        if contracts.filter(status='active').exists():
            # Has active contract — make sure account is unlocked
            if not emp.user.is_active:
                emp.user.is_active = True
                emp.user.save(update_fields=['is_active'])
                unlocked_count += 1
            continue

        latest = contracts.order_by('-end_date').first()
        if not latest or not latest.end_date:
            continue

        if latest.end_date < cutoff and emp.user.is_active:
            emp.user.is_active = False
            emp.user.save(update_fields=['is_active'])
            locked_count += 1

    from django.contrib import messages as _msg
    parts = []
    if locked_count:
        parts.append(f"{locked_count} account{'s' if locked_count != 1 else ''} locked")
    if unlocked_count:
        parts.append(f"{unlocked_count} account{'s' if unlocked_count != 1 else ''} unlocked")
    if parts:
        _msg.success(request, "Auto-lock completed: " + ", ".join(parts) + ".")
    else:
        _msg.info(request, f"Auto-lock ran — no accounts needed to be changed (grace period: {grace_days} days).")

    return redirect('dashboard:admin_settings')


@login_required
def org_chart(request):
    """Visual org chart of the reporting hierarchy."""
    employees = (
        Employee.objects
        .filter(is_active=True)
        .select_related('user', 'department', 'supervisor')
        .order_by('user__last_name')
    )

    # Build tree: supervisor_id → [direct reports]
    from collections import defaultdict
    tree = defaultdict(list)
    emp_map = {}
    for emp in employees:
        emp_map[emp.pk] = emp
        tree[emp.supervisor_id].append(emp)

    # Roots = employees with no supervisor, or whose supervisor is not an active employee
    all_ids = set(emp_map.keys())
    roots = [emp for emp in employees if emp.supervisor_id is None or emp.supervisor_id not in all_ids]

    def build_node(emp):
        return {
            'emp': emp,
            'children': [build_node(c) for c in sorted(tree.get(emp.pk, []), key=lambda e: e.user.last_name)],
        }

    def build_node2(emp, t):
        return {
            'emp': emp,
            'children': [build_node2(c, t) for c in sorted(t.get(emp.pk, []), key=lambda e: e.user.last_name)],
        }

    nodes = [build_node(r) for r in sorted(roots, key=lambda e: e.user.last_name)]

    dept_filter = request.GET.get('dept', '')
    departments = Department.objects.all().order_by('name')

    if dept_filter:
        # Filter: only show employees in this dept (rebuild tree with subset)
        filtered_emps = [e for e in employees if e.department_id and str(e.department_id) == dept_filter]
        tree2 = defaultdict(list)
        filtered_ids = {e.pk for e in filtered_emps}
        for emp in filtered_emps:
            sup_id = emp.supervisor_id if emp.supervisor_id in filtered_ids else None
            tree2[sup_id].append(emp)
        roots2 = tree2.get(None, [])
        nodes = [build_node2(r, tree2) for r in sorted(roots2, key=lambda e: e.user.last_name)]

    return render(request, 'dashboard/org_chart.html', {
        'nodes': nodes,
        'departments': departments,
        'dept_filter': dept_filter,
        'total': employees.count(),
    })


@login_required
def leave_calendar(request):
    """Monthly calendar view showing who is on approved leave each day."""
    import calendar as cal_module
    today = date.today()
    try:
        year = int(request.GET.get('year', today.year))
    except (ValueError, TypeError):
        year = today.year
    try:
        month = int(request.GET.get('month', today.month))
    except (ValueError, TypeError):
        month = today.month

    # Navigation
    if month == 1:
        prev_year, prev_month = year - 1, 12
    else:
        prev_year, prev_month = year, month - 1
    if month == 12:
        next_year, next_month = year + 1, 1
    else:
        next_year, next_month = year, month + 1

    # First and last day of month
    first_day = date(year, month, 1)
    last_day = date(year, month, cal_module.monthrange(year, month)[1])

    # All approved leaves overlapping this month
    leaves = (
        LeaveRequest.objects
        .filter(status='approved', start_date__lte=last_day, end_date__gte=first_day)
        .select_related('employee__user', 'leave_type')
        .order_by('start_date')
    )

    # Department filter
    dept_filter = request.GET.get('dept', '')
    departments = Department.objects.all().order_by('name')
    if dept_filter:
        leaves = leaves.filter(employee__department__pk=dept_filter)

    # Build day → list of leave records
    day_leaves = {}
    for leave in leaves:
        current = max(leave.start_date, first_day)
        end = min(leave.end_date, last_day)
        while current <= end:
            day_leaves.setdefault(current.day, []).append(leave)
            current += timedelta(days=1)

    # Build weeks grid
    weeks = cal_module.monthcalendar(year, month)

    return render(request, 'dashboard/leave_calendar.html', {
        'year': year,
        'month': month,
        'month_name': cal_module.month_name[month],
        'weeks': weeks,
        'day_leaves': day_leaves,
        'prev_year': prev_year,
        'prev_month': prev_month,
        'next_year': next_year,
        'next_month': next_month,
        'today': today,
        'departments': departments,
        'dept_filter': dept_filter,
    })


# ── Analytics / Reporting Dashboard ─────────────────────────────────────────
@login_required
def analytics_dashboard(request):
    """Leave usage trends and absenteeism rates — HR, CEO, superuser."""
    import json
    from datetime import date
    from django.db.models import Sum, Count, Q
    from accounts.models import Employee, Department
    from leaves.models import LeaveRequest, LeaveType

    try:
        emp = request.user.employee
    except Exception:
        emp = None
    if emp and not (emp.is_hr() or emp.is_ceo() or request.user.is_superuser):
        from django.contrib import messages as _msg
        _msg.error(request, "Access denied.")
        return redirect('dashboard:home')
    if not emp and not request.user.is_superuser:
        from django.contrib import messages as _msg
        _msg.error(request, "Access denied.")
        return redirect('dashboard:home')

    _latest_leave_year = LeaveRequest.objects.order_by('-start_date').values_list('start_date__year', flat=True).first()
    _default_year = _latest_leave_year or date.today().year
    year = int(request.GET.get('year', _default_year))
    dept_pk = request.GET.get('dept', '')

    # Base queryset: approved leaves in the selected year
    base_qs = LeaveRequest.objects.filter(
        status=LeaveRequest.STATUS_APPROVED,
        start_date__year=year,
    )
    if dept_pk:
        base_qs = base_qs.filter(employee__department__pk=dept_pk)

    # ── 1. Leave days by type ─────────────────────────────────────────────
    by_type = (
        base_qs
        .values('leave_type__name')
        .annotate(total_days=Sum('total_days'))
        .order_by('-total_days')
    )
    type_labels = [r['leave_type__name'] or 'Unknown' for r in by_type]
    type_data   = [float(r['total_days'] or 0) for r in by_type]

    # ── 2. Leave requests by department ──────────────────────────────────
    by_dept = (
        base_qs
        .values('employee__department__name')
        .annotate(count=Count('id'), days=Sum('total_days'))
        .order_by('-days')
    )
    dept_labels = [r['employee__department__name'] or 'No Dept' for r in by_dept]
    dept_days   = [float(r['days'] or 0) for r in by_dept]
    dept_counts = [r['count'] for r in by_dept]

    # ── 3. Monthly trend (all statuses → submitted requests per month) ─
    monthly_qs = LeaveRequest.objects.filter(start_date__year=year)
    if dept_pk:
        monthly_qs = monthly_qs.filter(employee__department__pk=dept_pk)
    monthly_raw = (
        monthly_qs
        .values('start_date__month')
        .annotate(count=Count('id'))
        .order_by('start_date__month')
    )
    month_map = {r['start_date__month']: r['count'] for r in monthly_raw}
    month_labels = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
    month_data   = [month_map.get(i, 0) for i in range(1, 13)]

    # ── 4. Absenteeism rate by department (sick leave days) ───────────
    sick_types = LeaveType.objects.filter(
        Q(name__icontains='sick') | Q(name__icontains='medical') | Q(name__icontains='ill')
    ).values_list('id', flat=True)

    sick_qs = base_qs.filter(leave_type__in=sick_types)
    sick_by_dept = (
        sick_qs
        .values('employee__department__name')
        .annotate(sick_days=Sum('total_days'))
        .order_by('-sick_days')
    )

    # Total active employees per dept for absenteeism rate
    emp_counts = {
        d['department__name']: d['cnt']
        for d in Employee.objects.filter(is_active=True).values('department__name').annotate(cnt=Count('id'))
    }
    sick_dept_labels = [r['employee__department__name'] or 'No Dept' for r in sick_by_dept]
    sick_dept_data   = [float(r['sick_days'] or 0) for r in sick_by_dept]

    # working days in the year (Mon–Fri)
    import calendar
    total_working_days = 0
    for m in range(1, 13):
        for day in range(1, calendar.monthrange(year, m)[1] + 1):
            if date(year, m, day).weekday() < 5:
                total_working_days += 1

    absenteeism_rate = []
    for label, sick_days in zip(sick_dept_labels, sick_dept_data):
        n_emp = emp_counts.get(label, 1)
        possible = n_emp * total_working_days
        rate = round((sick_days / possible) * 100, 2) if possible else 0
        absenteeism_rate.append(rate)

    # ── 5. Summary cards ─────────────────────────────────────────────
    all_year = LeaveRequest.objects.filter(start_date__year=year)
    if dept_pk:
        all_year = all_year.filter(employee__department__pk=dept_pk)

    total_approved = all_year.filter(status=LeaveRequest.STATUS_APPROVED).count()
    total_pending  = all_year.filter(status__in=[
        LeaveRequest.STATUS_PENDING,
        LeaveRequest.STATUS_MANAGER_APPROVED,
        LeaveRequest.STATUS_HR_APPROVED,
        LeaveRequest.STATUS_UNIT_HEAD_APPROVED,
        LeaveRequest.STATUS_NURSE_SUPT_APPROVED,
    ]).count()
    total_rejected = all_year.filter(status__in=[
        LeaveRequest.STATUS_REJECTED_MANAGER,
        LeaveRequest.STATUS_REJECTED_HR,
        LeaveRequest.STATUS_REJECTED_DIRECTOR,
        LeaveRequest.STATUS_REJECTED_UNIT_HEAD,
        LeaveRequest.STATUS_REJECTED_NURSE_SUPT,
    ]).count()
    total_cancelled = all_year.filter(status=LeaveRequest.STATUS_CANCELLED).count()

    # ── 6. Approval turnaround time (avg days from submit to final approval) ──
    from django.db.models import F, Avg, ExpressionWrapper, DurationField
    approved_with_dates = base_qs.filter(
        director_action_date__isnull=False,
    ).annotate(
        turnaround=ExpressionWrapper(
            F('director_action_date') - F('created_at'),
            output_field=DurationField()
        )
    )
    avg_turnaround = approved_with_dates.aggregate(avg=Avg('turnaround'))['avg']
    avg_turnaround_days = round(avg_turnaround.total_seconds() / 86400, 1) if avg_turnaround else None

    # ── 7. Leave pattern detection (Monday/Friday clustering) ─────────
    approved_leaves = base_qs.select_related('employee')
    mon_fri_count = 0
    total_leave_count = approved_leaves.count()
    for lr in approved_leaves.only('start_date', 'end_date'):
        if lr.start_date.weekday() == 0 or lr.end_date.weekday() == 4:
            mon_fri_count += 1
    mon_fri_pct = round((mon_fri_count / total_leave_count) * 100, 1) if total_leave_count else 0

    # ── 8. Top leave takers ──────────────────────────────────────────
    top_takers = (
        base_qs.filter(leave_type__is_deductible=True)
        .values('employee__user__first_name', 'employee__user__last_name',
                'employee__department__name', 'employee__pk')
        .annotate(total=Sum('total_days'))
        .order_by('-total')[:10]
    )

    # ── 9. Department overlap alerts (any day with >50% dept absent) ──
    from collections import defaultdict
    overlap_alerts = []
    dept_emp_counts = {
        d['department__name']: d['cnt']
        for d in Employee.objects.filter(is_active=True).values('department__name').annotate(cnt=Count('id'))
        if d['department__name']
    }
    # Check current month ± 1 month for overlap
    today = date.today()
    check_start = today.replace(day=1)
    check_end = (check_start + timedelta(days=62)).replace(day=1) - timedelta(days=1)
    overlap_leaves = LeaveRequest.objects.filter(
        status=LeaveRequest.STATUS_APPROVED,
        start_date__lte=check_end,
        end_date__gte=check_start,
    ).select_related('employee__department')
    # Build day-by-day department absence counts
    dept_day_counts = defaultdict(lambda: defaultdict(int))
    for lr in overlap_leaves:
        if not lr.employee.department:
            continue
        dept_name = lr.employee.department.name
        d = max(lr.start_date, check_start)
        end = min(lr.end_date, check_end)
        while d <= end:
            if d.weekday() < 5:
                dept_day_counts[dept_name][d] += 1
            d += timedelta(days=1)
    for dept_name, day_map in dept_day_counts.items():
        total_emp = dept_emp_counts.get(dept_name, 0)
        if total_emp < 2:
            continue
        for d, absent_count in day_map.items():
            pct = round((absent_count / total_emp) * 100)
            if pct >= 50:
                overlap_alerts.append({
                    'department': dept_name,
                    'date': d,
                    'absent': absent_count,
                    'total': total_emp,
                    'pct': pct,
                })
    overlap_alerts.sort(key=lambda x: x['date'])

    departments = Department.objects.all().order_by('name')
    _earliest_leave = LeaveRequest.objects.order_by('start_date').values_list('start_date__year', flat=True).first()
    _start_year = min(_earliest_leave or date.today().year, date.today().year)
    available_years = list(range(date.today().year, _start_year - 1, -1))

    return render(request, 'dashboard/analytics.html', {
        'year': year,
        'dept_pk': dept_pk,
        'departments': departments,
        'available_years': available_years,
        # Summary
        'total_approved': total_approved,
        'total_pending': total_pending,
        'total_rejected': total_rejected,
        'total_cancelled': total_cancelled,
        # Charts (JSON)
        'type_labels_json':       json.dumps(type_labels),
        'type_data_json':         json.dumps(type_data),
        'dept_labels_json':       json.dumps(dept_labels),
        'dept_days_json':         json.dumps(dept_days),
        'dept_counts_json':       json.dumps(dept_counts),
        'month_labels_json':      json.dumps(month_labels),
        'month_data_json':        json.dumps(month_data),
        'sick_dept_labels_json':  json.dumps(sick_dept_labels),
        'sick_dept_data_json':    json.dumps(sick_dept_data),
        'absenteeism_rate_json':  json.dumps(absenteeism_rate),
        # Workforce insights
        'avg_turnaround_days':    avg_turnaround_days,
        'mon_fri_pct':            mon_fri_pct,
        'mon_fri_count':          mon_fri_count,
        'total_leave_count':      total_leave_count,
        'top_takers':             top_takers,
        'overlap_alerts':         overlap_alerts,
    })

# ── Discipline Analytics Dashboard ───────────────────────────────────────────
@login_required
def discipline_analytics(request):
    import json
    from datetime import date
    from django.db.models import Count
    from discipline.models import DisciplineRecord
    from accounts.models import Department

    emp = request.user.employee
    if not (emp.is_hr() or emp.is_ceo() or request.user.is_superuser or emp.role == 'admin_director'):
        from django.contrib import messages as _msg
        _msg.error(request, "Access denied.")
        return redirect('dashboard:home')

    _latest_disc_year = DisciplineRecord.objects.filter(is_proposal=False).order_by('-date_issued').values_list('date_issued__year', flat=True).first()
    _default_year = _latest_disc_year or date.today().year
    year    = int(request.GET.get('year', _default_year))
    dept_pk = request.GET.get('dept', '')

    base_qs = DisciplineRecord.objects.filter(is_proposal=False, date_issued__year=year)
    if dept_pk:
        base_qs = base_qs.filter(employee__department__pk=dept_pk)

    # By action type
    by_type  = base_qs.values('action_type').annotate(count=Count('id')).order_by('-count')
    type_map = dict(DisciplineRecord.ACTION_CHOICES)
    type_labels = [type_map.get(r['action_type'], r['action_type']) for r in by_type]
    type_data   = [r['count'] for r in by_type]

    # Monthly trend
    monthly   = base_qs.values('date_issued__month').annotate(count=Count('id')).order_by('date_issued__month')
    mmap      = {r['date_issued__month']: r['count'] for r in monthly}
    mlabels   = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
    mdata     = [mmap.get(i, 0) for i in range(1, 13)]

    # By department
    by_dept     = base_qs.values('employee__department__name').annotate(count=Count('id')).order_by('-count')
    dept_labels = [r['employee__department__name'] or 'No Dept' for r in by_dept]
    dept_data   = [r['count'] for r in by_dept]

    # Top 5 employees
    top = (
        base_qs.values('employee__user__first_name', 'employee__user__last_name')
        .annotate(count=Count('id')).order_by('-count')[:5]
    )
    top_labels = [r['employee__user__first_name'] + ' ' + r['employee__user__last_name'] for r in top]
    top_data   = [r['count'] for r in top]

    # Severity counts
    sev = {r['action_type']: r['count'] for r in base_qs.values('action_type').annotate(count=Count('id'))}

    departments     = Department.objects.all().order_by('name')
    _earliest_disc = DisciplineRecord.objects.filter(is_proposal=False).order_by('date_issued').values_list('date_issued__year', flat=True).first()
    _start_year = min(_earliest_disc or date.today().year, date.today().year)
    available_years = list(range(date.today().year, _start_year - 1, -1))

    # Status distribution
    by_status = base_qs.values('status').annotate(count=Count('id')).order_by('-count')
    status_map = dict(DisciplineRecord.STATUS_CHOICES)
    status_labels = [status_map.get(r['status'], r['status']) for r in by_status]
    status_data = [r['count'] for r in by_status]

    # Appeals & Grievances counts
    from discipline.models import DisciplineAppeal, Grievance
    appeals_count = DisciplineAppeal.objects.filter(submitted_at__year=year).count()
    appeals_upheld = DisciplineAppeal.objects.filter(submitted_at__year=year, status='upheld').count()
    grievances_count = Grievance.objects.filter(submitted_at__year=year).count()
    grievances_resolved = Grievance.objects.filter(submitted_at__year=year, status='resolved').count()

    return render(request, 'dashboard/discipline_analytics.html', {
        'year': year, 'dept_pk': dept_pk,
        'departments': departments, 'available_years': available_years,
        'total':      base_qs.count(),
        'verbal':     sev.get('verbal_warning', 0),
        'caution':    sev.get('written_caution', 0),
        'final':      sev.get('final_warning', 0),
        'suspension': sev.get('suspension', 0),
        'dismissal':  sev.get('dismissal', 0),
        'system_count': base_qs.filter(is_system_generated=True).count(),
        'human_count':  base_qs.filter(is_system_generated=False).count(),
        'open_count': base_qs.filter(status='open').count(),
        'resolved_count': base_qs.filter(status__in=['resolved', 'closed']).count(),
        'appeals_count': appeals_count,
        'appeals_upheld': appeals_upheld,
        'grievances_count': grievances_count,
        'grievances_resolved': grievances_resolved,
        'type_labels_json':    json.dumps(type_labels),
        'type_data_json':      json.dumps(type_data),
        'month_labels_json':   json.dumps(mlabels),
        'month_data_json':     json.dumps(mdata),
        'dept_labels_json':    json.dumps(dept_labels),
        'dept_data_json':      json.dumps(dept_data),
        'top_emp_labels_json': json.dumps(top_labels),
        'top_emp_data_json':   json.dumps(top_data),
        'status_labels_json':  json.dumps(status_labels),
        'status_data_json':    json.dumps(status_data),
    })


# ── Payroll Analytics Dashboard ───────────────────────────────────────────────
@login_required
def payroll_analytics(request):
    import json
    from datetime import date
    from django.db.models import Count
    from payroll.models import Payslip
    from accounts.models import Employee, Department

    emp = request.user.employee
    if not (emp.is_hr() or emp.is_ceo() or request.user.is_superuser):
        from django.contrib import messages as _msg
        _msg.error(request, "Access denied.")
        return redirect('dashboard:home')

    _latest = Payslip.objects.order_by('-period_year', '-period_month').values('period_year', 'period_month').first()
    _default_year  = _latest['period_year']  if _latest else date.today().year
    _default_month = _latest['period_month'] if _latest else date.today().month
    year      = int(request.GET.get('year',  _default_year))
    sel_month = int(request.GET.get('month', _default_month))
    dept_pk   = request.GET.get('dept', '')

    active_qs = Employee.objects.filter(is_active=True)
    if dept_pk:
        active_qs = active_qs.filter(department__pk=dept_pk)
    total_active = active_qs.count()

    # Monthly coverage
    monthly_qs = Payslip.objects.filter(period_year=year).values('period_month').annotate(count=Count('id')).order_by('period_month')
    mmap        = {r['period_month']: r['count'] for r in monthly_qs}
    mlabels     = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
    mdata       = [mmap.get(i, 0) for i in range(1, 13)]
    cov_pct     = [round(mmap.get(i, 0) / total_active * 100, 1) if total_active else 0 for i in range(1, 13)]

    # Dept coverage for selected month
    depts = Department.objects.all().order_by('name')
    dept_coverage = []
    for d in depts:
        ec = Employee.objects.filter(is_active=True, department=d).count()
        sc = Payslip.objects.filter(period_year=year, period_month=sel_month, employee__department=d, employee__is_active=True).count()
        dept_coverage.append({'dept': d.name, 'emp': ec, 'slips': sc, 'pct': round(sc / ec * 100, 1) if ec else 0})

    dcov_labels = [d['dept'] for d in dept_coverage]
    dcov_data   = [d['pct']  for d in dept_coverage]

    # Missing employees
    have_ids   = Payslip.objects.filter(period_year=year, period_month=sel_month).values_list('employee_id', flat=True)
    missing_qs = active_qs.exclude(pk__in=have_ids).select_related('user', 'department')

    month_slips   = Payslip.objects.filter(period_year=year, period_month=sel_month).count()
    sel_cov_pct   = round(month_slips / total_active * 100, 1) if total_active else 0
    month_name_map = {i: n for i, n in enumerate(mlabels, 1)}

    _earliest_payslip = Payslip.objects.order_by('period_year').values_list('period_year', flat=True).first()
    _start_year = min(_earliest_payslip or date.today().year, date.today().year)
    available_years = list(range(date.today().year, _start_year - 1, -1))

    return render(request, 'dashboard/payroll_analytics.html', {
        'year': year, 'sel_month': sel_month,
        'sel_month_name': month_name_map.get(sel_month, ''),
        'dept_pk': dept_pk, 'departments': depts,
        'available_years': available_years,
        'month_choices': list(enumerate(mlabels, 1)),
        'total_active': total_active,
        'month_slips': month_slips,
        'month_coverage_pct': sel_cov_pct,
        'missing_count': missing_qs.count(),
        'missing_employees': missing_qs[:50],
        'dept_coverage': dept_coverage,
        'month_labels_json':    json.dumps(mlabels),
        'month_data_json':      json.dumps(mdata),
        'coverage_pct_json':    json.dumps(cov_pct),
        'dept_cov_labels_json': json.dumps(dcov_labels),
        'dept_cov_data_json':   json.dumps(dcov_data),
    })


@login_required
def absent_today(request):
    """HR/Director: list of all employees on approved leave today."""
    from django.contrib import messages
    from accounts.models import Employee as Emp
    try:
        viewer = request.user.employee
    except Exception:
        viewer = None
    if not viewer or (not viewer.is_hr() and not viewer.is_director() and not viewer.is_ceo() and not request.user.is_superuser):
        messages.error(request, "Access denied.")
        return redirect('dashboard:home')

    today = date.today()
    on_leave = LeaveRequest.objects.filter(
        status='approved',
        start_date__lte=today,
        end_date__gte=today,
    ).select_related(
        'employee__user', 'employee__department', 'leave_type', 'backup_employee__user'
    ).order_by('employee__department__name', 'employee__user__last_name')

    from accounts.models import Department
    dept_filter = request.GET.get('dept', '')
    if dept_filter:
        on_leave = on_leave.filter(employee__department_id=dept_filter)

    dept_ids = LeaveRequest.objects.filter(
        status='approved',
        start_date__lte=today,
        end_date__gte=today,
    ).values_list('employee__department_id', flat=True).distinct()
    departments = Department.objects.filter(pk__in=dept_ids).order_by('name')

    return render(request, 'dashboard/absent_today.html', {
        'on_leave': on_leave,
        'today': today,
        'dept_filter': dept_filter,
        'departments': departments,
    })

