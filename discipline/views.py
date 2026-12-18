from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import models
from django.db.models import Q, F
from django.urls import reverse
from django.utils import timezone
from datetime import date

from accounts.models import Employee
from .models import (
    DisciplineRecord, DisciplineDocument, DisciplineInvestigation,
    DisciplineAppeal, CorrectiveAction, DisciplineComment, Grievance,
)


def _save_discipline_docs(record, files, user):
    """Save multiple uploaded files as DisciplineDocument instances."""
    for f in files:
        DisciplineDocument.objects.create(record=record, file=f, uploaded_by=user)


def _notify_discipline_hierarchy(record, issuer_user, issuer_name, short_reason):
    """Notify the full management hierarchy when a discipline notice is formally issued."""
    from notifications.utils import notify
    action_label = record.get_action_type_display()
    detail_url   = reverse('discipline:detail', kwargs={'pk': record.pk})
    target       = record.employee
    notified     = {issuer_user.pk}  # never re-notify the issuer

    def _send(user, title, message):
        if user and user.pk not in notified:
            notified.add(user.pk)
            notify(user, title=title, message=message, notification_type='discipline', url=detail_url)

    # 1. Employee
    _send(target.user,
          f'Discipline Notice: {action_label}',
          f'A {action_label} has been issued to you by {issuer_name}. Reason: {short_reason}. Contact HR if you have questions.')

    # 2. Supervisor / Line Manager
    if target.supervisor:
        _send(target.supervisor.user,
              f'Discipline Issued — {target.get_full_name()}',
              f'{issuer_name} has issued a {action_label} to your subordinate {target.get_full_name()}. Reason: {short_reason}.')

    # 3. Unit Head
    if target.unit_head:
        _send(target.unit_head.user,
              f'Discipline Issued — {target.get_full_name()}',
              f'{issuer_name} has issued a {action_label} to {target.get_full_name()} in your unit. Reason: {short_reason}.')

    # 4. Nurse Superintendent
    if target.nurse_superintendent:
        _send(target.nurse_superintendent.user,
              f'Discipline Issued — {target.get_full_name()}',
              f'{issuer_name} has issued a {action_label} to {target.get_full_name()}. Reason: {short_reason}.')

    # 5. HR staff
    for hr in Employee.objects.filter(role='hr', is_active=True).select_related('user'):
        _send(hr.user,
              f'Discipline Issued — {target.get_full_name()}',
              f'{issuer_name} issued a {action_label} to {target.get_full_name()}. Reason: {short_reason}.')

    # 6. Admin Director(s)
    for ad in Employee.objects.filter(role='admin_director', is_active=True).select_related('user'):
        _send(ad.user,
              f'Discipline Issued — {target.get_full_name()}',
              f'{issuer_name} issued a {action_label} to {target.get_full_name()}. Reason: {short_reason}.')

    # 7. CEO
    for ceo in Employee.objects.filter(role='ceo', is_active=True).select_related('user'):
        _send(ceo.user,
              f'Discipline Issued — {target.get_full_name()}',
              f'{issuer_name} issued a {action_label} to {target.get_full_name()}. Reason: {short_reason}.')


def _process_pending_dismissals():
    """Deactivate Django User accounts of dismissed employees past their 14-day window."""
    try:
        from datetime import timedelta
        cutoff = date.today() - timedelta(days=14)
        from accounts.models import Employee as _Emp
        pending = _Emp.objects.filter(
            dismissal_date__lte=cutoff,
            user__is_active=True,
        ).select_related('user')
        for emp in pending:
            emp.user.is_active = False
            emp.user.save(update_fields=['is_active'])
    except Exception:
        pass


def get_employee(request):
    try:
        return request.user.employee
    except Employee.DoesNotExist:
        return None


# ── Permission helpers ──────────────────────────────────────────────────────

def can_issue_formally(emp, is_super):
    """HR, Admin Director, CEO, and Superuser can formally issue discipline notices."""
    if is_super:
        return True
    if emp is None:
        return False
    return emp.is_hr() or emp.role == 'admin_director' or emp.is_ceo()


def is_proposal_only_role(emp):
    """Manager, Unit Head, Finance Director, and Nurse Superintendent can only submit verbal-warning proposals to HR."""
    if emp is None:
        return False
    return emp.role in ('manager', 'unit_head', 'finance_director', 'nurse_superintendent')


def can_access_issue_form(emp, is_super):
    """Any role that may use the issue/propose form."""
    if is_super:
        return True
    if emp is None:
        return False
    return (
        emp.is_hr()
        or emp.role == 'admin_director'
        or emp.is_ceo()
        or is_proposal_only_role(emp)
    )


def can_view_discipline(emp, is_super):
    """HR, Admin Director, CEO, Manager, Unit Head, Finance Director, and Superuser can view records."""
    if is_super:
        return True
    if emp is None:
        return False
    return (
        emp.is_hr()
        or emp.role == 'admin_director'
        or emp.is_ceo()
        or is_proposal_only_role(emp)
    )


def is_hr_or_above(emp, is_super):
    if is_super:
        return True
    if emp is None:
        return False
    return emp.is_hr() or emp.role == 'admin_director'


def can_manage_record_documents(record, user, emp=None):
    """Return whether a user may add evidence to this specific case."""
    if user.is_superuser:
        return True
    if emp is None:
        try:
            emp = user.employee
        except Employee.DoesNotExist:
            return False
    if emp.is_hr() or emp.role == 'admin_director' or emp.is_ceo():
        return True
    # Proposal-only roles may add evidence only to the case they submitted.
    return is_proposal_only_role(emp) and record.is_proposal and record.issued_by_id == user.id


# ── Views ───────────────────────────────────────────────────────────────────

@login_required
def my_discipline_notices(request):
    """Employee's personal discipline record — shows only formally-issued (non-proposal) records."""
    emp = get_employee(request)
    if not emp:
        messages.error(request, "Employee profile not found.")
        return redirect('dashboard:home')

    notices = DisciplineRecord.objects.filter(
        employee=emp, is_proposal=False
    ).select_related('issued_by').order_by('-date_issued')

    return render(request, 'discipline/my_notices.html', {
        'notices': notices,
        'employee': emp,
    })


