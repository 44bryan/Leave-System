from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.db.models import Q, Count
from django.utils import timezone
from .models import (
    Notification, Announcement, AnnouncementAck, NotificationPreference,
    WhatsAppConfig, WhatsAppLog,
)


# ---------------------------------------------------------------------------
# Notification Centre
# ---------------------------------------------------------------------------

@login_required
def notification_list(request):
    """Full notification centre with filtering, search, tabs."""
    qs = request.user.system_notifications.filter(is_archived=False)

    # Tab filter
    tab = request.GET.get('tab', 'all')
    if tab == 'unread':
        qs = qs.filter(is_read=False)
    elif tab == 'action':
        qs = qs.filter(action_required=True, action_completed=False)
    elif tab == 'archived':
        qs = request.user.system_notifications.filter(is_archived=True)

    # Module filter
    module = request.GET.get('module', '')
    if module:
        qs = qs.filter(source_module=module)

    # Priority filter
    priority = request.GET.get('priority', '')
    if priority:
        qs = qs.filter(priority=priority)

    # Search
    search = request.GET.get('q', '').strip()
    if search:
        qs = qs.filter(Q(title__icontains=search) | Q(message__icontains=search))

    # Counts for tab badges
    base_qs = request.user.system_notifications.filter(is_archived=False)
    tab_counts = {
        'all': base_qs.count(),
        'unread': base_qs.filter(is_read=False).count(),
        'action': base_qs.filter(action_required=True, action_completed=False).count(),
        'archived': request.user.system_notifications.filter(is_archived=True).count(),
    }

    # Module counts for filter sidebar
    module_counts = (
        base_qs.exclude(source_module='')
        .values('source_module')
        .annotate(cnt=Count('id'))
        .order_by('source_module')
    )

    return render(request, 'notifications/notification_list.html', {
        'notifications': qs[:200],
        'tab': tab,
        'tab_counts': tab_counts,
        'module_counts': module_counts,
        'module_choices': Notification.MODULE_CHOICES,
        'current_module': module,
        'current_priority': priority,
        'search_query': search,
    })


@login_required
def notification_detail(request, pk):
    notif = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if not notif.is_read:
        notif.is_read = True
        notif.save(update_fields=['is_read'])
    if notif.url:
        fixed = _fix_legacy_url(notif.url)
        if fixed != notif.url:
            notif.url = fixed
            notif.save(update_fields=['url'])
    return render(request, 'notifications/notification_detail.html', {'notif': notif})


def _fix_legacy_url(url):
    """Rewrite legacy notification URLs that used the old format."""
    import re
    m = re.match(r'^/leaves/(\d+)/action/(manager|hr|director)/$', url)
    if m:
        pk, role = m.group(1), m.group(2)
        return f'/leaves/{role}/action/{pk}/'
    if url == '/contracts/my-contract/':
        return '/contracts/my/'
    return url


@login_required
def mark_read(request, pk):
    notif = get_object_or_404(Notification, pk=pk, recipient=request.user)
    notif.is_read = True
    url = notif.url or ''
    if url:
        url = _fix_legacy_url(url)
        if url != notif.url:
            notif.url = url
    notif.save()

    # Informational notifications (backup selected, acting role, birthday, etc.)
    # show the notification detail page so the user reads the message.
    # Only action-required notifications (approvals, reviews) redirect to the action page.
    INFO_TYPES = {
        'leave_approved', 'leave_rejected', 'leave_cancelled',
        'leave_hr_approved', 'leave_manager_approved',
        'birthday', 'system', 'contract_issued', 'contract_renewed',
        'contract_terminated', 'contract_expiry', 'account_activated',
        'recognition', 'payslip', 'announcement', 'medical_leave',
    }
    if notif.notification_type in INFO_TYPES and not notif.action_required:
        return redirect('notifications:detail', pk=notif.pk)

    if url:
        try:
            from django.urls import resolve
            resolve(url)
            return redirect(url)
        except Exception:
            pass
    return redirect('notifications:detail', pk=notif.pk)


@login_required
def mark_all_read(request):
    if request.method == 'POST':
        request.user.system_notifications.filter(is_read=False).update(is_read=True)
    return redirect('notifications:list')


