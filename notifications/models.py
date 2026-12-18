from django.db import models
from django.contrib.auth.models import User


class Notification(models.Model):
    TYPE_CHOICES = [
        ('leave_submitted',        'Leave Submitted'),
        ('leave_manager_approved', 'Leave Manager Approved'),
        ('leave_hr_approved',      'Leave HR Approved'),
        ('leave_approved',         'Leave Fully Approved'),
        ('leave_rejected',         'Leave Rejected'),
        ('leave_cancelled',        'Leave Cancelled'),
        ('discipline',             'Discipline Notice'),
        ('contract_issued',        'Contract Issued'),
        ('contract_renewed',       'Contract Renewed'),
        ('contract_terminated',    'Contract Terminated'),
        ('account_activated',      'Account Activated'),
        ('contract_expiry',        'Contract Expiry Alert'),
        ('birthday',               'Birthday Greeting'),
        ('appraisal_warning',      'Appraisal Warning'),
        ('appraisal',              'Appraisal'),
        ('payslip',                'Payslip Available'),
        ('reminder',               'Pending Action Reminder'),
        ('recognition',            'Staff Recognition'),
        ('recruitment',            'Recruitment'),
        ('medical_leave',          'Medical Sick Leave'),
        ('announcement',           'Announcement'),
        ('escalation',             'Escalation'),
        ('system',                 'System'),
    ]

    PRIORITY_CHOICES = [
        ('low',      'Low'),
        ('normal',   'Normal'),
        ('high',     'High'),
        ('critical', 'Critical'),
    ]

    MODULE_CHOICES = [
        ('leaves',       'Leave Management'),
        ('medical',      'Medical Sick Leave'),
        ('appraisals',   'Appraisals'),
        ('discipline',   'Discipline'),
        ('contracts',    'Contracts'),
        ('payroll',      'Payroll'),
        ('recruitment',  'Recruitment'),
        ('recognition',  'Recognition'),
        ('accounts',     'Accounts'),
        ('training',     'Training'),
        ('offboarding',  'Offboarding'),
        ('system',       'System'),
    ]

    # Core fields (existing)
    recipient = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='system_notifications'
    )
    title             = models.CharField(max_length=255)
    message           = models.TextField()
    notification_type = models.CharField(max_length=30, choices=TYPE_CHOICES, default='system')
    url               = models.CharField(max_length=500, blank=True, default='')
    is_read           = models.BooleanField(default=False, db_index=True)
    created_at        = models.DateTimeField(auto_now_add=True)

    # Enhanced metadata fields
    source_module  = models.CharField(max_length=30, choices=MODULE_CHOICES, blank=True, default='')
    entity_type    = models.CharField(max_length=50, blank=True, default='',
                                      help_text='e.g. LeaveRequest, AppraisalRecord, Contract')
    entity_id      = models.PositiveIntegerField(null=True, blank=True,
                                                  help_text='PK of the related business entity')
    priority       = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='normal')
    action_required = models.BooleanField(default=False, db_index=True,
                                           help_text='True if the recipient needs to take action')
    action_completed = models.BooleanField(default=False,
                                            help_text='True once the required action has been completed')
    is_archived    = models.BooleanField(default=False, db_index=True)
    expires_at     = models.DateTimeField(null=True, blank=True,
                                          help_text='After this time, the notification is auto-archived')

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['recipient', 'is_read', '-created_at']),
            models.Index(fields=['recipient', 'is_archived', '-created_at']),
            models.Index(fields=['recipient', 'action_required', 'action_completed']),
            models.Index(fields=['entity_type', 'entity_id']),
        ]

    def __str__(self):
        return f"{self.recipient.username} -- {self.title}"

    def icon(self):
        return {
            'leave_submitted':        'bi-calendar-plus',
            'leave_manager_approved': 'bi-check-circle',
            'leave_hr_approved':      'bi-check-circle',
            'leave_approved':         'bi-check2-all',
            'leave_rejected':         'bi-x-circle',
            'leave_cancelled':        'bi-x-circle',
            'discipline':             'bi-exclamation-triangle-fill',
            'contract_issued':        'bi-file-earmark-text',
            'contract_renewed':       'bi-arrow-repeat',
            'contract_terminated':    'bi-file-earmark-x',
            'account_activated':      'bi-person-check-fill',
            'contract_expiry':        'bi-calendar-x-fill',
            'birthday':               'bi-cake2',
            'appraisal_warning':      'bi-exclamation-circle-fill',
            'appraisal':              'bi-clipboard-check',
            'payslip':                'bi-cash-stack',
            'reminder':               'bi-alarm-fill',
            'recognition':            'bi-award-fill',
            'recruitment':            'bi-person-lines-fill',
            'medical_leave':          'bi-heart-pulse-fill',
            'announcement':           'bi-megaphone-fill',
            'escalation':             'bi-arrow-up-circle-fill',
            'system':                 'bi-bell',
        }.get(self.notification_type, 'bi-bell')

    def badge_color(self):
        return {
            'leave_submitted':        '#0A4D68',
            'leave_manager_approved': '#059669',
            'leave_hr_approved':      '#059669',
            'leave_approved':         '#059669',
            'leave_rejected':         '#dc2626',
            'leave_cancelled':        '#6b7a8d',
            'discipline':             '#d97706',
            'contract_issued':        '#0891b2',
            'contract_renewed':       '#7c3aed',
            'contract_terminated':    '#dc2626',
            'account_activated':      '#059669',
            'contract_expiry':        '#dc2626',
            'birthday':               '#f59e0b',
            'appraisal_warning':      '#dc2626',
            'appraisal':              '#0891b2',
            'payslip':                '#059669',
            'reminder':               '#d97706',
            'recognition':            '#7c3aed',
            'recruitment':            '#0891b2',
            'medical_leave':          '#dc2626',
            'announcement':           '#0A4D68',
            'escalation':             '#dc2626',
            'system':                 '#374151',
        }.get(self.notification_type, '#374151')

    def priority_color(self):
        return {
            'low': '#6b7a8d',
            'normal': '#0A4D68',
            'high': '#d97706',
            'critical': '#dc2626',
        }.get(self.priority, '#0A4D68')

    def module_label(self):
        return dict(self.MODULE_CHOICES).get(self.source_module, '')


