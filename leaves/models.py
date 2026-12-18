from django.db import models
from django.utils import timezone
from django.contrib.auth.models import User
from accounts.models import Employee


class PublicHoliday(models.Model):
    """Organisation-observed public holidays — excluded from leave day counts."""
    name = models.CharField(max_length=150)
    date = models.DateField()
    recurring = models.BooleanField(
        default=True,
        help_text="If checked, this holiday repeats every year on the same date."
    )

    class Meta:
        ordering = ['date']
        unique_together = ['name', 'date']

    def __str__(self):
        return f'{self.name} ({self.date})'


class LeaveType(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    requires_document = models.BooleanField(default=False)
    color = models.CharField(max_length=20, default='primary')
    is_active = models.BooleanField(default=True)
    is_deductible = models.BooleanField(
        default=True,
        help_text="If checked, approved days are subtracted from annual leave balance."
    )

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class LeaveRequest(models.Model):
    STATUS_PENDING = 'pending'
    STATUS_UNIT_HEAD_APPROVED = 'unit_head_approved'
    STATUS_MANAGER_APPROVED = 'manager_approved'
    STATUS_NURSE_SUPT_APPROVED = 'nurse_supt_approved'
    STATUS_HR_APPROVED = 'hr_approved'
    STATUS_DEPUTY_APPROVED = 'deputy_approved'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED_UNIT_HEAD = 'rejected_unit_head'
    STATUS_REJECTED_MANAGER = 'rejected_manager'
    STATUS_REJECTED_NURSE_SUPT = 'rejected_nurse_supt'
    STATUS_REJECTED_HR = 'rejected_hr'
    STATUS_REJECTED_DEPUTY = 'rejected_deputy'
    STATUS_REJECTED_DIRECTOR = 'rejected_director'
    STATUS_CANCELLED = 'cancelled'
    ACTIVE_STATUSES = (
        STATUS_PENDING, STATUS_UNIT_HEAD_APPROVED, STATUS_MANAGER_APPROVED,
        STATUS_NURSE_SUPT_APPROVED, STATUS_HR_APPROVED, STATUS_DEPUTY_APPROVED,
        STATUS_APPROVED,
    )

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending Approval'),
        (STATUS_UNIT_HEAD_APPROVED, 'Pending Manager Approval'),
        (STATUS_MANAGER_APPROVED, 'Pending HR Approval'),
        (STATUS_NURSE_SUPT_APPROVED, 'Pending HR Approval'),
        (STATUS_HR_APPROVED, 'Pending Deputy Director Approval'),
        (STATUS_DEPUTY_APPROVED, 'Pending Director Approval'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_REJECTED_UNIT_HEAD, 'Rejected by Unit Head'),
        (STATUS_REJECTED_MANAGER, 'Rejected by Manager'),
        (STATUS_REJECTED_NURSE_SUPT, 'Rejected by Nurse Superintendent'),
        (STATUS_REJECTED_HR, 'Rejected by HR'),
        (STATUS_REJECTED_DEPUTY, 'Rejected by Deputy Director'),
        (STATUS_REJECTED_DIRECTOR, 'Rejected by Director'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='leave_requests')
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT)
    start_date = models.DateField()
    end_date = models.DateField()
    total_days = models.PositiveIntegerField(default=0)
    reason = models.TextField()
    supporting_document = models.FileField(upload_to='leave_docs/', null=True, blank=True)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_PENDING)
    backup_employee = models.ForeignKey(
        Employee, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='backup_leaves',
        help_text='Colleague covering during this leave.'
    )

    # Unit Head action (optional first step)
    unit_head_action_by = models.ForeignKey(
        Employee, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='unit_head_actions'
    )
    unit_head_action_date = models.DateTimeField(null=True, blank=True)
    unit_head_remarks = models.TextField(blank=True)

    # Manager action
    manager_action_by = models.ForeignKey(
        Employee, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='manager_actions'
    )
    manager_action_date = models.DateTimeField(null=True, blank=True)
    manager_remarks = models.TextField(blank=True)

    # Nurse Superintendent action (optional — only for nursing staff)
    nurse_supt_action_by = models.ForeignKey(
        Employee, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='nurse_supt_actions'
    )
    nurse_supt_action_date = models.DateTimeField(null=True, blank=True)
    nurse_supt_remarks = models.TextField(blank=True)

    # HR action
    hr_action_by = models.ForeignKey(
        Employee, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='hr_actions'
    )
    hr_action_date = models.DateTimeField(null=True, blank=True)
    hr_remarks = models.TextField(blank=True)

    # Deputy Administrative Director action (after HR)
    deputy_action_by = models.ForeignKey(
        Employee, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='deputy_actions'
    )
    deputy_action_date = models.DateTimeField(null=True, blank=True)
    deputy_remarks = models.TextField(blank=True)
    deputy_is_delegated = models.BooleanField(
        default=False,
        help_text='True if Deputy approved under delegated Administrative Director authority.'
    )

    # Administration Director action (final approval)
    director_action_by = models.ForeignKey(
        Employee, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='director_actions'
    )
    director_action_date = models.DateTimeField(null=True, blank=True)
    director_remarks = models.TextField(blank=True)

    # Signature snapshots — stored at approval time, permanent regardless of redeploys
    employee_sig_b64    = models.TextField(blank=True, default='')
    unit_head_sig_b64   = models.TextField(blank=True, default='')
    manager_sig_b64     = models.TextField(blank=True, default='')
    nurse_supt_sig_b64  = models.TextField(blank=True, default='')
    hr_sig_b64          = models.TextField(blank=True, default='')
    deputy_sig_b64      = models.TextField(blank=True, default='')
    director_sig_b64    = models.TextField(blank=True, default='')

    is_advance = models.BooleanField(
        default=False,
        help_text="Leave approved against next year's entitlement (balance was exhausted)."
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.employee} - {self.leave_type} ({self.start_date} to {self.end_date})"

    @property
    def resume_date(self):
        """First working day (Mon–Fri) after the leave ends."""
        from datetime import timedelta
        d = self.end_date + timedelta(days=1)
        while d.weekday() >= 5:  # 5=Sat, 6=Sun
            d += timedelta(days=1)
        return d

    def save(self, *args, **kwargs):
        if self.start_date and self.end_date:
            self.total_days = self._count_working_days(self.start_date, self.end_date)
        super().save(*args, **kwargs)

    @staticmethod
    def _count_working_days(start, end):
        """Count working days (exclude weekends and organisation public holidays)."""
        from datetime import timedelta
        # Get explicit holiday dates in range
        holidays = set(
            PublicHoliday.objects.filter(
                date__gte=start, date__lte=end, recurring=False
            ).values_list('date', flat=True)
        )
        # Also check recurring holidays (match month+day for any year)
        recurring_holidays = PublicHoliday.objects.filter(recurring=True).values_list('date', flat=True)
        recurring_md = {(d.month, d.day) for d in recurring_holidays}

        count = 0
        current = start
        while current <= end:
            if current.weekday() < 5:  # Mon–Fri
                if current not in holidays and (current.month, current.day) not in recurring_md:
                    count += 1
            current += timedelta(days=1)
        return count

    def get_status_label(self):
        """Return a context-aware status label (e.g. show NS step only for clinical staff)."""
        if self.status == self.STATUS_MANAGER_APPROVED and getattr(self.employee, 'requires_nurse_supt', False):
            return 'Pending Nurse Superintendent Approval'
        if self.status == self.STATUS_HR_APPROVED:
            if self.requires_deputy_approval():
                return 'Pending Deputy Director Approval'
            return 'Pending Director Approval'
        return self.get_status_display()

    def requires_deputy_approval(self):
        """Check if this leave request requires Deputy Admin Director approval."""
        from leaves.models import DeputyExemption
        return not DeputyExemption.is_exempt(self.employee)

    def get_status_badge(self):
        badges = {
            'pending': 'warning',
            'unit_head_approved': 'info',
            'manager_approved': 'info',
            'nurse_supt_approved': 'info',
            'hr_approved': 'primary',
            'deputy_approved': 'primary',
            'approved': 'success',
            'rejected_unit_head': 'danger',
            'rejected_manager': 'danger',
            'rejected_nurse_supt': 'danger',
            'rejected_hr': 'danger',
            'rejected_deputy': 'danger',
            'rejected_director': 'danger',
            'cancelled': 'secondary',
        }
        return badges.get(self.status, 'secondary')

    def get_status_icon(self):  # noqa
        icons = {
            'pending': 'clock',
            'unit_head_approved': 'hourglass-split',
            'manager_approved': 'hourglass-split',
            'nurse_supt_approved': 'hourglass-split',
            'hr_approved': 'hourglass-split',
            'deputy_approved': 'hourglass-split',
            'approved': 'check-circle',
            'rejected_unit_head': 'x-circle',
            'rejected_deputy': 'x-circle',
            'rejected_manager': 'x-circle',
            'rejected_nurse_supt': 'x-circle',
            'rejected_hr': 'x-circle',
            'rejected_director': 'x-circle',
            'cancelled': 'slash-circle',
        }
        return icons.get(self.status, 'circle')

    def can_cancel(self):
        return self.status in (
            self.STATUS_PENDING, self.STATUS_UNIT_HEAD_APPROVED,
            self.STATUS_MANAGER_APPROVED, self.STATUS_NURSE_SUPT_APPROVED,
            self.STATUS_HR_APPROVED, self.STATUS_DEPUTY_APPROVED,
        )

    def is_active(self):
        from datetime import date
        return self.status == self.STATUS_APPROVED and self.start_date <= date.today() <= self.end_date