@login_required
def archive_notification(request, pk):
    """Archive a single notification."""
    if request.method == 'POST':
        notif = get_object_or_404(Notification, pk=pk, recipient=request.user)
        notif.is_archived = True
        notif.save(update_fields=['is_archived'])
    return redirect('notifications:list')


@login_required
def unarchive_notification(request, pk):
    """Restore an archived notification."""
    if request.method == 'POST':
        notif = get_object_or_404(Notification, pk=pk, recipient=request.user)
        notif.is_archived = False
        notif.save(update_fields=['is_archived'])
    return redirect('notifications:list' + '?tab=archived')


@login_required
def archive_all_read(request):
    """Archive all read notifications."""
    if request.method == 'POST':
        request.user.system_notifications.filter(
            is_read=True, is_archived=False
        ).update(is_archived=True)
        messages.success(request, "All read notifications archived.")
    return redirect('notifications:list')


@login_required
def delete_archived(request):
    """Bulk delete all archived notifications older than 30 days."""
    if request.method == 'POST':
        from datetime import timedelta
        cutoff = timezone.now() - timedelta(days=30)
        deleted, _ = request.user.system_notifications.filter(
            is_archived=True, created_at__lt=cutoff
        ).delete()
        if deleted:
            messages.success(request, f"Deleted {deleted} old archived notification(s).")
        else:
            messages.info(request, "No archived notifications older than 30 days to delete.")
    return redirect('notifications:list', ) if not request.GET.get('tab') else redirect('notifications:list')


@login_required
def delete_all_archived(request):
    """Bulk delete ALL archived notifications."""
    if request.method == 'POST':
        deleted, _ = request.user.system_notifications.filter(is_archived=True).delete()
        if deleted:
            messages.success(request, f"Deleted {deleted} archived notification(s).")
        else:
            messages.info(request, "No archived notifications to delete.")
    return redirect('notifications:list')


@login_required
def unread_count(request):
    count = request.user.system_notifications.filter(is_read=False, is_archived=False).count()
    action_count = request.user.system_notifications.filter(
        action_required=True, action_completed=False, is_archived=False
    ).count()
    return JsonResponse({'count': count, 'action_count': action_count})


# ---------------------------------------------------------------------------
# My Tasks / Approval Action Centre
# ---------------------------------------------------------------------------

