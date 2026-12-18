"""
Management command: send_pending_reminders

Sends in-app (+ email) reminders to people who have pending actions
waiting on them. Safe to run daily via cron — only reminders for items
that have been sitting untouched for at least MIN_HOURS_OLD hours are sent,
and each item is only reminded once per day (checked via notification title
deduplication within the last 20 hours).

Usage:
    python manage.py send_pending_reminders
    python manage.py send_pending_reminders --dry-run
"""
from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta


MIN_HOURS_OLD = 24   # only remind if item has been pending this long


class Command(BaseCommand):
    help = 'Send reminder notifications for pending leave approvals and appraisals.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true',
                            help='Print what would be sent without actually sending.')

    def handle(self, *args, **options):
        dry = options['dry_run']
        now = timezone.now()
        cutoff = now - timedelta(hours=MIN_HOURS_OLD)
        recent = now - timedelta(hours=20)   # dedupe window

        from notifications.models import Notification
        from notifications.utils import notify

        sent = 0

        def already_reminded(user, title_contains):
            """Return True if we already sent a reminder with this title in the last 20 h."""
            return Notification.objects.filter(
                recipient=user,
                title__icontains=title_contains,
                created_at__gte=recent,
                notification_type='reminder',
            ).exists()

        def send(user, title, msg, url=''):
            nonlocal sent
            if dry:
                self.stdout.write(f'  [DRY RUN] → {user.username}: {title}')
            else:
                notify(user, title, msg, notification_type='reminder', url=url)
            sent += 1

        # ── Leave Requests ──────────────────────────────────────────────────
        from leaves.models import LeaveRequest
        from accounts.models import Employee

        # Pending (awaiting unit head / manager)
        pending_leaves = LeaveRequest.objects.filter(
            status=LeaveRequest.STATUS_PENDING,
            updated_at__lte=cutoff,
        ).select_related('employee__user', 'employee__unit_head__user',
                         'employee__supervisor__user')

        self.stdout.write(f'Pending leave requests (>{MIN_HOURS_OLD}h): {pending_leaves.count()}')

        for lr in pending_leaves:
            emp = lr.employee
            # Only notify the CURRENT stage approver:
            # if employee has a unit head, it's their stage — don't bother the manager yet
            if emp.unit_head:
                approvers = {emp.unit_head}
            elif emp.supervisor:
                approvers = {emp.supervisor}
            else:
                approvers = set()
            for approver in approvers:
                title = 'Reminder: Leave Request Awaiting Your Approval'
                if not already_reminded(approver.user, 'Leave Request Awaiting'):
                    send(
                        approver.user,
                        title,
                        f'You have a leave request from {emp.get_full_name()} '
                        f'({lr.leave_type}, {lr.start_date} – {lr.end_date}) '
                        f'that is still awaiting your approval.',
                        url='/leaves/all/',
                    )

        # Unit head approved — awaiting manager
        uh_approved = LeaveRequest.objects.filter(
            status=LeaveRequest.STATUS_UNIT_HEAD_APPROVED,
            updated_at__lte=cutoff,
        ).select_related('employee__user', 'employee__supervisor__user')

        for lr in uh_approved:
            emp = lr.employee
            if emp.supervisor:
                title = 'Reminder: Leave Request Awaiting Your Approval'
                if not already_reminded(emp.supervisor.user, 'Leave Request Awaiting'):
                    send(
                        emp.supervisor.user,
                        title,
                        f'A leave request from {emp.get_full_name()} '
                        f'({lr.leave_type}, {lr.start_date} – {lr.end_date}) '
                        f'is awaiting your approval.',
                        url='/leaves/all/',
                    )

        # Manager approved — awaiting HR
        mgr_approved = LeaveRequest.objects.filter(
            status=LeaveRequest.STATUS_MANAGER_APPROVED,
            updated_at__lte=cutoff,
        ).select_related('employee__user')

        if mgr_approved.exists():
            count = mgr_approved.count()
            hr_staff = Employee.objects.filter(role='hr', is_active=True).select_related('user')
            for hr_emp in hr_staff:
                title = 'Reminder: Leave Requests Awaiting HR Approval'
                if not already_reminded(hr_emp.user, 'Leave Requests Awaiting HR'):
                    send(
                        hr_emp.user,
                        title,
                        f'There {"is" if count == 1 else "are"} {count} leave request{"s" if count > 1 else ""} '
                        f'awaiting HR approval.',
                        url='/leaves/all/',
                    )

        # Nurse Superintendent approved — awaiting HR
        ns_approved = LeaveRequest.objects.filter(
            status=LeaveRequest.STATUS_NURSE_SUPT_APPROVED,
            updated_at__lte=cutoff,
        ).select_related('employee__user')

        if ns_approved.exists():
            count = ns_approved.count()
            hr_staff = Employee.objects.filter(role='hr', is_active=True).select_related('user')
            for hr_emp in hr_staff:
                title = 'Reminder: Leave Requests Awaiting HR Approval'
                if not already_reminded(hr_emp.user, 'Leave Requests Awaiting HR'):
                    send(
                        hr_emp.user,
                        title,
                        f'There {"is" if count == 1 else "are"} {count} leave request{"s" if count > 1 else ""} '
                        f'awaiting HR approval (from Nurse Superintendent stage).',
                        url='/leaves/hr/pending/',
                    )

        # HR approved — awaiting Deputy Director or Director
        from leaves.models import DeputyExemption
        from django.urls import reverse
        hr_approved = LeaveRequest.objects.filter(
            status=LeaveRequest.STATUS_HR_APPROVED,
            updated_at__lte=cutoff,
        ).select_related('employee__user', 'employee__department')

        deputy_pending = []
        director_direct = []
        for lr in hr_approved:
            emp = lr.employee
            if emp.role in ('admin_director', 'medical_director') or emp.reports_to_ceo:
                continue  # CEO handles these
            if DeputyExemption.is_exempt(emp):
                director_direct.append(lr)
            else:
                deputy_pending.append(lr)

        if deputy_pending:
            deputies = Employee.objects.filter(
                role='deputy_admin_director', is_active=True
            ).select_related('user')
            for dep in deputies:
                title = 'Reminder: Leave Requests Awaiting Deputy Director Approval'
                if not already_reminded(dep.user, 'Awaiting Deputy Director'):
                    send(
                        dep.user,
                        title,
                        f'{len(deputy_pending)} leave request{"s" if len(deputy_pending) > 1 else ""} '
                        f'awaiting your approval as Deputy Director.',
                        url='/leaves/deputy/pending/',
                    )

        if director_direct:
            directors = Employee.objects.filter(
                role__in=('admin_director', 'finance_director'), is_active=True
            ).select_related('user')
            for d in directors:
                title = 'Reminder: Leave Requests Awaiting Director Approval'
                if not already_reminded(d.user, 'Awaiting Director'):
                    send(
                        d.user,
                        title,
                        f'{len(director_direct)} leave request{"s" if len(director_direct) > 1 else ""} '
                        f'awaiting your final approval.',
                        url='/leaves/director/pending/',
                    )

        # Deputy approved — awaiting Director
        deputy_approved = LeaveRequest.objects.filter(
            status=LeaveRequest.STATUS_DEPUTY_APPROVED,
            updated_at__lte=cutoff,
        ).select_related('employee__user')

        if deputy_approved.exists():
            count = deputy_approved.count()
            directors = Employee.objects.filter(
                role__in=('admin_director', 'finance_director'), is_active=True
            ).select_related('user')
            for d in directors:
                title = 'Reminder: Leave Requests Awaiting Director Approval'
                if not already_reminded(d.user, 'Awaiting Director'):
                    send(
                        d.user,
                        title,
                        f'{count} leave request{"s" if count > 1 else ""} '
                        f'awaiting your final approval (Deputy-approved stage).',
                        url='/leaves/director/pending/',
                    )

        # ── Appraisals ──────────────────────────────────────────────────────
        from appraisals.models import AppraisalRecord
        from datetime import date

        today = date.today()

        # Employee has not yet submitted (deadline not yet passed)
        pending_emp = AppraisalRecord.objects.filter(
            status=AppraisalRecord.STATUS_EMPLOYEE,
            hr_unlocked=False,
            cycle__is_distributed=False,
        ).exclude(
            cycle__employee_deadline__lt=today,  # exclude already-overdue (those get warning letters)
        ).filter(
            updated_at__lte=cutoff,
        ).select_related('employee__user', 'cycle')

        self.stdout.write(f'Pending employee appraisals: {pending_emp.count()}')
        for rec in pending_emp:
            emp = rec.employee
            deadline_str = rec.cycle.employee_deadline.strftime('%d %B %Y') if rec.cycle.employee_deadline else 'soon'
            title = 'Reminder: Appraisal Awaiting Your Submission'
            if not already_reminded(emp.user, 'Appraisal Awaiting Your Submission'):
                send(
                    emp.user,
                    title,
                    f'Your self-assessment for the appraisal cycle "{rec.cycle}" '
                    f'has not been submitted yet. The deadline is {deadline_str}. '
                    f'Please log in and complete your appraisal.',
                    url='/appraisals/my/',
                )

        # Each HR-side pending stage — remind the responsible role group
        stage_map = [
            (AppraisalRecord.STATUS_HR,       'hr',       'Reminder: Appraisal Awaiting HR Review'),
            (AppraisalRecord.STATUS_DIRECTOR,  'admin_director', 'Reminder: Appraisal Awaiting Director Review'),
            (AppraisalRecord.STATUS_CEO,       'ceo',      'Reminder: Appraisal Awaiting CEO Review'),
        ]
        for status, role, title in stage_map:
            recs = AppraisalRecord.objects.filter(
                status=status,
                cycle__is_distributed=False,
                updated_at__lte=cutoff,
            )
            if recs.exists():
                count = recs.count()
                reviewers = Employee.objects.filter(role=role, is_active=True).select_related('user')
                for reviewer in reviewers:
                    if not already_reminded(reviewer.user, title):
                        send(
                            reviewer.user,
                            title,
                            f'There {"is" if count == 1 else "are"} {count} appraisal{"s" if count > 1 else ""} '
                            f'awaiting your review.',
                            url='/appraisals/hr/',
                        )

        # ── Discipline Cases ────────────────────────────────────────────
        from discipline.models import DisciplineRecord, Grievance

        # Unresolved cases older than MIN_HOURS_OLD
        open_cases = DisciplineRecord.objects.filter(
            status__in=('open', 'under_investigation', 'hearing_scheduled'),
            is_proposal=False,
            updated_at__lte=cutoff,
        ).select_related('employee__user')

        if open_cases.exists():
            count = open_cases.count()
            hr_staff = Employee.objects.filter(role='hr', is_active=True).select_related('user')
            for hr_emp in hr_staff:
                title = 'Reminder: Unresolved Discipline Cases'
                if not already_reminded(hr_emp.user, 'Unresolved Discipline'):
                    send(
                        hr_emp.user,
                        title,
                        f'There {"is" if count == 1 else "are"} {count} unresolved discipline case{"s" if count > 1 else ""} '
                        f'requiring attention.',
                        url='/discipline/',
                    )

        # Pending grievances
        pending_grievances = Grievance.objects.filter(
            status__in=('submitted', 'under_review'),
            updated_at__lte=cutoff,
        )
        if pending_grievances.exists():
            count = pending_grievances.count()
            hr_staff = Employee.objects.filter(role='hr', is_active=True).select_related('user')
            for hr_emp in hr_staff:
                title = 'Reminder: Pending Grievances'
                if not already_reminded(hr_emp.user, 'Pending Grievances'):
                    send(
                        hr_emp.user,
                        title,
                        f'{count} grievance{"s" if count > 1 else ""} awaiting review.',
                        url='/discipline/grievances/',
                    )

        # Pending appeals
        from discipline.models import DisciplineAppeal
        pending_appeals = DisciplineAppeal.objects.filter(
            status='pending',
        ).select_related('record')
        if pending_appeals.exists():
            count = pending_appeals.count()
            for ad in Employee.objects.filter(role='admin_director', is_active=True).select_related('user'):
                title = 'Reminder: Pending Discipline Appeals'
                if not already_reminded(ad.user, 'Pending Discipline Appeals'):
                    send(
                        ad.user,
                        title,
                        f'{count} discipline appeal{"s" if count > 1 else ""} awaiting review.',
                        url='/discipline/',
                    )

        self.stdout.write(f'Discipline cases (open>{MIN_HOURS_OLD}h): {open_cases.count()}')

        if dry:
            self.stdout.write(self.style.WARNING(f'Dry run complete — {sent} reminder(s) would be sent.'))
        else:
            self.stdout.write(self.style.SUCCESS(f'Reminders sent: {sent}'))