@login_required
def issue_discipline(request):
    emp = get_employee(request)
    is_super = request.user.is_superuser

    if not can_access_issue_form(emp, is_super):
        messages.error(request, "You do not have permission to issue or propose discipline notices.")
        return redirect('dashboard:home')

    # Classify issuer
    _formal = can_issue_formally(emp, is_super)
    _proposal_only = is_proposal_only_role(emp)
    # CEO and Admin Director can choose formal or proposal
    _can_choose = emp and emp.role in ('admin_director', 'ceo') and not is_super

    # Determine which employees this issuer can see
    if is_super or (emp and (emp.is_hr() or emp.role == 'admin_director' or emp.is_ceo())):
        employees = Employee.objects.filter(is_active=True).select_related('user', 'department').order_by('user__last_name')
    elif emp and emp.is_manager():
        employees = emp.subordinates.filter(is_active=True).select_related('user', 'department').order_by('user__last_name')
    elif emp and emp.role == 'unit_head':
        employees = emp.unit_head_of.filter(is_active=True).select_related('user', 'department').order_by('user__last_name')
    elif emp and emp.role == 'finance_director':
        employees = Employee.objects.filter(is_active=True).select_related('user', 'department').order_by('user__last_name')
    else:
        employees = Employee.objects.none()

    # Pre-fill support (from Step 4 "Issue Final Discipline" on detail page)
    prefill_employee = request.GET.get('prefill_employee', '')
    prefill_type = request.GET.get('prefill_type', '')
    # These are populated on POST error so the form restores its previous state
    posted_action_type = ''
    posted_suspension_start = ''
    posted_suspension_end = ''
    posted_suspension_resume_date = ''
    posted_reason = ''

    # Available action types
    all_types = DisciplineRecord.ACTION_CHOICES
    if _proposal_only:
        available_types = [(k, v) for k, v in all_types if k == 'verbal_warning']
    else:
        available_types = all_types

    if request.method == 'POST':
        employee_id = request.POST.get('employee')
        action_type = request.POST.get('action_type')
        reason = request.POST.get('reason', '').strip()
        notes = request.POST.get('notes', '').strip()
        suspension_start = request.POST.get('suspension_start') or None
        suspension_end = request.POST.get('suspension_end') or None
        suspension_resume_date = request.POST.get('suspension_resume_date') or None
        documents = request.FILES.getlist('documents')
        proposal_note = request.POST.get('proposal_note', '').strip()
        submit_as_proposal = request.POST.get('submit_as_proposal') == '1'

        # Determine if this submission becomes a proposal
        if _proposal_only:
            is_prop = True
        elif _can_choose:
            is_prop = submit_as_proposal
        else:
            is_prop = False  # HR / superuser always formal

        # Validate
        errors = []
        if not employee_id:
            errors.append("Please select an employee.")
        if not action_type:
            errors.append("Please select a discipline type.")
        if not reason:
            errors.append("Reason is required.")
        if _proposal_only and action_type != 'verbal_warning':
            errors.append("You may only propose a Verbal Warning. Other discipline types must go through HR.")
        if action_type == 'suspension' and not is_prop:
            if not suspension_start:
                errors.append("Please provide the suspension start date.")
            if not suspension_end:
                errors.append("Please provide the suspension end date.")

        if errors:
            for e in errors:
                messages.error(request, e)
            # Restore posted values so the form doesn't reset on error
            posted_action_type = action_type or ''
            posted_suspension_start = suspension_start or ''
            posted_suspension_end = suspension_end or ''
            posted_suspension_resume_date = suspension_resume_date or ''
            posted_reason = reason
        else:
            try:
                target_employee = employees.get(pk=employee_id)
            except Employee.DoesNotExist:
                messages.error(request, "Invalid employee selected.")
                return redirect('discipline:issue')

            record = DisciplineRecord(
                employee=target_employee,
                action_type=action_type,
                issued_by=request.user,
                reason=reason,
                notes=notes,
                is_proposal=is_prop,
                proposal_note=proposal_note,
            )
            if action_type == 'suspension' and suspension_start:
                record.suspension_start = suspension_start
            if action_type == 'suspension' and suspension_end:
                record.suspension_end = suspension_end
            if action_type == 'suspension' and suspension_resume_date:
                record.suspension_resume_date = suspension_resume_date
            # Directly issued by HR/CEO/Director — mark review chain complete immediately
            if not is_prop:
                record.hr_proposed_sanction = 'no_further_action'
                record.director_proposed_sanction = 'no_further_action'

            record.save()
            _save_discipline_docs(record, documents, request.user)

            from notifications.utils import notify
            issuer_name = request.user.get_full_name() or request.user.username

            if is_prop:
                # Notify HR staff of the proposal
                hr_staff = Employee.objects.filter(role='hr', is_active=True).select_related('user')
                for hr_emp in hr_staff:
                    notify(
                        hr_emp.user,
                        title=f'Discipline Proposal: {record.get_action_type_display()} — {target_employee.get_full_name()}',
                        message=(
                            f"{issuer_name} has submitted a {record.get_action_type_display()} proposal "
                            f"for {target_employee.get_full_name()}. "
                            f"Please review and formally execute if appropriate."
                        ),
                        notification_type='discipline',
                        url=reverse('discipline:detail', kwargs={'pk': record.pk}),
                    )
                from dashboard.models import AuditLog
                AuditLog.log(
                    request, AuditLog.ACTION_DISCIPLINE,
                    f'Discipline proposal ({record.get_action_type_display()}) submitted for '
                    f'{target_employee.get_full_name()}. Forwarded to HR for execution.',
                    target_user=target_employee.user,
                )
                messages.success(
                    request,
                    f"Proposal submitted. HR has been notified to review and formally execute the "
                    f"{record.get_action_type_display()} for {target_employee.get_full_name()}."
                )
            else:
                # Formal notice — notify full hierarchy
                _notify_discipline_hierarchy(record, request.user, issuer_name, reason[:120])

                if action_type == 'dismissal':
                    from datetime import timedelta
                    target_employee.dismissal_date = date.today()
                    target_employee.save(update_fields=['dismissal_date'])
                    messages.warning(
                        request,
                        f"DISMISSAL issued for {target_employee.get_full_name()}. "
                        f"HR and Admin must manually deactivate this employee's account."
                    )

                from dashboard.models import AuditLog
                AuditLog.log(
                    request, AuditLog.ACTION_DISCIPLINE,
                    f'{record.get_action_type_display()} formally issued to '
                    f'{target_employee.get_full_name()}. Reason: {reason[:100]}.',
                    target_user=target_employee.user,
                )
                messages.success(
                    request,
                    f"{record.get_action_type_display()} issued to {target_employee.get_full_name()} successfully."
                )

            return redirect('discipline:detail', pk=record.pk)

    from accounts.models import Department
    departments = Department.objects.all().order_by('name')

    return render(request, 'discipline/issue_form.html', {
        'employees': employees,
        'available_types': available_types,
        'is_proposal_only': _proposal_only,
        'can_choose': _can_choose,
        'is_formal_only': _formal and not _can_choose,
        'departments': departments,
        'prefill_employee': prefill_employee,
        'prefill_type': prefill_type or posted_action_type,
        'posted_suspension_start': posted_suspension_start,
        'posted_suspension_end': posted_suspension_end,
        'posted_suspension_resume_date': posted_suspension_resume_date,
        'posted_reason': posted_reason,
    })