@login_required
def my_tasks(request):
    """Centralized view of all pending tasks/approvals for the current user."""
    try:
        emp = request.user.employee
    except Exception:
        return render(request, 'notifications/my_tasks.html', {'tasks': [], 'task_counts': {}})

    from leaves.models import LeaveRequest, LeaveConsultation
    from medical_leave.models import MedicalSickLeave
    from appraisals.models import AppraisalRecord
    from discipline.models import DisciplineRecord

    tasks = []
    today = timezone.now().date()

    # --- Leave approvals ---
    # Unit Head pending
    if emp.role == 'unit_head' or emp.acting_role == 'unit_head':
        for lr in LeaveRequest.objects.filter(
            status=LeaveRequest.STATUS_PENDING, employee__unit_head=emp
        ).select_related('employee__user', 'leave_type'):
            tasks.append(_leave_task(lr, 'Unit Head Approval', 'leaves:unit_head_action'))

    # Manager pending
    if emp.is_manager() or emp.is_director() or emp.acting_role in ('manager',):
        for lr in LeaveRequest.objects.filter(
            employee__supervisor=emp
        ).filter(
            Q(status=LeaveRequest.STATUS_PENDING, employee__unit_head__isnull=True) |
            Q(status=LeaveRequest.STATUS_UNIT_HEAD_APPROVED) |
            Q(status=LeaveRequest.STATUS_NURSE_SUPT_APPROVED, employee__role='manager')
        ).select_related('employee__user', 'leave_type').distinct():
            tasks.append(_leave_task(lr, 'Manager Approval', 'leaves:manager_action'))

    # Nurse Superintendent
    if emp.role == 'nurse_superintendent':
        for lr in LeaveRequest.objects.filter(
            employee__requires_nurse_supt=True, employee__nurse_superintendent=emp
        ).filter(
            Q(status=LeaveRequest.STATUS_MANAGER_APPROVED) |
            Q(status=LeaveRequest.STATUS_PENDING, employee__role='manager')
        ).select_related('employee__user', 'leave_type').distinct():
            tasks.append(_leave_task(lr, 'Nurse Supt Approval', 'leaves:nurse_supt_action'))

    # HR pending
    if emp.is_hr() or request.user.is_superuser:
        for lr in LeaveRequest.objects.filter(
            Q(status=LeaveRequest.STATUS_MANAGER_APPROVED, employee__requires_nurse_supt=False) |
            Q(status=LeaveRequest.STATUS_MANAGER_APPROVED, employee__nurse_superintendent__isnull=True) |
            Q(status=LeaveRequest.STATUS_NURSE_SUPT_APPROVED)
        ).select_related('employee__user', 'leave_type').distinct():
            tasks.append(_leave_task(lr, 'HR Approval', 'leaves:hr_action'))

    # Director pending
    if emp.role in ('admin_director', 'finance_director') or emp.acting_role in ('admin_director', 'finance_director') or request.user.is_superuser:
        for lr in LeaveRequest.objects.filter(
            status=LeaveRequest.STATUS_HR_APPROVED
        ).exclude(
            Q(employee__role__in=('admin_director', 'medical_director')) | Q(employee__reports_to_ceo=True)
        ).select_related('employee__user', 'leave_type'):
            tasks.append(_leave_task(lr, 'Director Approval', 'leaves:director_action'))

    # CEO pending
    if emp.is_ceo():
        for lr in LeaveRequest.objects.filter(
            status=LeaveRequest.STATUS_HR_APPROVED
        ).filter(
            Q(employee__role__in=('admin_director', 'medical_director')) | Q(employee__reports_to_ceo=True)
        ).select_related('employee__user', 'leave_type'):
            tasks.append(_leave_task(lr, 'CEO Approval', 'leaves:ceo_action'))

    # --- Medical sick leave endorsements ---
    if emp.is_manager() or emp.is_director():
        for sl in MedicalSickLeave.objects.filter(
            status=MedicalSickLeave.STATUS_PENDING_LINE_MANAGER, employee__supervisor=emp
        ).select_related('employee__user'):
            tasks.append({
                'module': 'Medical Leave',
                'module_icon': 'bi-heart-pulse-fill',
                'module_color': '#dc2626',
                'type': 'Line Manager Endorsement',
                'employee': sl.employee.get_full_name(),
                'department': str(sl.employee.department or ''),
                'detail': f'{sl.start_date} to {sl.end_date} ({sl.days_count}d)',
                'submitted': sl.date_of_issuance,
                'url': f'/medical-leave/{sl.pk}/endorse/line-manager/',
                'priority': 'high',
            })

    if emp.is_hr() or request.user.is_superuser:
        for sl in MedicalSickLeave.objects.filter(
            status=MedicalSickLeave.STATUS_PENDING_HR
        ).select_related('employee__user'):
            tasks.append({
                'module': 'Medical Leave',
                'module_icon': 'bi-heart-pulse-fill',
                'module_color': '#dc2626',
                'type': 'HR Endorsement',
                'employee': sl.employee.get_full_name(),
                'department': str(sl.employee.department or ''),
                'detail': f'{sl.start_date} to {sl.end_date} ({sl.days_count}d)',
                'submitted': sl.date_of_issuance,
                'url': f'/medical-leave/{sl.pk}/endorse/hr/',
                'priority': 'high',
            })

    # --- Appraisal tasks ---
    # Self assessment
    for ar in AppraisalRecord.objects.filter(
        status=AppraisalRecord.STATUS_EMPLOYEE, employee=emp
    ):
        tasks.append(_appraisal_task(ar, 'Self-Assessment', 'appraisals:employee_fill'))

    # Coworker
    for ar in AppraisalRecord.objects.filter(
        status=AppraisalRecord.STATUS_COWORKER, coworker_signed_by=emp
    ):
        tasks.append(_appraisal_task(ar, 'Coworker Review', 'appraisals:coworker_fill'))

    # Unit head
    for ar in AppraisalRecord.objects.filter(
        status=AppraisalRecord.STATUS_UNIT_HEAD
    ).filter(Q(employee__unit_head=emp) | Q(employee__unit_head__isnull=True, employee__supervisor=emp)):
        tasks.append(_appraisal_task(ar, 'Unit Head Review', 'appraisals:unit_head_fill'))

    # Manager
    for ar in AppraisalRecord.objects.filter(
        status=AppraisalRecord.STATUS_MANAGER, employee__supervisor=emp
    ):
        tasks.append(_appraisal_task(ar, 'Manager Review', 'appraisals:manager_fill'))

    # HR
    if emp.is_hr():
        for ar in AppraisalRecord.objects.filter(status=AppraisalRecord.STATUS_HR):
            tasks.append(_appraisal_task(ar, 'HR Review', 'appraisals:hr_fill'))

    # Director
    if emp.is_director():
        for ar in AppraisalRecord.objects.filter(status=AppraisalRecord.STATUS_DIRECTOR):
            tasks.append(_appraisal_task(ar, 'Director Review', 'appraisals:director_fill'))

    # CEO
    if emp.is_ceo():
        for ar in AppraisalRecord.objects.filter(status=AppraisalRecord.STATUS_CEO):
            tasks.append(_appraisal_task(ar, 'CEO Review', 'appraisals:ceo_fill'))

    # --- Consultations ---
    for c in LeaveConsultation.objects.filter(
        consulted_with=emp, status=LeaveConsultation.STATUS_PENDING
    ).select_related('leave_request__employee__user', 'leave_request__leave_type'):
        tasks.append({
            'module': 'Leave Consultation',
            'module_icon': 'bi-chat-dots-fill',
            'module_color': '#7c3aed',
            'type': 'Opinion Requested',
            'employee': c.leave_request.employee.get_full_name(),
            'department': str(c.leave_request.employee.department or ''),
            'detail': f'{c.leave_request.leave_type} ({c.leave_request.start_date} to {c.leave_request.end_date})',
            'submitted': c.created_at.date() if hasattr(c, 'created_at') and c.created_at else today,
            'url': f'/leaves/consultation/{c.pk}/respond/',
            'priority': 'normal',
        })

    # --- Discipline proposals ---
    if emp.is_hr() or emp.role == 'admin_director' or emp.acting_role == 'admin_director':
        for dr in DisciplineRecord.objects.filter(is_proposal=True).select_related('employee__user'):
            tasks.append({
                'module': 'Discipline',
                'module_icon': 'bi-exclamation-triangle-fill',
                'module_color': '#d97706',
                'type': 'Review Proposal',
                'employee': dr.employee.get_full_name(),
                'department': str(dr.employee.department or ''),
                'detail': f'{dr.get_action_type_display()} - {dr.reason[:60]}',
                'submitted': dr.created_at.date() if hasattr(dr, 'created_at') and dr.created_at else today,
                'url': f'/discipline/{dr.pk}/',
                'priority': 'high',
            })

    # Sort by submitted date (oldest first = most urgent)
    tasks.sort(key=lambda t: t.get('submitted') or today)

    # Task counts by module
    task_counts = {}
    for t in tasks:
        mod = t['module']
        task_counts[mod] = task_counts.get(mod, 0) + 1

    tab = request.GET.get('tab', 'all')
    if tab != 'all':
        tasks = [t for t in tasks if t['module'] == tab]

    return render(request, 'notifications/my_tasks.html', {
        'tasks': tasks,
        'task_counts': task_counts,
        'total_tasks': sum(task_counts.values()),
        'current_tab': tab,
    })