class LeaveBalance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='leave_balances')
    year = models.PositiveIntegerField()
    total_entitlement = models.PositiveIntegerField(default=18)
    carried_forward = models.IntegerField(
        default=0,
        help_text="Days carried from previous year. Positive = unused days, Negative = advance leave debt."
    )

    class Meta:
        unique_together = ('employee', 'year')
        ordering = ['-year']

    def __str__(self):
        return f"{self.employee} - {self.year}"

    @property
    def total_available(self):
        """Annual entitlement + accumulated days carried forward from prior year."""
        return self.total_entitlement + self.carried_forward

    @property
    def used_days(self):
        if hasattr(self, 'tracker_used_days'):
            return self.tracker_used_days
        approved = self.employee.leave_requests.filter(
            status='approved',
            start_date__year=self.year,
            leave_type__is_deductible=True
        ).aggregate(total=models.Sum('total_days'))['total'] or 0
        return approved

    @property
    def remaining_days(self):
        return self.total_available - self.used_days

    @property
    def advance_taken(self):
        """Days approved as advance against next year's entitlement."""
        result = self.employee.leave_requests.filter(
            status='approved',
            start_date__year=self.year,
            leave_type__is_deductible=True,
            is_advance=True,
        ).aggregate(total=models.Sum('total_days'))['total'] or 0
        return result

    @property
    def usage_percentage(self):
        if self.total_available == 0:
            return 100 if self.used_days > 0 else 0
        return min(100, round((self.used_days / self.total_available) * 100))

    def non_deductible_by_type(self):
        """Returns list of {name, days} for approved non-deductible leaves this year."""
        from django.db.models import Sum
        rows = (
            self.employee.leave_requests
            .filter(status='approved', start_date__year=self.year, leave_type__is_deductible=False)
            .values('leave_type__name')
            .annotate(days=Sum('total_days'))
            .order_by('leave_type__name')
        )
        return [{'name': r['leave_type__name'], 'days': r['days']} for r in rows]

    def non_deductible_total(self):
        from django.db.models import Sum
        return (
            self.employee.leave_requests
            .filter(status='approved', start_date__year=self.year, leave_type__is_deductible=False)
            .aggregate(total=Sum('total_days'))['total'] or 0
        )