@login_required
def execute_proposal(request, pk):
    """HR formally executes a discipline proposal — makes it a real notice visible to the employee."""
    emp = get_employee(request)
    is_super = request.user.is_superuser

    if not (is_super or (emp and emp.is_hr())):
        messages.error(request, "Only HR can formally execute discipline proposals.")
        return redirect('discipline:list')

    record = get_object_or_404(DisciplineRecord, pk=pk, is_proposal=True)

    if request.method == 'POST':
        suspension_start = request.POST.get('suspension_start') or None
        suspension_end = request.POST.get('suspension_end') or None

        if record.action_type == 'suspension' and not record.suspension_start and not suspension_start:
            messages.error(request, "Please provide the suspension start date to execute this notice.")
            return redirect('discipline:detail', pk=pk)

        suspension_resume_date = request.POST.get('suspension_resume_date') or None
        if suspension_start and not record.suspension_start:
            record.suspension_start = suspension_start
        if suspension_end and not record.suspension_end:
            record.suspension_end = suspension_end
        if suspension_resume_date and not record.suspension_resume_date:
            record.suspension_resume_date = suspension_resume_date

        record.is_proposal = False
        record.issued_by = request.user  # HR becomes the formal issuer
        record.date_issued = date.today()
        # If HR is executing without a prior HR review step, mark HR review complete
        if not record.hr_proposed_sanction:
            record.hr_proposed_sanction = 'no_further_action'
        record.save()

        if record.action_type == 'dismissal':
            from datetime import timedelta
            record.employee.dismissal_date = date.today()
            record.employee.save(update_fields=['dismissal_date'])

        issuer_name = request.user.get_full_name() or request.user.username
        _notify_discipline_hierarchy(record, request.user, issuer_name, record.reason[:120])

        from dashboard.models import AuditLog
        AuditLog.log(
            request, AuditLog.ACTION_DISCIPLINE,
            f'Discipline proposal executed: {record.get_action_type_display()} formally issued to '
            f'{record.employee.get_full_name()} on {date.today().strftime("%d %b %Y")}.',
            target_user=record.employee.user,
        )
        messages.success(
            request,
            f"Proposal executed. {record.get_action_type_display()} formally issued to "
            f"{record.employee.get_full_name()} on {date.today().strftime('%d %b %Y')}."
        )

    return redirect('discipline:detail', pk=pk)


@login_required
def discipline_list(request):
    emp = get_employee(request)
    is_super = request.user.is_superuser

    is_privileged = is_super or (emp and (emp.is_hr() or emp.role == 'admin_director' or emp.is_ceo()))
    is_submitter = emp and is_proposal_only_role(emp)

    if not (is_privileged or is_submitter):
        return redirect('discipline:my_notices')

    # Build queryset
    if is_privileged:
        records = DisciplineRecord.objects.filter(is_proposal=False).select_related(
            'employee__user', 'employee__department', 'issued_by'
        )
        proposals = DisciplineRecord.objects.filter(is_proposal=True).select_related(
            'employee__user', 'employee__department', 'issued_by'
        )
    elif is_submitter:
        records = DisciplineRecord.objects.filter(
            issued_by=request.user, is_proposal=False
        ).select_related('employee__user', 'employee__department', 'issued_by')
        proposals = DisciplineRecord.objects.filter(
            issued_by=request.user, is_proposal=True
        ).select_related('employee__user', 'employee__department', 'issued_by')
    else:
        records = DisciplineRecord.objects.none()
        proposals = DisciplineRecord.objects.none()

    # Filters
    type_filter = request.GET.get('type', '')
    if type_filter:
        records = records.filter(action_type=type_filter)

    status_filter = request.GET.get('status', '')
    if status_filter:
        records = records.filter(status=status_filter)

    dept_filter = request.GET.get('dept', '')
    if dept_filter and is_privileged:
        records = records.filter(employee__department_id=dept_filter)

    emp_filter = request.GET.get('employee', '')
    if emp_filter and is_privileged:
        records = records.filter(employee_id=emp_filter)

    name_filter = request.GET.get('name', '').strip()
    if name_filter and is_privileged:
        records = records.filter(
            Q(employee__user__first_name__icontains=name_filter) |
            Q(employee__user__last_name__icontains=name_filter)
        )

    # Pagination
    paginator = Paginator(records, 25)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    from accounts.models import Department
    departments = Department.objects.all()

    # Dismissal alert (HR/Admin only)
    dismissal_alert = []
    if is_super or (emp and (emp.is_hr() or emp.role == 'admin_director')):
        dismissal_alert = DisciplineRecord.objects.filter(
            action_type='dismissal', is_proposal=False
        ).select_related('employee__user').order_by('-date_issued')[:10]

    # Grievances count for badge
    pending_grievances = 0
    if is_privileged:
        pending_grievances = Grievance.objects.filter(status__in=['submitted', 'under_review']).count()

    all_employees = (
        Employee.objects.filter(is_active=True).select_related('user', 'department').order_by('user__last_name')
        if is_privileged else Employee.objects.none()
    )

    return render(request, 'discipline/list.html', {
        'records': page_obj,
        'proposals': proposals,
        'type_filter': type_filter,
        'status_filter': status_filter,
        'dept_filter': dept_filter,
        'emp_filter': emp_filter,
        'name_filter': name_filter,
        'departments': departments,
        'all_employees': all_employees,
        'action_types': DisciplineRecord.ACTION_CHOICES,
        'status_choices': DisciplineRecord.STATUS_CHOICES,
        'dismissal_alert': dismissal_alert,
        'is_privileged': is_privileged,
        'is_submitter': is_submitter,
        'pending_grievances': pending_grievances,
        'page_obj': page_obj,
    })


@login_required
def delete_discipline_record(request, pk):
    """Permanently delete a discipline record. Only superuser or admin_director."""
    emp = get_employee(request)
    is_super = request.user.is_superuser
    is_admin_dir = emp and emp.role == 'admin_director'

    if not (is_super or is_admin_dir):
        messages.error(request, "You do not have permission to delete discipline records.")
        return redirect('discipline:list')

    record = get_object_or_404(DisciplineRecord, pk=pk)

    if request.method == 'POST':
        employee = record.employee
        action_type = record.action_type

        if action_type == 'dismissal' and employee.dismissal_date:
            employee.dismissal_date = None
            employee.save(update_fields=['dismissal_date'])

        emp_name = employee.get_full_name()
        record_type = record.get_action_type_display()
        record.delete()

        messages.success(request, f"{record_type} record for {emp_name} has been permanently deleted.")
        return redirect('discipline:list')

    return redirect('discipline:detail', pk=pk)