def _leave_task(lr, action_type, url_name):
    from django.urls import reverse
    pending_days = (timezone.now().date() - lr.created_at.date()).days if lr.created_at else 0
    return {
        'module': 'Leave',
        'module_icon': 'bi-calendar-plus',
        'module_color': '#0A4D68',
        'type': action_type,
        'employee': lr.employee.get_full_name(),
        'department': str(lr.employee.department or ''),
        'detail': f'{lr.leave_type} | {lr.start_date} to {lr.end_date} ({lr.total_days}d)',
        'submitted': lr.created_at.date() if lr.created_at else None,
        'pending_days': pending_days,
        'url': reverse(url_name, kwargs={'pk': lr.pk}),
        'priority': 'high' if pending_days >= 2 else 'normal',
    }


def _appraisal_task(ar, action_type, url_name):
    from django.urls import reverse
    return {
        'module': 'Appraisals',
        'module_icon': 'bi-clipboard-check',
        'module_color': '#0891b2',
        'type': action_type,
        'employee': ar.employee.get_full_name() if hasattr(ar, 'employee') else '',
        'department': str(ar.employee.department or '') if hasattr(ar, 'employee') else '',
        'detail': f'Period: {ar.period}' if hasattr(ar, 'period') else '',
        'submitted': ar.created_at.date() if hasattr(ar, 'created_at') and ar.created_at else None,
        'url': reverse(url_name, args=[ar.pk]),
        'priority': 'normal',
    }