class LeaveConsultation(models.Model):
    """Private guidance request from an approver to a senior colleague before deciding on a leave."""
    STATUS_PENDING = 'pending'
    STATUS_PROCEED = 'proceed'
    STATUS_HOLD    = 'hold'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Awaiting Response'),
        (STATUS_PROCEED, 'Proceed — Approve'),
        (STATUS_HOLD,    'Hold — Do Not Approve Yet'),
    ]

    leave_request  = models.ForeignKey(LeaveRequest, on_delete=models.CASCADE,
                                       related_name='consultations')
    requested_by   = models.ForeignKey(Employee, on_delete=models.CASCADE,
                                       related_name='consultations_sent')
    consulted_with = models.ForeignKey(Employee, on_delete=models.CASCADE,
                                       related_name='consultations_received')
    private_note   = models.TextField(help_text='Private note — NOT visible to the employee.')
    status         = models.CharField(max_length=20, choices=STATUS_CHOICES,
                                      default=STATUS_PENDING)
    response_note  = models.TextField(blank=True)
    created_at     = models.DateTimeField(auto_now_add=True)
    responded_at   = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return (f'Consultation #{self.pk}: {self.requested_by} → {self.consulted_with} '
                f'[{self.leave_request}] ({self.status})')


class LeaveReversal(models.Model):
    """Audit trail for every HR-initiated leave reversal or modification."""
    ACTION_REVERSE  = 'reversed'
    ACTION_MODIFIED = 'modified'
    ACTION_CHOICES = [
        (ACTION_REVERSE,  'Leave Reversed / Cancelled'),
        (ACTION_MODIFIED, 'Leave Dates Modified'),
    ]

    leave_request    = models.ForeignKey(LeaveRequest, on_delete=models.CASCADE,
                                         related_name='reversals')
    action_type      = models.CharField(max_length=20, choices=ACTION_CHOICES)
    reason           = models.TextField(help_text='Mandatory reason for this reversal/modification.')
    reversed_by      = models.ForeignKey('auth.User',
                                         on_delete=models.SET_NULL, null=True,
                                         related_name='leave_reversals_made')
    reversed_at      = models.DateTimeField(auto_now_add=True)

    # Snapshot of values BEFORE the change
    original_status      = models.CharField(max_length=30)
    original_start_date  = models.DateField()
    original_end_date    = models.DateField()
    original_total_days  = models.PositiveIntegerField()

    # New values — only populated for modifications
    new_start_date  = models.DateField(null=True, blank=True)
    new_end_date    = models.DateField(null=True, blank=True)
    new_total_days  = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ['-reversed_at']

    def __str__(self):
        return (f'{self.get_action_type_display()} — '
                f'{self.leave_request.employee.get_full_name()} '
                f'(#{self.leave_request.pk}) by {self.reversed_by}')