@login_required
def discipline_detail(request, pk):
    emp = get_employee(request)
    is_super = request.user.is_superuser

    record = get_object_or_404(
        DisciplineRecord.objects.select_related('employee__user', 'employee__department', 'issued_by'),
        pk=pk
    )

    # Access control
    if is_super or (emp and (emp.is_hr() or emp.role == 'admin_director' or emp.is_ceo())):
        pass  # full access
    elif emp and is_proposal_only_role(emp):
        # Submitters can view: proposals they personally submitted OR their own personal notices
        if record.issued_by != request.user and record.employee != emp:
            messages.error(request, "Access denied.")
            return redirect('discipline:list')
    elif emp:
        # Regular employees see only their own formal notices
        if record.employee != emp or record.is_proposal:
            messages.error(request, "Access denied.")
            return redirect('dashboard:home')
    else:
        return redirect('dashboard:home')

    # Directly-issued records (by HR/CEO/Director) have both sanction fields set to sentinel
    is_direct_issue = (
        record.hr_proposed_sanction == 'no_further_action'
        and record.director_proposed_sanction == 'no_further_action'
        and not record.recommended_sanction
    )

    is_own_record = emp and record.employee == emp
    is_priv = is_super or (emp and (emp.is_hr() or emp.role == 'admin_director' or emp.is_ceo()))

    investigations = record.investigations.select_related('investigator__user', 'assigned_by')
    appeals = record.appeals.select_related('appellant__user', 'reviewed_by')
    corrective_actions = record.corrective_actions.all()
    comments = record.comments.select_related('author')
    # Non-privileged users see only non-internal comments
    if not is_priv:
        comments = comments.filter(is_internal=False)

    return render(request, 'discipline/detail.html', {
        'record': record,
        'is_direct_issue': is_direct_issue,
        'can_manage_documents': can_manage_record_documents(record, request.user, emp),
        'is_own_record': is_own_record,
        'is_priv': is_priv,
        'investigations': investigations,
        'appeals': appeals,
        'corrective_actions': corrective_actions,
        'comments': comments,
    })


@login_required
def propose_sanction(request, pk):
    """HR or Admin Director submits their proposed sanction on a discipline record."""
    if request.method != 'POST':
        return redirect('discipline:detail', pk=pk)

    emp = get_employee(request)
    is_super = request.user.is_superuser

    record = get_object_or_404(DisciplineRecord, pk=pk)

    role = request.POST.get('role')
    sanction = request.POST.get('proposed_sanction', '').strip()
    note = request.POST.get('proposed_note', '').strip()

    from notifications.utils import notify
    from accounts.models import Employee as _Emp

    if role == 'hr' and (is_super or (emp and emp.is_hr())):
        record.hr_proposed_sanction = sanction
        record.hr_proposed_note = note
        record.save()
        messages.success(request, "HR sanction review saved. You may now issue the formal discipline notice.")
    elif role == 'director' and (is_super or (emp and emp.role == 'admin_director')):
        record.director_proposed_sanction = sanction
        record.director_proposed_note = note
        record.save()
        messages.success(request, "Director proposed sanction saved.")
        hr_staff = _Emp.objects.filter(role='hr', is_active=True).select_related('user')
        for hr_emp in hr_staff:
            notify(
                hr_emp.user,
                title=f'Director Sanction Decision: {record.employee.get_full_name()}',
                message=(
                    f"The Administration Director has submitted their final sanction decision for {record.employee.get_full_name()}. "
                    f"Decision: {dict(record.RECOMMENDED_ACTION_CHOICES).get(record.director_proposed_sanction, record.director_proposed_sanction)}. "
                    f"Please review and take any necessary follow-up actions."
                ),
                notification_type='discipline',
                url=reverse('discipline:detail', kwargs={'pk': record.pk}),
            )
    else:
        messages.error(request, "You do not have permission to submit this proposal.")

    return redirect('discipline:detail', pk=pk)


@login_required
def discipline_stats(request):
    """Standalone stats page — HR, Admin Director, Superuser only."""
    emp = get_employee(request)
    is_super = request.user.is_superuser

    if not is_hr_or_above(emp, is_super) and not (emp and emp.is_ceo()):
        return redirect('dashboard:home')

    today = date.today()
    all_records = DisciplineRecord.objects.filter(is_proposal=False).select_related(
        'employee__user', 'employee__department'
    )

    type_filter = request.GET.get('type', '')
    if type_filter:
        filtered = all_records.filter(action_type=type_filter)
    else:
        filtered = all_records

    warned_employees = Employee.objects.filter(
        discipline_records__action_type__in=['verbal_warning', 'written_caution', 'final_warning'],
        discipline_records__is_proposal=False,
    ).distinct().select_related('user', 'department')

    suspended_employees = Employee.objects.filter(
        discipline_records__action_type='suspension',
        discipline_records__suspension_end__gte=today,
        discipline_records__is_proposal=False,
    ).distinct().select_related('user', 'department')

    dismissed_employees = Employee.objects.filter(
        discipline_records__action_type='dismissal',
        discipline_records__is_proposal=False,
    ).distinct().select_related('user', 'department')

    return render(request, 'discipline/stats.html', {
        'warned_employees': warned_employees,
        'suspended_employees': suspended_employees,
        'dismissed_employees': dismissed_employees,
        'warned_count': warned_employees.count(),
        'suspended_count': suspended_employees.count(),
        'dismissed_count': dismissed_employees.count(),
        'type_filter': type_filter,
        'action_types': DisciplineRecord.ACTION_CHOICES,
    })