# ---------------------------------------------------------------------------
# Notification Preferences
# ---------------------------------------------------------------------------

@login_required
def preferences(request):
    """User notification preferences page."""
    prefs, _ = NotificationPreference.objects.get_or_create(user=request.user)

    if request.method == 'POST':
        prefs.email_enabled    = request.POST.get('email_enabled') == '1'
        prefs.whatsapp_enabled = request.POST.get('whatsapp_enabled') == '1'
        prefs.cat_leave        = request.POST.get('cat_leave') == '1'
        prefs.cat_appraisal    = request.POST.get('cat_appraisal') == '1'
        prefs.cat_contract     = request.POST.get('cat_contract') == '1'
        prefs.cat_discipline   = request.POST.get('cat_discipline') == '1'
        prefs.cat_payroll      = request.POST.get('cat_payroll') == '1'
        prefs.cat_recognition  = request.POST.get('cat_recognition') == '1'
        prefs.cat_announcement = request.POST.get('cat_announcement') == '1'
        prefs.cat_birthday     = request.POST.get('cat_birthday') == '1'
        prefs.cat_reminder     = request.POST.get('cat_reminder') == '1'
        prefs.preferred_language = request.POST.get('preferred_language', 'en')

        quiet_start = request.POST.get('quiet_start', '').strip()
        quiet_end   = request.POST.get('quiet_end', '').strip()
        from datetime import time as _time
        try:
            h, m = quiet_start.split(':')
            prefs.quiet_start = _time(int(h), int(m))
        except Exception:
            prefs.quiet_start = None
        try:
            h, m = quiet_end.split(':')
            prefs.quiet_end = _time(int(h), int(m))
        except Exception:
            prefs.quiet_end = None

        prefs.save()
        messages.success(request, "Notification preferences saved.")
        return redirect('notifications:preferences')

    return render(request, 'notifications/preferences.html', {'prefs': prefs})


# ---------------------------------------------------------------------------
# Announcements
# ---------------------------------------------------------------------------

@login_required
def announcement_list(request):
    """List published announcements visible to the current user."""
    now = timezone.now()
    qs = Announcement.objects.filter(status=Announcement.STATUS_PUBLISHED)

    # Filter expired
    qs = qs.filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))

    # Filter by audience
    try:
        emp = request.user.employee
        dept = emp.department
        role = emp.role
    except Exception:
        dept = None
        role = ''

    announcements = []
    for ann in qs:
        if ann.audience == Announcement.AUDIENCE_ALL:
            announcements.append(ann)
        elif ann.audience == Announcement.AUDIENCE_DEPARTMENT and dept:
            if ann.departments.filter(pk=dept.pk).exists():
                announcements.append(ann)
        elif ann.audience == Announcement.AUDIENCE_ROLE and role:
            target_roles = [r.strip() for r in ann.target_roles.split(',') if r.strip()]
            if role in target_roles:
                announcements.append(ann)

    # Get user's acknowledgments
    acked_ids = set(
        AnnouncementAck.objects.filter(user=request.user).values_list('announcement_id', flat=True)
    )

    return render(request, 'notifications/announcements.html', {
        'announcements': announcements,
        'acked_ids': acked_ids,
    })


@login_required
def announcement_detail(request, pk):
    ann = get_object_or_404(Announcement, pk=pk, status=Announcement.STATUS_PUBLISHED)
    acked = AnnouncementAck.objects.filter(announcement=ann, user=request.user).exists()

    if request.method == 'POST' and ann.requires_ack and not acked:
        AnnouncementAck.objects.create(announcement=ann, user=request.user)
        messages.success(request, "Announcement acknowledged.")
        return redirect('notifications:announcement_detail', pk=pk)

    ack_count = ann.acknowledgments.count() if request.user.is_superuser or (hasattr(request.user, 'employee') and request.user.employee.is_hr()) else None

    return render(request, 'notifications/announcement_detail.html', {
        'ann': ann,
        'acked': acked,
        'ack_count': ack_count,
    })