class TentativeLeavePlan(models.Model):
    STATUS_DRAFT     = 'draft'
    STATUS_SUBMITTED = 'submitted'
    STATUS_CONFIRMED = 'confirmed'
    STATUS_REJECTED  = 'rejected'
    STATUS_CHOICES = [
        ('draft',     'Draft'),
        ('submitted', 'Submitted to Manager'),
        ('confirmed', 'Manager Confirmed'),
        ('rejected',  'Rejected by Manager'),
    ]

    employee     = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='tentative_plans')
    year         = models.PositiveIntegerField()
    leave_type   = models.ForeignKey(LeaveType, on_delete=models.SET_NULL, null=True, blank=True)
    planned_start = models.DateField()
    planned_end   = models.DateField()
    notes         = models.TextField(blank=True)
    status        = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    submitted_at  = models.DateTimeField(null=True, blank=True)
    manager_confirmed_by  = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='confirmed_tentative_plans')
    manager_confirmed_at  = models.DateTimeField(null=True, blank=True)
    manager_notes = models.TextField(blank=True)
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['planned_start']

    def __str__(self):
        return f'{self.employee.get_full_name()} — {self.planned_start} to {self.planned_end} ({self.year})'

    @property
    def total_days(self):
        return LeaveRequest._count_working_days(self.planned_start, self.planned_end)

    def is_editable(self):
        return self.status in ('draft', 'rejected')