@login_required
def direct_issue_discipline(request):
    """HR, Admin Director, CEO, Superuser: issue a discipline notice directly — no proposal step."""
    emp = get_employee(request)
    is_super = request.user.is_superuser

    allowed = is_super or (emp and (
        emp.is_hr() or emp.role == 'admin_director' or emp.is_ceo()
    ))
    if not allowed:
        messages.error(request, "Access denied.")
        return redirect('dashboard:home')

    employees = Employee.objects.filter(is_active=True).exclude(
        user=request.user
    ).select_related('user', 'department', 'supervisor', 'unit_head').order_by('user__last_name')

    posted = {}
    if request.method == 'POST':
        employee_id    = request.POST.get('employee')
        action_type    = request.POST.get('action_type', '').strip()
        reason         = request.POST.get('reason', '').strip()
        notes          = request.POST.get('notes', '').strip()
        suspension_start = request.POST.get('suspension_start') or None
        suspension_end   = request.POST.get('suspension_end') or None
        suspension_resume_date = request.POST.get('suspension_resume_date') or None
        documents      = request.FILES.getlist('documents')

        posted = {
            'action_type': action_type,
            'reason': reason,
            'notes': notes,
            'suspension_start': suspension_start or '',
            'suspension_end': suspension_end or '',
            'suspension_resume_date': suspension_resume_date or '',
        }

        errors = []
        if not employee_id:
            errors.append("Please select an employee.")
        if not action_type:
            errors.append("Please select a discipline type.")
        if not reason:
            errors.append("Reason is required.")
        if action_type == 'suspension':
            if not suspension_start:
                errors.append("Suspension start date is required.")
            if not suspension_end:
                errors.append("Suspension end date is required.")

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            try:
                target = employees.get(pk=employee_id)
            except Employee.DoesNotExist:
                messages.error(request, "Invalid employee selected.")
                return redirect('discipline:direct_issue')

            record = DisciplineRecord(
                employee=target,
                action_type=action_type,
                issued_by=request.user,
                reason=reason,
                notes=notes,
                is_proposal=False,
                hr_proposed_sanction='no_further_action',
                director_proposed_sanction='no_further_action',
            )
            if action_type == 'suspension' and suspension_start:
                record.suspension_start = suspension_start
            if action_type == 'suspension' and suspension_end:
                record.suspension_end = suspension_end
            if action_type == 'suspension' and suspension_resume_date:
                record.suspension_resume_date = suspension_resume_date
            record.save()
            _save_discipline_docs(record, documents, request.user)

            if action_type == 'dismissal':
                target.dismissal_date = date.today()
                target.save(update_fields=['dismissal_date'])

            action_label = dict(DisciplineRecord.ACTION_CHOICES).get(action_type, action_type.replace('_', ' ').title())
            issuer_name = request.user.get_full_name() or request.user.username
            _notify_discipline_hierarchy(record, request.user, issuer_name, reason[:120])

            from dashboard.models import AuditLog
            AuditLog.log(
                request, AuditLog.ACTION_DISCIPLINE,
                f'{action_label} directly issued to {target.get_full_name()}. Reason: {reason[:100]}.',
                target_user=target.user,
            )

            messages.success(
                request,
                f'{action_label} successfully issued to {target.get_full_name()}.'
            )
            return redirect('discipline:detail', pk=record.pk)

    return render(request, 'discipline/direct_issue.html', {
        'employees': employees,
        'action_choices': DisciplineRecord.ACTION_CHOICES,
        'posted': posted,
    })


@login_required
@require_POST
def discipline_upload_doc(request, pk):
    """Add more documents to an existing discipline record."""
    record = get_object_or_404(DisciplineRecord, pk=pk)
    emp = get_employee(request)
    if not can_manage_record_documents(record, request.user, emp):
        messages.error(request, "Access denied.")
        return redirect('discipline:detail', pk=pk)

    files = request.FILES.getlist('documents')
    if not files:
        messages.error(request, "Please select at least one file.")
    else:
        from leave_system.file_utils import validate_upload
        valid_files = []
        for upload in files:
            ok, error = validate_upload(upload)
            if not ok:
                messages.error(request, f"{upload.name}: {error}")
            else:
                valid_files.append(upload)
        if valid_files:
            _save_discipline_docs(record, valid_files, request.user)
            messages.success(request, f"{len(valid_files)} document(s) attached successfully.")
    return redirect('discipline:detail', pk=pk)


@login_required
@require_POST
def discipline_delete_doc(request, doc_pk):
    """Delete a single discipline document. HR/superuser only."""
    doc = get_object_or_404(DisciplineDocument, pk=doc_pk)
    emp = get_employee(request)
    is_super = request.user.is_superuser
    if not (is_super or (emp and emp.is_hr())):
        messages.error(request, "Only HR can delete discipline documents.")
        return redirect('discipline:detail', pk=doc.record.pk)
    record_pk = doc.record.pk
    doc.file.delete(save=False)
    doc.delete()
    messages.success(request, "Document removed.")
    return redirect('discipline:detail', pk=record_pk)


# ── Employee Response / Acknowledgment ────────────────────────────────────────

@login_required
@require_POST
def employee_respond(request, pk):
    """Employee submits a written response or acknowledgment to a discipline notice."""
    record = get_object_or_404(DisciplineRecord, pk=pk, is_proposal=False)
    emp = get_employee(request)
    if not emp or record.employee != emp:
        messages.error(request, "You can only respond to your own discipline notices.")
        return redirect('discipline:my_notices')

    response_text = request.POST.get('response', '').strip()
    acknowledge = request.POST.get('acknowledge') == '1'

    if response_text:
        record.employee_response = response_text
        record.employee_response_date = timezone.now()
        record.save(update_fields=['employee_response', 'employee_response_date'])
        messages.success(request, "Your response has been recorded.")
        # Notify HR
        from notifications.utils import notify
        for hr in Employee.objects.filter(role='hr', is_active=True).select_related('user'):
            notify(
                hr.user,
                title=f'Employee Response: {record.case_number}',
                message=f'{emp.get_full_name()} has submitted a response to discipline case {record.case_number}.',
                notification_type='discipline',
                url=reverse('discipline:detail', kwargs={'pk': record.pk}),
            )

    if acknowledge and not record.employee_acknowledged:
        record.employee_acknowledged = True
        record.acknowledged_at = timezone.now()
        record.save(update_fields=['employee_acknowledged', 'acknowledged_at'])
        messages.success(request, "You have acknowledged receipt of this notice.")

    return redirect('discipline:detail', pk=pk)


# ── Case Status Management ────────────────────────────────────────────────────

@login_required
@require_POST
def update_case_status(request, pk):
    """HR/Director updates the lifecycle status of a discipline case."""
    emp = get_employee(request)
    is_super = request.user.is_superuser
    if not (is_super or (emp and (emp.is_hr() or emp.role == 'admin_director'))):
        messages.error(request, "Access denied.")
        return redirect('discipline:list')

    record = get_object_or_404(DisciplineRecord, pk=pk)
    new_status = request.POST.get('status', '')
    resolution_notes = request.POST.get('resolution_notes', '').strip()

    valid_statuses = dict(DisciplineRecord.STATUS_CHOICES)
    if new_status not in valid_statuses:
        messages.error(request, "Invalid status.")
        return redirect('discipline:detail', pk=pk)

    old_status = record.status
    record.status = new_status
    if new_status in ('resolved', 'closed') and not record.resolved_at:
        record.resolved_at = timezone.now()
    if resolution_notes:
        record.resolution_notes = resolution_notes
    record.save()

    # Auto-create comment for the status change
    DisciplineComment.objects.create(
        record=record,
        author=request.user,
        text=f'Status changed from {dict(DisciplineRecord.STATUS_CHOICES).get(old_status, old_status)} '
             f'to {valid_statuses[new_status]}.'
             + (f' Notes: {resolution_notes}' if resolution_notes else ''),
        is_internal=True,
    )

    from dashboard.models import AuditLog
    AuditLog.log(
        request, AuditLog.ACTION_DISCIPLINE,
        f'Case {record.case_number} status changed: {old_status} → {new_status}.',
        target_user=record.employee.user,
    )
    messages.success(request, f"Case status updated to {valid_statuses[new_status]}.")
    return redirect('discipline:detail', pk=pk)


# ── Hearing Management ────────────────────────────────────────────────────────