@login_required
def announcement_manage(request):
    """HR-only: create and manage announcements."""
    emp = getattr(request.user, 'employee', None)
    if not emp or not (emp.is_hr() or request.user.is_superuser):
        messages.error(request, "Access denied.")
        return redirect('dashboard:home')

    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        body  = request.POST.get('body', '').strip()
        priority = request.POST.get('priority', 'normal')
        audience = request.POST.get('audience', 'all')
        requires_ack = request.POST.get('requires_ack') == '1'
        status = request.POST.get('status', 'draft')

        if not title or not body:
            messages.error(request, "Title and body are required.")
        else:
            ann = Announcement.objects.create(
                title=title,
                body=body,
                author=request.user,
                priority=priority,
                audience=audience,
                requires_ack=requires_ack,
                status=status,
            )
            # Handle department targets
            if audience == 'department':
                dept_ids = request.POST.getlist('departments')
                if dept_ids:
                    from accounts.models import Department
                    ann.departments.set(Department.objects.filter(pk__in=dept_ids))

            # Handle role targets
            if audience == 'role':
                ann.target_roles = request.POST.get('target_roles', '')
                ann.save(update_fields=['target_roles'])

            # Handle attachment
            if request.FILES.get('attachment'):
                ann.attachment = request.FILES['attachment']
                ann.save(update_fields=['attachment'])

            # If published, send notifications
            if status == 'published':
                _send_announcement_notifications(ann)

            messages.success(request, f"Announcement '{title}' created.")
            return redirect('notifications:announcement_manage')

    all_announcements = Announcement.objects.all()[:50]
    from accounts.models import Department
    departments = Department.objects.all()

    return render(request, 'notifications/announcement_manage.html', {
        'announcements': all_announcements,
        'departments': departments,
    })


@login_required
def announcement_ack_report(request, pk):
    """HR-only: view who has / hasn't acknowledged an announcement."""
    emp = getattr(request.user, 'employee', None)
    if not emp or not (emp.is_hr() or request.user.is_superuser):
        messages.error(request, "Access denied.")
        return redirect('dashboard:home')

    ann = get_object_or_404(Announcement, pk=pk)
    if not ann.requires_ack:
        messages.info(request, "This announcement does not require acknowledgment.")
        return redirect('notifications:announcement_manage')

    from accounts.models import Employee
    # Determine target audience
    target_employees = Employee.objects.filter(is_active=True).select_related('user', 'department')

    if ann.audience == Announcement.AUDIENCE_DEPARTMENT:
        dept_ids = list(ann.departments.values_list('pk', flat=True))
        if dept_ids:
            target_employees = target_employees.filter(department_id__in=dept_ids)
    elif ann.audience == Announcement.AUDIENCE_ROLE:
        roles = [r.strip() for r in ann.target_roles.split(',') if r.strip()]
        if roles:
            target_employees = target_employees.filter(role__in=roles)

    acked_user_ids = set(
        AnnouncementAck.objects.filter(announcement=ann).values_list('user_id', flat=True)
    )

    acked = []
    pending = []
    for e in target_employees:
        if e.user_id in acked_user_ids:
            ack = AnnouncementAck.objects.get(announcement=ann, user=e.user)
            acked.append({'employee': e, 'acked_at': ack.acked_at})
        else:
            pending.append(e)

    return render(request, 'notifications/announcement_ack_report.html', {
        'ann': ann,
        'acked': acked,
        'pending': pending,
        'total': len(acked) + len(pending),
        'ack_pct': round(len(acked) / max(len(acked) + len(pending), 1) * 100),
    })