class Announcement(models.Model):
    """HR announcements and internal communications."""
    STATUS_DRAFT     = 'draft'
    STATUS_SCHEDULED = 'scheduled'
    STATUS_PUBLISHED = 'published'
    STATUS_EXPIRED   = 'expired'
    STATUS_ARCHIVED  = 'archived'
    STATUS_CHOICES = [
        (STATUS_DRAFT,     'Draft'),
        (STATUS_SCHEDULED, 'Scheduled'),
        (STATUS_PUBLISHED, 'Published'),
        (STATUS_EXPIRED,   'Expired'),
        (STATUS_ARCHIVED,  'Archived'),
    ]

    AUDIENCE_ALL        = 'all'
    AUDIENCE_DEPARTMENT = 'department'
    AUDIENCE_ROLE       = 'role'
    AUDIENCE_CHOICES = [
        (AUDIENCE_ALL,        'All Staff'),
        (AUDIENCE_DEPARTMENT, 'Specific Department(s)'),
        (AUDIENCE_ROLE,       'Specific Role(s)'),
    ]

    title       = models.CharField(max_length=255)
    body        = models.TextField()
    author      = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='authored_announcements')
    status      = models.CharField(max_length=15, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    priority    = models.CharField(max_length=10, choices=Notification.PRIORITY_CHOICES, default='normal')
    audience    = models.CharField(max_length=15, choices=AUDIENCE_CHOICES, default=AUDIENCE_ALL)
    departments = models.ManyToManyField('accounts.Department', blank=True,
                                          help_text='Target departments (if audience=department)')
    target_roles = models.CharField(max_length=255, blank=True, default='',
                                     help_text='Comma-separated roles (if audience=role)')
    requires_ack = models.BooleanField(default=False, help_text='Require employee acknowledgment')
    publish_at   = models.DateTimeField(null=True, blank=True, help_text='Scheduled publish time')
    expires_at   = models.DateTimeField(null=True, blank=True, help_text='Auto-expire after this time')
    attachment   = models.FileField(upload_to='announcements/', blank=True, null=True)
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class AnnouncementAck(models.Model):
    """Tracks employee acknowledgment of mandatory announcements."""
    announcement = models.ForeignKey(Announcement, on_delete=models.CASCADE, related_name='acknowledgments')
    user         = models.ForeignKey(User, on_delete=models.CASCADE, related_name='announcement_acks')
    acked_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('announcement', 'user')

    def __str__(self):
        return f"{self.user.username} acked {self.announcement.title}"


class NotificationPreference(models.Model):
    """Per-user notification delivery preferences."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='notification_prefs')

    # Channel toggles
    email_enabled    = models.BooleanField(default=True)
    whatsapp_enabled = models.BooleanField(default=True)

    # Category toggles (False = suppressed for optional categories only)
    cat_leave        = models.BooleanField(default=True, verbose_name='Leave notifications')
    cat_appraisal    = models.BooleanField(default=True, verbose_name='Appraisal notifications')
    cat_contract     = models.BooleanField(default=True, verbose_name='Contract notifications')
    cat_discipline   = models.BooleanField(default=True, verbose_name='Discipline notifications')
    cat_payroll      = models.BooleanField(default=True, verbose_name='Payroll notifications')
    cat_recognition  = models.BooleanField(default=True, verbose_name='Recognition notifications')
    cat_announcement = models.BooleanField(default=True, verbose_name='Announcements')
    cat_birthday     = models.BooleanField(default=True, verbose_name='Birthday greetings')
    cat_reminder     = models.BooleanField(default=True, verbose_name='Pending action reminders')

    # Quiet hours (suppress non-critical external delivery)
    quiet_start = models.TimeField(null=True, blank=True, help_text='e.g. 20:00')
    quiet_end   = models.TimeField(null=True, blank=True, help_text='e.g. 07:00')

    # Language preference
    preferred_language = models.CharField(max_length=5, default='en', choices=[('en', 'English'), ('fr', 'French')])

    def __str__(self):
        return f"Prefs: {self.user.username}"


class WhatsAppConfig(models.Model):
    """Singleton configuration for Meta WhatsApp Business Cloud API."""
    phone_number_id = models.CharField(max_length=100, blank=True, default='',
                                        help_text='Meta WhatsApp Phone Number ID')
    waba_id = models.CharField(max_length=100, blank=True, default='',
                                help_text='WhatsApp Business Account ID')
    access_token = models.TextField(blank=True, default='',
                                     help_text='Permanent access token from Meta Business')
    app_secret = models.CharField(max_length=255, blank=True, default='',
                                   help_text='App secret for webhook signature verification')
    webhook_verify_token = models.CharField(max_length=255, blank=True, default='',
                                             help_text='Custom token for webhook GET verification')
    graph_api_version = models.CharField(max_length=10, default='v21.0',
                                          help_text='Meta Graph API version (e.g. v21.0)')
    is_active = models.BooleanField(default=False,
                                     help_text='Enable WhatsApp message delivery')
    default_country_code = models.CharField(max_length=5, default='+237',
                                             help_text='Default country code for phone numbers')
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = 'WhatsApp Configuration'
        verbose_name_plural = 'WhatsApp Configuration'

    def __str__(self):
        return f'WhatsApp Config ({"Active" if self.is_active else "Inactive"})'

    def save(self, *args, **kwargs):
        self.pk = 1  # Singleton
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class WhatsAppLog(models.Model):
    """Delivery log for WhatsApp messages sent via Meta Cloud API."""
    STATUS_PENDING  = 'pending'
    STATUS_SENT     = 'sent'
    STATUS_DELIVERED = 'delivered'
    STATUS_READ     = 'read'
    STATUS_FAILED   = 'failed'
    STATUS_CHOICES = [
        (STATUS_PENDING,   'Pending'),
        (STATUS_SENT,      'Sent'),
        (STATUS_DELIVERED, 'Delivered'),
        (STATUS_READ,      'Read'),
        (STATUS_FAILED,    'Failed'),
    ]

    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name='whatsapp_logs')
    phone_number = models.CharField(max_length=20)
    template_name = models.CharField(max_length=100, blank=True, default='',
                                      help_text='Meta message template name used')
    message_body = models.TextField(blank=True, default='')
    notification = models.ForeignKey(Notification, on_delete=models.SET_NULL,
                                      null=True, blank=True, related_name='whatsapp_logs')
    meta_message_id = models.CharField(max_length=100, blank=True, default='',
                                        help_text='Message ID returned by Meta API')
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default=STATUS_PENDING)
    error_message = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['recipient', '-created_at']),
            models.Index(fields=['meta_message_id']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f'WA to {self.phone_number} ({self.status})'


class EscalationRule(models.Model):
    """Configurable escalation rules for pending actions."""
    MODULE_CHOICES = Notification.MODULE_CHOICES

    name            = models.CharField(max_length=150)
    source_module   = models.CharField(max_length=30, choices=MODULE_CHOICES)
    remind_after_hours  = models.PositiveIntegerField(default=24, help_text='Send first reminder after N hours')
    second_remind_hours = models.PositiveIntegerField(default=48, help_text='Send second reminder after N hours')
    escalate_after_hours = models.PositiveIntegerField(default=72, help_text='Escalate after N hours')
    max_reminders   = models.PositiveIntegerField(default=3)
    is_active       = models.BooleanField(default=True)
    business_hours_only = models.BooleanField(default=True,
                                               help_text='Only count business hours (Mon-Fri 8-17)')
    created_at      = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['source_module', 'name']

    def __str__(self):
        return f"{self.name} ({self.get_source_module_display()})"


class EscalationTracker(models.Model):
    """Tracks reminder/escalation state for a pending action."""
    notification  = models.ForeignKey(Notification, on_delete=models.CASCADE, related_name='escalation_tracking')
    rule          = models.ForeignKey(EscalationRule, on_delete=models.CASCADE)
    reminders_sent = models.PositiveIntegerField(default=0)
    last_reminder_at = models.DateTimeField(null=True, blank=True)
    escalated     = models.BooleanField(default=False)
    escalated_at  = models.DateTimeField(null=True, blank=True)
    resolved      = models.BooleanField(default=False)
    resolved_at   = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-notification__created_at']

    def __str__(self):
        return f"Escalation for Notification #{self.notification_id}"