@login_required
@require_POST
def schedule_hearing(request, pk):
    """HR schedules a disciplinary hearing."""
    emp = get_employee(request)
    is_super = request.user.is_superuser
    if not (is_super or (emp and (emp.is_hr() or emp.role == 'admin_director'))):
        messages.error(request, "Access denied.")
        return redirect('discipline:detail', pk=pk)

    record = get_object_or_404(DisciplineRecord, pk=pk)
    hearing_date_str = request.POST.get('hearing_date', '')
    hearing_location = request.POST.get('hearing_location', '').strip()

    if not hearing_date_str:
        messages.error(request, "Hearing date is required.")
        return redirect('discipline:detail', pk=pk)

    from datetime import datetime
    try:
        record.hearing_date = datetime.fromisoformat(hearing_date_str)
    except (ValueError, TypeError):
        messages.error(request, "Invalid date format.")
        return redirect('discipline:detail', pk=pk)

    record.hearing_location = hearing_location
    record.status = DisciplineRecord.STATUS_HEARING_SCHEDULED
    record.save()

    # Notify employee
    from notifications.utils import notify
    notify(
        record.employee.user,
        title=f'Disciplinary Hearing Scheduled — {record.case_number}',
        message=f'A hearing has been scheduled for {record.hearing_date.strftime("%d %B %Y at %H:%M")}. '
                f'Location: {hearing_location or "TBA"}. Please attend.',
        notification_type='discipline',
        url=reverse('discipline:detail', kwargs={'pk': record.pk}),
    )

    DisciplineComment.objects.create(
        record=record, author=request.user,
        text=f'Hearing scheduled for {record.hearing_date.strftime("%d %B %Y at %H:%M")}. '
             f'Location: {hearing_location or "TBA"}.',
        is_internal=False,
    )
    messages.success(request, "Hearing scheduled. Employee has been notified.")
    return redirect('discipline:detail', pk=pk)


# ── Investigation Management ─────────────────────────────────────────────────

@login_required
@require_POST
def start_investigation(request, pk):
    """HR assigns an investigator to a discipline case."""
    emp = get_employee(request)
    is_super = request.user.is_superuser
    if not (is_super or (emp and (emp.is_hr() or emp.role == 'admin_director'))):
        messages.error(request, "Access denied.")
        return redirect('discipline:detail', pk=pk)

    record = get_object_or_404(DisciplineRecord, pk=pk)
    investigator_id = request.POST.get('investigator')
    if not investigator_id:
        messages.error(request, "Please select an investigator.")
        return redirect('discipline:detail', pk=pk)

    try:
        investigator = Employee.objects.get(pk=investigator_id, is_active=True)
    except Employee.DoesNotExist:
        messages.error(request, "Invalid employee selected.")
        return redirect('discipline:detail', pk=pk)

    investigation = DisciplineInvestigation.objects.create(
        record=record,
        investigator=investigator,
        assigned_by=request.user,
    )
    record.status = DisciplineRecord.STATUS_UNDER_INVESTIGATION
    record.save(update_fields=['status'])

    from notifications.utils import notify
    notify(
        investigator.user,
        title=f'Investigation Assigned — {record.case_number}',
        message=f'You have been assigned to investigate discipline case {record.case_number} '
                f'regarding {record.employee.get_full_name()}.',
        notification_type='discipline',
        url=reverse('discipline:detail', kwargs={'pk': record.pk}),
    )

    DisciplineComment.objects.create(
        record=record, author=request.user,
        text=f'Investigation assigned to {investigator.get_full_name()}.',
        is_internal=True,
    )
    messages.success(request, f"Investigation assigned to {investigator.get_full_name()}.")
    return redirect('discipline:detail', pk=pk)


@login_required
@require_POST
def complete_investigation(request, inv_pk):
    """Investigator or HR completes an investigation with findings."""
    investigation = get_object_or_404(DisciplineInvestigation, pk=inv_pk)
    emp = get_employee(request)
    is_super = request.user.is_superuser

    # Only the investigator, HR, or superuser can complete
    is_investigator = emp and investigation.investigator == emp
    is_hr = emp and emp.is_hr()
    if not (is_super or is_investigator or is_hr):
        messages.error(request, "Access denied.")
        return redirect('discipline:detail', pk=investigation.record.pk)

    findings = request.POST.get('findings', '').strip()
    recommendation = request.POST.get('recommendation', '').strip()
    status = request.POST.get('inv_status', 'completed')

    if not findings:
        messages.error(request, "Findings are required.")
        return redirect('discipline:detail', pk=investigation.record.pk)

    investigation.findings = findings
    investigation.recommendation = recommendation
    investigation.status = status if status in ('completed', 'inconclusive') else 'completed'
    investigation.completed_at = timezone.now()
    investigation.save()

    DisciplineComment.objects.create(
        record=investigation.record, author=request.user,
        text=f'Investigation completed ({investigation.get_status_display()}). '
             f'Findings: {findings[:200]}...' if len(findings) > 200 else
             f'Investigation completed ({investigation.get_status_display()}). Findings: {findings}',
        is_internal=True,
    )

    # Notify HR
    from notifications.utils import notify
    for hr in Employee.objects.filter(role='hr', is_active=True).select_related('user'):
        notify(
            hr.user,
            title=f'Investigation Complete: {investigation.record.case_number}',
            message=f'The investigation for case {investigation.record.case_number} has been completed '
                    f'by {investigation.investigator.get_full_name() if investigation.investigator else "Unknown"}.',
            notification_type='discipline',
            url=reverse('discipline:detail', kwargs={'pk': investigation.record.pk}),
        )

    messages.success(request, "Investigation findings submitted.")
    return redirect('discipline:detail', pk=investigation.record.pk)


# ── Appeal Management ─────────────────────────────────────────────────────────