def _send_announcement_notifications(ann):
    """Send in-app notification to target audience for a published announcement."""
    from accounts.models import Employee
    from .utils import notify

    target_employees = Employee.objects.filter(is_active=True).select_related('user')

    if ann.audience == Announcement.AUDIENCE_DEPARTMENT:
        dept_ids = list(ann.departments.values_list('pk', flat=True))
        if dept_ids:
            target_employees = target_employees.filter(department_id__in=dept_ids)
    elif ann.audience == Announcement.AUDIENCE_ROLE:
        roles = [r.strip() for r in ann.target_roles.split(',') if r.strip()]
        if roles:
            target_employees = target_employees.filter(role__in=roles)

    for emp in target_employees:
        notify(
            emp.user,
            f'Announcement: {ann.title}',
            ann.body[:200] + ('...' if len(ann.body) > 200 else ''),
            notification_type='announcement',
            url=f'/notifications/announcements/{ann.pk}/',
            source_module='system',
            priority=ann.priority,
        )


# ---------------------------------------------------------------------------
# Admin Dashboard
# ---------------------------------------------------------------------------

@login_required
def admin_dashboard(request):
    """Notification analytics for HR/admin."""
    emp = getattr(request.user, 'employee', None)
    if not emp or not (emp.is_hr() or request.user.is_superuser):
        messages.error(request, "Access denied.")
        return redirect('dashboard:home')

    from datetime import timedelta
    now = timezone.now()
    last_7d = now - timedelta(days=7)
    last_30d = now - timedelta(days=30)

    all_notifs = Notification.objects.all()

    stats = {
        'total_7d': all_notifs.filter(created_at__gte=last_7d).count(),
        'total_30d': all_notifs.filter(created_at__gte=last_30d).count(),
        'unread_total': all_notifs.filter(is_read=False, is_archived=False).count(),
        'action_pending': all_notifs.filter(action_required=True, action_completed=False).count(),
    }

    # Notifications by type (last 30 days)
    by_type = (
        all_notifs.filter(created_at__gte=last_30d)
        .values('notification_type')
        .annotate(cnt=Count('id'))
        .order_by('-cnt')
    )

    # Notifications by module (last 30 days)
    by_module = (
        all_notifs.filter(created_at__gte=last_30d)
        .exclude(source_module='')
        .values('source_module')
        .annotate(cnt=Count('id'))
        .order_by('-cnt')
    )

    # Users with most unread
    from django.contrib.auth.models import User
    top_unread = (
        all_notifs.filter(is_read=False, is_archived=False)
        .values('recipient__username', 'recipient__first_name', 'recipient__last_name')
        .annotate(cnt=Count('id'))
        .order_by('-cnt')[:10]
    )

    # Announcements stats
    ann_stats = {
        'total': Announcement.objects.count(),
        'published': Announcement.objects.filter(status='published').count(),
        'ack_total': AnnouncementAck.objects.count(),
    }

    return render(request, 'notifications/admin_dashboard.html', {
        'stats': stats,
        'by_type': by_type,
        'by_module': by_module,
        'top_unread': top_unread,
        'ann_stats': ann_stats,
        'type_choices': dict(Notification.TYPE_CHOICES),
        'module_choices': dict(Notification.MODULE_CHOICES),
    })


# ---------------------------------------------------------------------------
# Test Email (superuser only)
# ---------------------------------------------------------------------------

@login_required
def test_email(request):
    if not request.user.is_superuser:
        return HttpResponse('Forbidden', status=403)

    from django.conf import settings
    from django.core.mail import EmailMultiAlternatives

    lines = []
    lines.append(f"EMAIL_NOTIFICATIONS_ENABLED : {getattr(settings, 'EMAIL_NOTIFICATIONS_ENABLED', '(not set)')}")
    lines.append(f"EMAIL_BACKEND               : {getattr(settings, 'EMAIL_BACKEND', '(not set)')}")
    lines.append(f"EMAIL_HOST                  : {getattr(settings, 'EMAIL_HOST', '(not set)')}")
    lines.append(f"EMAIL_PORT                  : {getattr(settings, 'EMAIL_PORT', '(not set)')}")
    lines.append(f"EMAIL_USE_TLS               : {getattr(settings, 'EMAIL_USE_TLS', '(not set)')}")
    lines.append(f"EMAIL_HOST_USER             : {getattr(settings, 'EMAIL_HOST_USER', '(not set)')}")
    lines.append(f"EMAIL_HOST_PASSWORD         : {'*** (set)' if getattr(settings, 'EMAIL_HOST_PASSWORD', '') else '(EMPTY!)'}")
    lines.append(f"DEFAULT_FROM_EMAIL          : {getattr(settings, 'DEFAULT_FROM_EMAIL', '(not set)')}")
    lines.append(f"Your email (logged-in user) : {request.user.email or '(EMPTY!)'}")
    lines.append("")

    if not request.user.email:
        lines.append("ERROR: Your user account has no email address -- cannot send test.")
    else:
        try:
            msg = EmailMultiAlternatives(
                subject='[AEF HRM] Test Email',
                body='This is a test email from AEF HRM.',
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[request.user.email],
            )
            msg.send()
            lines.append(f"SUCCESS: email sent to {request.user.email}")
        except Exception as e:
            lines.append(f"FAILED: {e}")

    return HttpResponse("<pre style='font-family:monospace;padding:24px'>" + "\n".join(lines) + "</pre>")