class LeaveTransaction(models.Model):
    """Immutable ledger entry for every event that affects an employee's leave balance."""
    TXN_ACCRUAL       = 'accrual'
    TXN_CARRY_FORWARD  = 'carry_forward'
    TXN_DEDUCTION      = 'deduction'
    TXN_REVERSAL       = 'reversal'
    TXN_MODIFICATION   = 'modification'
    TXN_CANCELLATION   = 'cancellation'
    TXN_ENTITLEMENT_ADJ = 'entitlement_adj'
    TXN_CHOICES = [
        (TXN_ACCRUAL,         'Annual Accrual'),
        (TXN_CARRY_FORWARD,   'Carry Forward'),
        (TXN_DEDUCTION,       'Leave Deduction'),
        (TXN_REVERSAL,        'Leave Reversal'),
        (TXN_MODIFICATION,    'Leave Modification'),
        (TXN_CANCELLATION,    'Leave Cancellation'),
        (TXN_ENTITLEMENT_ADJ, 'Entitlement Adjustment'),
    ]

    employee       = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='leave_transactions')
    year           = models.PositiveIntegerField()
    txn_type       = models.CharField(max_length=20, choices=TXN_CHOICES)
    days           = models.DecimalField(max_digits=6, decimal_places=1,
                                         help_text='Positive = credit (adds to balance), Negative = debit (reduces balance).')
    balance_after  = models.DecimalField(max_digits=6, decimal_places=1,
                                         help_text='Running balance after this transaction.')
    leave_request  = models.ForeignKey('LeaveRequest', on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='transactions')
    description    = models.CharField(max_length=255)
    performed_by   = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='leave_txns_performed')
    created_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['employee', 'year']),
        ]

    def __str__(self):
        sign = '+' if self.days >= 0 else ''
        return f'{self.employee} | {self.get_txn_type_display()} | {sign}{self.days}d | bal={self.balance_after}d'

    @classmethod
    def record(cls, employee, year, txn_type, days, description, leave_request=None, performed_by=None):
        """Create a transaction and compute running balance."""
        from django.db.models import Sum
        from decimal import Decimal
        # Get current ledger balance
        agg = cls.objects.filter(employee=employee, year=year).aggregate(
            total=Sum('days')
        )
        current_bal = agg['total'] or Decimal('0')
        new_bal = current_bal + Decimal(str(days))
        return cls.objects.create(
            employee=employee,
            year=year,
            txn_type=txn_type,
            days=Decimal(str(days)),
            balance_after=new_bal,
            leave_request=leave_request,
            description=description,
            performed_by=performed_by,
        )


class DeputyExemption(models.Model):
    """Employees/roles/departments exempted from mandatory Deputy Admin Director approval."""
    SCOPE_EMPLOYEE = 'employee'
    SCOPE_ROLE = 'role'
    SCOPE_DEPARTMENT = 'department'
    SCOPE_CHOICES = [
        (SCOPE_EMPLOYEE, 'Individual Employee'),
        (SCOPE_ROLE, 'Role'),
        (SCOPE_DEPARTMENT, 'Department'),
    ]

    scope = models.CharField(max_length=20, choices=SCOPE_CHOICES)
    employee = models.ForeignKey(
        Employee, on_delete=models.CASCADE, null=True, blank=True,
        related_name='deputy_exemptions',
        help_text='For employee-level exemptions.'
    )
    role_value = models.CharField(
        max_length=30, blank=True, default='',
        help_text='For role-level exemptions (e.g. "ceo", "admin_director").'
    )
    department = models.ForeignKey(
        'accounts.Department', on_delete=models.CASCADE, null=True, blank=True,
        related_name='deputy_exemptions',
        help_text='For department-level exemptions.'
    )
    reason = models.TextField(help_text='Reason for this exemption.')
    is_active = models.BooleanField(default=True)
    effective_from = models.DateField()
    effective_until = models.DateField(null=True, blank=True, help_text='Leave blank for indefinite.')
    created_by = models.ForeignKey(
        'auth.User', on_delete=models.SET_NULL, null=True,
        related_name='deputy_exemptions_created'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        if self.scope == self.SCOPE_EMPLOYEE and self.employee:
            return f'Exemption: {self.employee.get_full_name()}'
        elif self.scope == self.SCOPE_ROLE:
            return f'Exemption: Role={self.role_value}'
        elif self.scope == self.SCOPE_DEPARTMENT and self.department:
            return f'Exemption: Dept={self.department.name}'
        return f'Exemption #{self.pk}'

    def is_currently_active(self):
        from datetime import date
        today = date.today()
        if not self.is_active:
            return False
        if today < self.effective_from:
            return False
        if self.effective_until and today >= self.effective_until:
            return False
        return True

    @classmethod
    def is_exempt(cls, emp):
        """Check if an employee is exempt from Deputy approval (any active exemption)."""
        from datetime import date
        today = date.today()
        base = cls.objects.filter(is_active=True, effective_from__lte=today).filter(
            models.Q(effective_until__isnull=True) | models.Q(effective_until__gte=today)
        )
        # Employee-level
        if base.filter(scope=cls.SCOPE_EMPLOYEE, employee=emp).exists():
            return True
        # Role-level
        if base.filter(scope=cls.SCOPE_ROLE, role_value=emp.role).exists():
            return True
        # Department-level
        if emp.department and base.filter(scope=cls.SCOPE_DEPARTMENT, department=emp.department).exists():
            return True
        return False
