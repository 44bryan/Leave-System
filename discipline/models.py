from django.db import models
from django.contrib.auth.models import User
from datetime import date, timedelta
from accounts.models import Employee


class DisciplineRecord(models.Model):
    ACTION_CHOICES = [
        ('verbal_warning', 'Verbal Warning'),
        ('written_caution', 'Written Caution'),
        ('final_warning', 'Final Written Warning'),
        ('suspension', 'Suspension'),
        ('dismissal', 'Dismissal'),
    ]

    RECOMMENDED_ACTION_CHOICES = [
        ('', '— No recommendation —'),
        ('written_caution', 'Written Caution'),
        ('final_warning', 'Final Written Warning'),
        ('suspension', 'Suspension'),
        ('dismissal', 'Dismissal'),
        ('no_further_action', 'No Further Action Required'),
    ]

    STATUS_OPEN = 'open'
    STATUS_UNDER_INVESTIGATION = 'under_investigation'
    STATUS_HEARING_SCHEDULED = 'hearing_scheduled'
    STATUS_RESOLVED = 'resolved'
    STATUS_CLOSED = 'closed'
    STATUS_APPEALED = 'appealed'
    STATUS_CHOICES = [
        (STATUS_OPEN, 'Open'),
        (STATUS_UNDER_INVESTIGATION, 'Under Investigation'),
        (STATUS_HEARING_SCHEDULED, 'Hearing Scheduled'),
        (STATUS_RESOLVED, 'Resolved'),
        (STATUS_CLOSED, 'Closed'),
        (STATUS_APPEALED, 'Appealed'),
    ]

    case_number = models.CharField(
        max_length=20, unique=True, default='',
        help_text='Auto-generated case reference (e.g. DISC-2027-0001)'
    )
    status = models.CharField(
        max_length=25, choices=STATUS_CHOICES, default=STATUS_OPEN,
        help_text='Current lifecycle stage of the case'
    )

    employee = models.ForeignKey(
        Employee, on_delete=models.CASCADE, related_name='discipline_records'
    )
    action_type = models.CharField(max_length=20, choices=ACTION_CHOICES)
    issued_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name='issued_disciplines'
    )
    date_issued = models.DateField(default=date.today)
    reason = models.TextField()
    document = models.FileField(upload_to='discipline_docs/', blank=True, null=True)

    # Suspension fields
    suspension_start = models.DateField(null=True, blank=True)
    suspension_end = models.DateField(null=True, blank=True)  # auto = start + 8 days
    suspension_resume_date = models.DateField(null=True, blank=True, help_text='Date the employee is expected to resume work')

    # Manager recommendation (hidden from employee — visible to HR/Director/Superuser only)
    recommended_sanction = models.CharField(
        max_length=20, choices=RECOMMENDED_ACTION_CHOICES,
        blank=True, default='',
        help_text='Proposed follow-up action recommended by the issuing manager (not visible to employee)'
    )
    recommendation_note = models.TextField(blank=True, default='')

    # HR proposed sanction (after reviewing manager recommendation)
    hr_proposed_sanction = models.CharField(
        max_length=20, choices=RECOMMENDED_ACTION_CHOICES, blank=True, default=''
    )
    hr_proposed_note = models.TextField(blank=True, default='')

    # Admin Director proposed sanction
    director_proposed_sanction = models.CharField(
        max_length=20, choices=RECOMMENDED_ACTION_CHOICES, blank=True, default=''
    )
    director_proposed_note = models.TextField(blank=True, default='')

    notes = models.TextField(blank=True)

    # Proposal flag — True when submitted by non-HR awaiting formal HR execution
    is_proposal = models.BooleanField(
        default=False,
        help_text='Awaiting formal HR execution; not yet visible to the employee as a notice'
    )
    proposal_note = models.TextField(blank=True, default='', help_text='Additional context submitted with the proposal')

    # System-generated flag — True when auto-issued by the system (e.g. missed appraisal deadline)
    is_system_generated = models.BooleanField(
        default=False,
        help_text='Issued automatically by the system, not by a human. Does not count toward appraisal score.'
    )

    # Employee response / acknowledgment
    employee_response = models.TextField(blank=True, default='', help_text='Employee written response or statement')
    employee_response_date = models.DateTimeField(null=True, blank=True)
    employee_acknowledged = models.BooleanField(default=False)
    acknowledged_at = models.DateTimeField(null=True, blank=True)

    # Resolution
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_notes = models.TextField(blank=True, default='')

    # Hearing
    hearing_date = models.DateTimeField(null=True, blank=True, help_text='Scheduled hearing date/time')
    hearing_location = models.CharField(max_length=200, blank=True, default='')
    hearing_notes = models.TextField(blank=True, default='', help_text='Outcome or minutes of the hearing')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date_issued', '-created_at']

    def get_documents(self):
        return self.documents.all()

    def __str__(self):
        return f"{self.case_number} — {self.get_action_type_display()} — {self.employee.get_full_name()}"

    def save(self, *args, **kwargs):
        if self.action_type == 'suspension' and self.suspension_start and not self.suspension_end:
            start = self.suspension_start
            if isinstance(start, str):
                from datetime import datetime
                try:
                    start = datetime.strptime(start, '%Y-%m-%d').date()
                except ValueError:
                    start = None
                self.suspension_start = start
            self.suspension_end = start + timedelta(days=8)
        # Auto-generate case number
        if not self.case_number:
            year = date.today().year
            last = DisciplineRecord.objects.filter(
                case_number__startswith=f'DISC-{year}-'
            ).order_by('-case_number').values_list('case_number', flat=True).first()
            if last:
                try:
                    seq = int(last.split('-')[-1]) + 1
                except (ValueError, IndexError):
                    seq = 1
            else:
                seq = 1
            self.case_number = f'DISC-{year}-{seq:04d}'
        super().save(*args, **kwargs)

    def is_currently_suspended(self):
        if self.action_type != 'suspension':
            return False
        today = date.today()
        return (
            self.suspension_start and self.suspension_end and
            self.suspension_start <= today <= self.suspension_end
        )

    def badge_color(self):
        colors = {
            'verbal_warning': 'warning',
            'written_caution': 'orange',
            'final_warning': 'danger',
            'suspension': 'dark',
            'dismissal': 'danger',
        }
        return colors.get(self.action_type, 'secondary')

    def status_badge(self):
        badges = {
            'open': ('primary', 'bi-folder2-open'),
            'under_investigation': ('warning', 'bi-search'),
            'hearing_scheduled': ('info', 'bi-calendar-event'),
            'resolved': ('success', 'bi-check-circle'),
            'closed': ('secondary', 'bi-lock'),
            'appealed': ('danger', 'bi-arrow-counterclockwise'),
        }
        return badges.get(self.status, ('secondary', 'bi-question-circle'))

    @property
    def has_active_appeal(self):
        return self.appeals.filter(status='pending').exists()

    @property
    def has_active_investigation(self):
        return self.investigations.filter(status='in_progress').exists()