# ---------------------------------------------------------------------------
# WhatsApp Configuration (superuser only)
# ---------------------------------------------------------------------------

@login_required
def whatsapp_config(request):
    """Configure Meta WhatsApp Business Cloud API credentials."""
    if not request.user.is_superuser:
        messages.error(request, "Access denied. Superuser only.")
        return redirect('dashboard:home')

    config = WhatsAppConfig.load()
    logs = WhatsAppLog.objects.all()[:100]

    # Stats
    from django.db.models import Count
    total_sent = WhatsAppLog.objects.exclude(status=WhatsAppLog.STATUS_FAILED).count()
    total_failed = WhatsAppLog.objects.filter(status=WhatsAppLog.STATUS_FAILED).count()
    total_today = WhatsAppLog.objects.filter(
        created_at__date=timezone.now().date()
    ).count()

    if request.method == 'POST':
        action = request.POST.get('action', 'save')

        if action == 'save':
            config.phone_number_id = request.POST.get('phone_number_id', '').strip()
            config.waba_id = request.POST.get('waba_id', '').strip()
            config.app_secret = request.POST.get('app_secret', '').strip()
            config.webhook_verify_token = request.POST.get('webhook_verify_token', '').strip()
            config.graph_api_version = request.POST.get('graph_api_version', 'v21.0').strip()
            config.is_active = request.POST.get('is_active') == '1'
            config.default_country_code = request.POST.get('default_country_code', '+237').strip()
            config.updated_by = request.user

            # Only update access token if a new one was provided (don't overwrite with blank)
            new_token = request.POST.get('access_token', '').strip()
            if new_token:
                config.access_token = new_token

            config.save()
            messages.success(request, "WhatsApp configuration saved.")
            return redirect('notifications:whatsapp_config')

        elif action == 'test':
            # Send a test message to the current user
            try:
                phone = request.user.employee.phone.strip()
            except Exception:
                phone = ''
            if not phone:
                messages.error(request, "Your employee profile has no phone number.")
            elif not config.is_active or not config.phone_number_id or not config.access_token:
                messages.error(request, "WhatsApp is not configured or not active.")
            else:
                from .utils import _send_whatsapp
                _send_whatsapp(
                    request.user,
                    'WhatsApp Test',
                    'This is a test message from AEF HRM. If you received this, WhatsApp integration is working correctly.',
                    url='/notifications/whatsapp/',
                )
                messages.success(request, f"Test message sent to {phone}. Check the delivery log below.")
                return redirect('notifications:whatsapp_config')

    return render(request, 'notifications/whatsapp_config.html', {
        'config': config,
        'logs': logs,
        'total_sent': total_sent,
        'total_failed': total_failed,
        'total_today': total_today,
    })


@login_required
def whatsapp_log(request):
    """View WhatsApp delivery logs (superuser/HR only)."""
    emp = getattr(request.user, 'employee', None)
    if not request.user.is_superuser and (not emp or not emp.is_hr()):
        messages.error(request, "Access denied.")
        return redirect('dashboard:home')

    status_filter = request.GET.get('status', '')
    qs = WhatsAppLog.objects.select_related('recipient').all()
    if status_filter:
        qs = qs.filter(status=status_filter)

    return render(request, 'notifications/whatsapp_log.html', {
        'logs': qs[:500],
        'status_filter': status_filter,
        'status_choices': WhatsAppLog.STATUS_CHOICES,
    })