@login_required
def submit_appeal(request, pk):
    """Employee submits an appeal against a discipline notice."""
    record = get_object_or_404(DisciplineRecord, pk=pk, is_proposal=False)
    emp = get_employee(request)
    if not emp or record.employee != emp:
        messages.error(request, "You can only appeal your own discipline notices.")
        return redirect('discipline:my_notices')

    # Check if already has a pending appeal
    if record.appeals.filter(status__in=['pending', 'under_review']).exists():
        messages.warning(request, "You already have a pending appeal for this case.")
        return redirect('discipline:detail', pk=pk)

    if request.method == 'POST':
        grounds = request.POST.get('grounds', '').strip()
        doc = request.FILES.get('supporting_document')

        if not grounds:
            messages.error(request, "Please provide grounds for your appeal.")
            return render(request, 'discipline/submit_appeal.html', {'record': record})

        appeal = DisciplineAppeal(
            record=record,
            appellant=emp,
            grounds=grounds,
        )
        if doc:
            from leave_system.file_utils import validate_upload
            ok, error = validate_upload(doc)
            if ok:
                appeal.supporting_document = doc
            else:
                messages.error(request, f"Document: {error}")
                return render(request, 'discipline/submit_appeal.html', {'record': record})

        appeal.save()
        record.status = DisciplineRecord.STATUS_APPEALED
        record.save(update_fields=['status'])

        DisciplineComment.objects.create(
            record=record, author=request.user,
            text=f'Appeal submitted by {emp.get_full_name()}.',
            is_internal=False,
        )

        # Notify HR and Director
        from notifications.utils import notify
        detail_url = reverse('discipline:detail', kwargs={'pk': record.pk})
        for hr in Employee.objects.filter(role='hr', is_active=True).select_related('user'):
            notify(hr.user, title=f'Appeal Filed: {record.case_number}',
                   message=f'{emp.get_full_name()} has filed an appeal against {record.get_action_type_display()} '
                           f'in case {record.case_number}.',
                   notification_type='discipline', url=detail_url)
        for ad in Employee.objects.filter(role='admin_director', is_active=True).select_related('user'):
            notify(ad.user, title=f'Appeal Filed: {record.case_number}',
                   message=f'{emp.get_full_name()} has filed an appeal against {record.get_action_type_display()} '
                           f'in case {record.case_number}.',
                   notification_type='discipline', url=detail_url)

        from dashboard.models import AuditLog
        AuditLog.log(request, AuditLog.ACTION_DISCIPLINE,
                     f'Appeal filed for case {record.case_number}.', target_user=emp.user)

        messages.success(request, "Your appeal has been submitted. HR and the Director have been notified.")
        return redirect('discipline:detail', pk=pk)

    return render(request, 'discipline/submit_appeal.html', {'record': record})


@login_required
@require_POST
def review_appeal(request, appeal_pk):
    """HR/Director reviews and decides on an appeal."""
    appeal = get_object_or_404(DisciplineAppeal, pk=appeal_pk)
    emp = get_employee(request)
    is_super = request.user.is_superuser
    if not (is_super or (emp and (emp.is_hr() or emp.role == 'admin_director'))):
        messages.error(request, "Access denied.")
        return redirect('discipline:detail', pk=appeal.record.pk)

    decision = request.POST.get('decision', '')
    review_notes = request.POST.get('review_notes', '').strip()
    outcome_sanction = request.POST.get('outcome_sanction', '').strip()

    if decision not in ('upheld', 'dismissed'):
        messages.error(request, "Please select a valid decision.")
        return redirect('discipline:detail', pk=appeal.record.pk)

    appeal.status = decision
    appeal.reviewed_by = request.user
    appeal.review_notes = review_notes
    appeal.reviewed_at = timezone.now()
    if decision == 'upheld' and outcome_sanction:
        appeal.outcome_sanction = outcome_sanction
    appeal.save()

    record = appeal.record
    if decision == 'upheld':
        # Revert status to resolved; if sanction changed, update action_type
        if outcome_sanction and outcome_sanction != record.action_type:
            old_action = record.get_action_type_display()
            record.action_type = outcome_sanction
            record.save(update_fields=['action_type'])
            DisciplineComment.objects.create(
                record=record, author=request.user,
                text=f'Appeal upheld. Sanction reduced from {old_action} to '
                     f'{record.get_action_type_display()}.',
                is_internal=False,
            )
        else:
            DisciplineComment.objects.create(
                record=record, author=request.user,
                text=f'Appeal upheld. {review_notes}' if review_notes else 'Appeal upheld.',
                is_internal=False,
            )
        record.status = DisciplineRecord.STATUS_RESOLVED
        record.save(update_fields=['status'])
    else:
        DisciplineComment.objects.create(
            record=record, author=request.user,
            text=f'Appeal dismissed. {review_notes}' if review_notes else 'Appeal dismissed.',
            is_internal=False,
        )
        record.status = DisciplineRecord.STATUS_OPEN
        record.save(update_fields=['status'])

    # Notify employee
    from notifications.utils import notify
    notify(
        appeal.appellant.user,
        title=f'Appeal Decision: {record.case_number}',
        message=f'Your appeal for case {record.case_number} has been {appeal.get_status_display().lower()}.',
        notification_type='discipline',
        url=reverse('discipline:detail', kwargs={'pk': record.pk}),
    )

    messages.success(request, f"Appeal {appeal.get_status_display().lower()}.")
    return redirect('discipline:detail', pk=record.pk)


# ── Corrective Action Management ─────────────────────────────────────────────

@login_required
@require_POST
def add_corrective_action(request, pk):
    """HR adds a corrective action requirement to a case."""
    emp = get_employee(request)
    is_super = request.user.is_superuser
    if not (is_super or (emp and (emp.is_hr() or emp.role == 'admin_director'))):
        messages.error(request, "Access denied.")
        return redirect('discipline:detail', pk=pk)

    record = get_object_or_404(DisciplineRecord, pk=pk)
    description = request.POST.get('ca_description', '').strip()
    due_date = request.POST.get('ca_due_date', '')

    if not description or not due_date:
        messages.error(request, "Description and due date are required.")
        return redirect('discipline:detail', pk=pk)

    CorrectiveAction.objects.create(
        record=record,
        description=description,
        due_date=due_date,
        assigned_by=request.user,
    )

    # Notify employee
    from notifications.utils import notify
    notify(
        record.employee.user,
        title=f'Corrective Action Required — {record.case_number}',
        message=f'A corrective action has been assigned to you for case {record.case_number}. '
                f'Due by {due_date}. Please review.',
        notification_type='discipline',
        url=reverse('discipline:detail', kwargs={'pk': record.pk}),
    )

    DisciplineComment.objects.create(
        record=record, author=request.user,
        text=f'Corrective action assigned: {description[:150]}. Due: {due_date}.',
        is_internal=False,
    )
    messages.success(request, "Corrective action added.")
    return redirect('discipline:detail', pk=pk)


@login_required
@require_POST
def complete_corrective_action(request, ca_pk):
    """Mark a corrective action as completed."""
    ca = get_object_or_404(CorrectiveAction, pk=ca_pk)
    emp = get_employee(request)
    is_super = request.user.is_superuser
    if not (is_super or (emp and (emp.is_hr() or emp.role == 'admin_director'))):
        messages.error(request, "Access denied.")
        return redirect('discipline:detail', pk=ca.record.pk)

    completion_notes = request.POST.get('completion_notes', '').strip()
    ca.status = 'completed'
    ca.completed_at = timezone.now()
    ca.completion_notes = completion_notes
    ca.save()

    DisciplineComment.objects.create(
        record=ca.record, author=request.user,
        text=f'Corrective action completed: {ca.description[:100]}.',
        is_internal=False,
    )
    messages.success(request, "Corrective action marked as completed.")
    return redirect('discipline:detail', pk=ca.record.pk)


# ── Comments / Timeline ──────────────────────────────────────────────────────