class DisciplineDocument(models.Model):
    record = models.ForeignKey(
        DisciplineRecord, on_delete=models.CASCADE, related_name='documents'
    )
    file = models.FileField(upload_to='discipline_docs/')
    label = models.CharField(max_length=150, blank=True, default='')
    uploaded_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name='+'
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['uploaded_at']

    def filename(self):
        import os
        return os.path.basename(self.file.name)

    def __str__(self):
        return f"{self.filename()} — {self.record}"


class DisciplineInvestigation(models.Model):
    STATUS_CHOICES = [
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('inconclusive', 'Inconclusive'),
    ]

    record = models.ForeignKey(
        DisciplineRecord, on_delete=models.CASCADE, related_name='investigations'
    )
    investigator = models.ForeignKey(
        Employee, on_delete=models.SET_NULL, null=True, related_name='investigations_led'
    )
    assigned_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name='+'
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='in_progress')
    findings = models.TextField(blank=True, default='')
    recommendation = models.TextField(blank=True, default='')
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f"Investigation — {self.record.case_number} ({self.get_status_display()})"


class DisciplineAppeal(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending Review'),
        ('under_review', 'Under Review'),
        ('upheld', 'Appeal Upheld (Sanction Reversed/Reduced)'),
        ('dismissed', 'Appeal Dismissed'),
    ]

    record = models.ForeignKey(
        DisciplineRecord, on_delete=models.CASCADE, related_name='appeals'
    )
    appellant = models.ForeignKey(
        Employee, on_delete=models.CASCADE, related_name='discipline_appeals'
    )
    grounds = models.TextField(help_text='Reason for appeal')
    supporting_document = models.FileField(
        upload_to='discipline_appeals/', blank=True, null=True
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    reviewed_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+'
    )
    review_notes = models.TextField(blank=True, default='')
    outcome_sanction = models.CharField(
        max_length=20, choices=DisciplineRecord.ACTION_CHOICES,
        blank=True, default='',
        help_text='Revised sanction if appeal is upheld'
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-submitted_at']

    def __str__(self):
        return f"Appeal — {self.record.case_number} by {self.appellant.get_full_name()}"


class CorrectiveAction(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('overdue', 'Overdue'),
    ]

    record = models.ForeignKey(
        DisciplineRecord, on_delete=models.CASCADE, related_name='corrective_actions'
    )
    description = models.TextField(help_text='What the employee must do')
    due_date = models.DateField()
    assigned_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name='+'
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    completion_notes = models.TextField(blank=True, default='')
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['due_date']

    def __str__(self):
        return f"Corrective Action — {self.record.case_number} (due {self.due_date})"

    @property
    def is_overdue(self):
        return self.status in ('pending', 'in_progress') and self.due_date < date.today()


class DisciplineComment(models.Model):
    record = models.ForeignKey(
        DisciplineRecord, on_delete=models.CASCADE, related_name='comments'
    )
    author = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name='+'
    )
    text = models.TextField()
    is_internal = models.BooleanField(
        default=True,
        help_text='Internal comments are only visible to HR/Director/CEO'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"Comment on {self.record.case_number} by {self.author}"


class Grievance(models.Model):
    STATUS_CHOICES = [
        ('submitted', 'Submitted'),
        ('under_review', 'Under Review'),
        ('resolved', 'Resolved'),
        ('dismissed', 'Dismissed'),
    ]
    CATEGORY_CHOICES = [
        ('unfair_treatment', 'Unfair Treatment'),
        ('harassment', 'Harassment'),
        ('working_conditions', 'Working Conditions'),
        ('management_conduct', 'Management Conduct'),
        ('policy_dispute', 'Policy Dispute'),
        ('other', 'Other'),
    ]

    grievance_number = models.CharField(max_length=20, unique=True, blank=True)
    employee = models.ForeignKey(
        Employee, on_delete=models.CASCADE, related_name='grievances'
    )
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    subject = models.CharField(max_length=255)
    description = models.TextField()
    against_employee = models.ForeignKey(
        Employee, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='grievances_against',
        help_text='Employee the grievance is against (optional)'
    )
    supporting_document = models.FileField(
        upload_to='grievance_docs/', blank=True, null=True
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='submitted')
    assigned_to = models.ForeignKey(
        Employee, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='grievances_assigned',
        help_text='HR officer handling this grievance'
    )
    resolution_notes = models.TextField(blank=True, default='')
    resolved_at = models.DateTimeField(null=True, blank=True)
    discipline_record = models.ForeignKey(
        DisciplineRecord, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='grievances',
        help_text='Linked discipline case if applicable'
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-submitted_at']

    def save(self, *args, **kwargs):
        if not self.grievance_number:
            year = date.today().year
            last = Grievance.objects.filter(
                grievance_number__startswith=f'GRV-{year}-'
            ).order_by('-grievance_number').values_list('grievance_number', flat=True).first()
            if last:
                try:
                    seq = int(last.split('-')[-1]) + 1
                except (ValueError, IndexError):
                    seq = 1
            else:
                seq = 1
            self.grievance_number = f'GRV-{year}-{seq:04d}'
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.grievance_number} — {self.subject}"