@login_required
@require_POST
def add_comment(request, pk):
    """Add a comment to the case timeline."""
    record = get_object_or_404(DisciplineRecord, pk=pk)
    emp = get_employee(request)
    is_super = request.user.is_superuser
    is_priv = is_super or (emp and (emp.is_hr() or emp.role == 'admin_director' or emp.is_ceo()))
    is_own = emp and record.employee == emp

    if not (is_priv or is_own):
        messages.error(request, "Access denied.")
        return redirect('discipline:detail', pk=pk)

    text = request.POST.get('comment_text', '').strip()
    if not text:
        messages.error(request, "Comment cannot be empty.")
        return redirect('discipline:detail', pk=pk)

    is_internal = request.POST.get('is_internal') == '1' and is_priv
    DisciplineComment.objects.create(
        record=record, author=request.user, text=text, is_internal=is_internal,
    )
    messages.success(request, "Comment added.")
    return redirect('discipline:detail', pk=pk)


# ── Grievance Management ─────────────────────────────────────────────────────

@login_required
def submit_grievance(request):
    """Employee submits a formal grievance."""
    emp = get_employee(request)
    if not emp:
        messages.error(request, "Employee profile not found.")
        return redirect('dashboard:home')

    if request.method == 'POST':
        category = request.POST.get('category', '')
        subject = request.POST.get('subject', '').strip()
        description = request.POST.get('description', '').strip()
        against_id = request.POST.get('against_employee') or None
        doc = request.FILES.get('supporting_document')

        if not category or not subject or not description:
            messages.error(request, "Category, subject, and description are required.")
            return render(request, 'discipline/submit_grievance.html', {
                'categories': Grievance.CATEGORY_CHOICES,
                'posted': {'category': category, 'subject': subject, 'description': description},
            })

        grievance = Grievance(
            employee=emp,
            category=category,
            subject=subject,
            description=description,
        )
        if against_id:
            try:
                grievance.against_employee = Employee.objects.get(pk=against_id, is_active=True)
            except Employee.DoesNotExist:
                pass
        if doc:
            from leave_system.file_utils import validate_upload
            ok, error = validate_upload(doc)
            if ok:
                grievance.supporting_document = doc
            else:
                messages.error(request, f"Document: {error}")
                return render(request, 'discipline/submit_grievance.html', {
                    'categories': Grievance.CATEGORY_CHOICES,
                    'posted': {'category': category, 'subject': subject, 'description': description},
                })

        grievance.save()

        # Notify HR
        from notifications.utils import notify
        for hr in Employee.objects.filter(role='hr', is_active=True).select_related('user'):
            notify(
                hr.user,
                title=f'New Grievance Filed: {grievance.grievance_number}',
                message=f'{emp.get_full_name()} has filed a grievance: {subject}.',
                notification_type='discipline',
                url=reverse('discipline:grievance_detail', kwargs={'pk': grievance.pk}),
            )

        from dashboard.models import AuditLog
        AuditLog.log(request, AuditLog.ACTION_DISCIPLINE,
                     f'Grievance {grievance.grievance_number} filed by {emp.get_full_name()}: {subject}.',
                     target_user=emp.user)

        messages.success(request, f"Grievance {grievance.grievance_number} submitted. HR has been notified.")
        return redirect('discipline:my_grievances')

    employees = Employee.objects.filter(is_active=True).exclude(pk=emp.pk).select_related(
        'user').order_by('user__last_name')
    return render(request, 'discipline/submit_grievance.html', {
        'categories': Grievance.CATEGORY_CHOICES,
        'employees': employees,
        'posted': {},
    })


@login_required
def my_grievances(request):
    """Employee's own grievances."""
    emp = get_employee(request)
    if not emp:
        messages.error(request, "Employee profile not found.")
        return redirect('dashboard:home')
    grievances = Grievance.objects.filter(employee=emp).order_by('-submitted_at')
    return render(request, 'discipline/my_grievances.html', {'grievances': grievances})


@login_required
def grievance_list(request):
    """HR grievance management list."""
    emp = get_employee(request)
    is_super = request.user.is_superuser
    if not (is_super or (emp and (emp.is_hr() or emp.role == 'admin_director' or emp.is_ceo()))):
        messages.error(request, "Access denied.")
        return redirect('dashboard:home')

    grievances = Grievance.objects.select_related(
        'employee__user', 'employee__department', 'against_employee__user', 'assigned_to__user'
    ).order_by('-submitted_at')

    status_filter = request.GET.get('status', '')
    if status_filter:
        grievances = grievances.filter(status=status_filter)

    paginator = Paginator(grievances, 20)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(request, 'discipline/grievance_list.html', {
        'grievances': page_obj,
        'page_obj': page_obj,
        'status_filter': status_filter,
        'status_choices': Grievance.STATUS_CHOICES,
    })


@login_required
def grievance_detail(request, pk):
    """View grievance details."""
    grievance = get_object_or_404(Grievance.objects.select_related(
        'employee__user', 'employee__department', 'against_employee__user',
        'assigned_to__user', 'discipline_record',
    ), pk=pk)
    emp = get_employee(request)
    is_super = request.user.is_superuser
    is_priv = is_super or (emp and (emp.is_hr() or emp.role == 'admin_director' or emp.is_ceo()))
    is_own = emp and grievance.employee == emp

    if not (is_priv or is_own):
        messages.error(request, "Access denied.")
        return redirect('dashboard:home')

    return render(request, 'discipline/grievance_detail.html', {
        'grievance': grievance,
        'is_priv': is_priv,
    })


@login_required
@require_POST
def update_grievance(request, pk):
    """HR updates grievance status/assignment."""
    emp = get_employee(request)
    is_super = request.user.is_superuser
    if not (is_super or (emp and (emp.is_hr() or emp.role == 'admin_director'))):
        messages.error(request, "Access denied.")
        return redirect('discipline:grievance_list')

    grievance = get_object_or_404(Grievance, pk=pk)
    new_status = request.POST.get('status', '')
    assigned_to_id = request.POST.get('assigned_to') or None
    resolution_notes = request.POST.get('resolution_notes', '').strip()

    if new_status and new_status in dict(Grievance.STATUS_CHOICES):
        grievance.status = new_status
        if new_status == 'resolved' and not grievance.resolved_at:
            grievance.resolved_at = timezone.now()

    if assigned_to_id:
        try:
            grievance.assigned_to = Employee.objects.get(pk=assigned_to_id, is_active=True)
        except Employee.DoesNotExist:
            pass

    if resolution_notes:
        grievance.resolution_notes = resolution_notes

    grievance.save()

    # Notify employee of status change
    from notifications.utils import notify
    notify(
        grievance.employee.user,
        title=f'Grievance Update: {grievance.grievance_number}',
        message=f'Your grievance has been updated. Status: {grievance.get_status_display()}.',
        notification_type='discipline',
        url=reverse('discipline:grievance_detail', kwargs={'pk': grievance.pk}),
    )

    messages.success(request, f"Grievance {grievance.grievance_number} updated.")
    return redirect('discipline:grievance_detail', pk=pk)
