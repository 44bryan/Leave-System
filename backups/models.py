"""
Backup & Disaster Recovery — Data Models
=========================================
Tracks backup jobs, schedules, storage destinations, restore operations,
retention policies, and audit events.
"""
import uuid
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


# ---------------------------------------------------------------------------
# Storage Destination
# ---------------------------------------------------------------------------
class BackupDestination(models.Model):
    """Where backup archives are stored."""
    TYPE_LOCAL = 'local'
    TYPE_SFTP  = 'sftp'
    TYPE_S3    = 's3'
    TYPE_CHOICES = [
        (TYPE_LOCAL, 'Local Server'),
        (TYPE_SFTP,  'SFTP / Remote Server'),
        (TYPE_S3,    'S3-Compatible Storage'),
    ]

    name          = models.CharField(max_length=150)
    dest_type     = models.CharField(max_length=10, choices=TYPE_CHOICES, default=TYPE_LOCAL)
    is_active     = models.BooleanField(default=True)
    is_default    = models.BooleanField(default=False, help_text='Use as default destination')

    # Local storage
    local_path    = models.CharField(max_length=500, blank=True, default='/var/backups/hrm',
                                     help_text='Absolute path on server')

    # SFTP
    sftp_host     = models.CharField(max_length=255, blank=True, default='')
    sftp_port     = models.PositiveIntegerField(default=22, blank=True)
    sftp_username = models.CharField(max_length=150, blank=True, default='')
    sftp_password = models.CharField(max_length=500, blank=True, default='',
                                     help_text='Encrypted at rest')
    sftp_key_path = models.CharField(max_length=500, blank=True, default='',
                                     help_text='Path to SSH private key')
    sftp_path     = models.CharField(max_length=500, blank=True, default='/backups/hrm')

    # S3-compatible
    s3_endpoint   = models.CharField(max_length=500, blank=True, default='',
                                     help_text='e.g. https://s3.amazonaws.com')
    s3_bucket     = models.CharField(max_length=255, blank=True, default='')
    s3_access_key = models.CharField(max_length=255, blank=True, default='')
    s3_secret_key = models.CharField(max_length=500, blank=True, default='',
                                     help_text='Encrypted at rest')
    s3_region     = models.CharField(max_length=50, blank=True, default='')
    s3_prefix     = models.CharField(max_length=255, blank=True, default='hrm-backups/')

    # Monitoring
    last_tested_at   = models.DateTimeField(null=True, blank=True)
    last_test_ok     = models.BooleanField(default=False)
    last_test_error  = models.TextField(blank=True, default='')

    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.get_dest_type_display()})"


# ---------------------------------------------------------------------------
# Retention Policy
# ---------------------------------------------------------------------------
class RetentionPolicy(models.Model):
    name               = models.CharField(max_length=150)
    keep_daily_days    = models.PositiveIntegerField(default=30, help_text='Keep daily backups for N days')
    keep_weekly_weeks  = models.PositiveIntegerField(default=12, help_text='Keep weekly backups for N weeks')
    keep_monthly_months = models.PositiveIntegerField(default=12, help_text='Keep monthly backups for N months')
    keep_yearly_years  = models.PositiveIntegerField(default=5, help_text='Keep yearly backups for N years')
    is_default         = models.BooleanField(default=False)
    created_at         = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Retention policies'

    def __str__(self):
        return self.name


# ---------------------------------------------------------------------------
# Backup Job
# ---------------------------------------------------------------------------
class BackupJob(models.Model):
    """Represents a single backup operation."""
    SCOPE_FULL    = 'full'
    SCOPE_DB      = 'database'
    SCOPE_MEDIA   = 'media'
    SCOPE_CONFIG  = 'config'
    SCOPE_CHOICES = [
        (SCOPE_FULL,   'Full System'),
        (SCOPE_DB,     'Database Only'),
        (SCOPE_MEDIA,  'Media / Documents Only'),
        (SCOPE_CONFIG, 'Configuration Only'),
    ]

    TRIGGER_MANUAL    = 'manual'
    TRIGGER_SCHEDULED = 'scheduled'
    TRIGGER_PRE_UPDATE = 'pre_update'
    TRIGGER_PRE_RESTORE = 'pre_restore'
    TRIGGER_EMERGENCY = 'emergency'
    TRIGGER_CHOICES = [
        (TRIGGER_MANUAL,      'Manual'),
        (TRIGGER_SCHEDULED,   'Scheduled'),
        (TRIGGER_PRE_UPDATE,  'Pre-Update'),
        (TRIGGER_PRE_RESTORE, 'Pre-Restore'),
        (TRIGGER_EMERGENCY,   'Emergency'),
    ]

    STATUS_REQUESTED   = 'requested'
    STATUS_PREPARING   = 'preparing'
    STATUS_EXPORTING   = 'exporting_db'
    STATUS_COLLECTING  = 'collecting_files'
    STATUS_COMPRESSING = 'compressing'
    STATUS_ENCRYPTING  = 'encrypting'
    STATUS_UPLOADING   = 'uploading'
    STATUS_VERIFYING   = 'verifying'
    STATUS_COMPLETED   = 'completed'
    STATUS_FAILED      = 'failed'
    STATUS_CANCELLED   = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_REQUESTED,   'Requested'),
        (STATUS_PREPARING,   'Preparing'),
        (STATUS_EXPORTING,   'Exporting Database'),
        (STATUS_COLLECTING,  'Collecting Files'),
        (STATUS_COMPRESSING, 'Compressing'),
        (STATUS_ENCRYPTING,  'Encrypting'),
        (STATUS_UPLOADING,   'Uploading'),
        (STATUS_VERIFYING,   'Verifying'),
        (STATUS_COMPLETED,   'Completed'),
        (STATUS_FAILED,      'Failed'),
        (STATUS_CANCELLED,   'Cancelled'),
    ]

    # Identity
    backup_id      = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    reference      = models.CharField(max_length=100, unique=True, editable=False,
                                      help_text='Human-readable reference e.g. MICEI-HRMS-FULL-20261201-020000')
    name           = models.CharField(max_length=255, blank=True, default='')
    description    = models.TextField(blank=True, default='')

    # Classification
    scope          = models.CharField(max_length=15, choices=SCOPE_CHOICES, default=SCOPE_FULL)
    trigger        = models.CharField(max_length=15, choices=TRIGGER_CHOICES, default=TRIGGER_MANUAL)
    status         = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_REQUESTED,
                                      db_index=True)

    # Execution
    initiated_by   = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='initiated_backups')
    schedule       = models.ForeignKey('BackupSchedule', on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='backup_jobs')
    started_at     = models.DateTimeField(null=True, blank=True)
    completed_at   = models.DateTimeField(null=True, blank=True)
    duration_secs  = models.FloatField(null=True, blank=True)

    # Artifact
    destination    = models.ForeignKey(BackupDestination, on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='backups')
    file_path      = models.CharField(max_length=1000, blank=True, default='',
                                      help_text='Path/key within the destination')
    file_size      = models.BigIntegerField(default=0, help_text='Size in bytes')
    checksum_sha256 = models.CharField(max_length=64, blank=True, default='')

    # Metadata
    is_encrypted   = models.BooleanField(default=False)
    encryption_key_id = models.CharField(max_length=100, blank=True, default='',
                                         help_text='Reference to the encryption key used')
    app_version    = models.CharField(max_length=50, blank=True, default='')
    db_tables      = models.PositiveIntegerField(default=0)
    media_files    = models.PositiveIntegerField(default=0)
    manifest_json  = models.JSONField(default=dict, blank=True,
                                      help_text='Manifest with file list, sizes, checksums')

    # Verification
    VERIFY_NONE     = 'none'
    VERIFY_CHECKSUM = 'checksum'
    VERIFY_TESTED   = 'restore_tested'
    VERIFY_FAILED   = 'failed'
    VERIFY_CHOICES = [
        (VERIFY_NONE,     'Not Verified'),
        (VERIFY_CHECKSUM, 'Checksum Verified'),
        (VERIFY_TESTED,   'Restore Tested'),
        (VERIFY_FAILED,   'Verification Failed'),
    ]
    verification   = models.CharField(max_length=20, choices=VERIFY_CHOICES, default=VERIFY_NONE)
    verified_at    = models.DateTimeField(null=True, blank=True)

    # Retention
    retention_policy = models.ForeignKey(RetentionPolicy, on_delete=models.SET_NULL, null=True, blank=True)
    expires_at     = models.DateTimeField(null=True, blank=True, help_text='Auto-delete after this date')
    is_protected   = models.BooleanField(default=False, help_text='Protected from automatic deletion')
    is_archived    = models.BooleanField(default=False)

    # Error tracking
    error_message  = models.TextField(blank=True, default='')
    error_stage    = models.CharField(max_length=50, blank=True, default='')

    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', '-created_at']),
            models.Index(fields=['scope', '-created_at']),
            models.Index(fields=['destination', '-created_at']),
        ]

    def __str__(self):
        return self.reference or str(self.backup_id)[:8]

    @property
    def file_size_display(self):
        s = self.file_size
        if s < 1024:
            return f"{s} B"
        elif s < 1024 ** 2:
            return f"{s / 1024:.1f} KB"
        elif s < 1024 ** 3:
            return f"{s / 1024 ** 2:.1f} MB"
        return f"{s / 1024 ** 3:.2f} GB"

    @property
    def duration_display(self):
        if not self.duration_secs:
            return '-'
        m, s = divmod(int(self.duration_secs), 60)
        if m > 0:
            return f"{m}m {s}s"
        return f"{s}s"

    @property
    def is_running(self):
        return self.status in (
            self.STATUS_REQUESTED, self.STATUS_PREPARING, self.STATUS_EXPORTING,
            self.STATUS_COLLECTING, self.STATUS_COMPRESSING, self.STATUS_ENCRYPTING,
            self.STATUS_UPLOADING, self.STATUS_VERIFYING,
        )

    def set_status(self, status, error=''):
        self.status = status
        if error:
            self.error_message = error
            self.error_stage = status
        if status == self.STATUS_COMPLETED:
            self.completed_at = timezone.now()
            if self.started_at:
                self.duration_secs = (self.completed_at - self.started_at).total_seconds()
        elif status == self.STATUS_FAILED:
            self.completed_at = timezone.now()
            if self.started_at:
                self.duration_secs = (self.completed_at - self.started_at).total_seconds()
        self.save(update_fields=['status', 'error_message', 'error_stage',
                                 'completed_at', 'duration_secs', 'updated_at'])


# ---------------------------------------------------------------------------
# Backup Schedule
# ---------------------------------------------------------------------------
class BackupSchedule(models.Model):
    FREQ_HOURLY  = 'hourly'
    FREQ_DAILY   = 'daily'
    FREQ_WEEKLY  = 'weekly'
    FREQ_MONTHLY = 'monthly'
    FREQ_CHOICES = [
        (FREQ_HOURLY,  'Hourly'),
        (FREQ_DAILY,   'Daily'),
        (FREQ_WEEKLY,  'Weekly'),
        (FREQ_MONTHLY, 'Monthly'),
    ]

    name            = models.CharField(max_length=150)
    scope           = models.CharField(max_length=15, choices=BackupJob.SCOPE_CHOICES,
                                       default=BackupJob.SCOPE_FULL)
    frequency       = models.CharField(max_length=10, choices=FREQ_CHOICES, default=FREQ_DAILY)
    time_utc        = models.TimeField(default='02:00', help_text='Execution time (UTC)')
    day_of_week     = models.PositiveSmallIntegerField(default=0, help_text='0=Mon for weekly')
    day_of_month    = models.PositiveSmallIntegerField(default=1, help_text='Day for monthly')
    is_enabled      = models.BooleanField(default=True)
    encrypt         = models.BooleanField(default=True)

    destination     = models.ForeignKey(BackupDestination, on_delete=models.SET_NULL, null=True, blank=True)
    retention_policy = models.ForeignKey(RetentionPolicy, on_delete=models.SET_NULL, null=True, blank=True)

    # Tracking
    last_run_at     = models.DateTimeField(null=True, blank=True)
    last_run_ok     = models.BooleanField(default=True)
    next_run_at     = models.DateTimeField(null=True, blank=True)
    consecutive_failures = models.PositiveIntegerField(default=0)
    max_retries     = models.PositiveIntegerField(default=3)

    created_by      = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.get_frequency_display()})"

    def compute_next_run(self):
        """Compute the next run time based on frequency."""
        from datetime import datetime, timedelta
        now = timezone.now()
        t = self.time_utc

        if self.frequency == self.FREQ_HOURLY:
            nxt = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        elif self.frequency == self.FREQ_DAILY:
            nxt = now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
            if nxt <= now:
                nxt += timedelta(days=1)
        elif self.frequency == self.FREQ_WEEKLY:
            nxt = now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
            days_ahead = self.day_of_week - now.weekday()
            if days_ahead < 0 or (days_ahead == 0 and nxt <= now):
                days_ahead += 7
            nxt += timedelta(days=days_ahead)
        elif self.frequency == self.FREQ_MONTHLY:
            import calendar
            year, month = now.year, now.month
            day = min(self.day_of_month, calendar.monthrange(year, month)[1])
            nxt = now.replace(day=day, hour=t.hour, minute=t.minute, second=0, microsecond=0)
            if nxt <= now:
                month += 1
                if month > 12:
                    month = 1
                    year += 1
                day = min(self.day_of_month, calendar.monthrange(year, month)[1])
                nxt = nxt.replace(year=year, month=month, day=day)
        else:
            nxt = now + timedelta(days=1)

        self.next_run_at = nxt
        self.save(update_fields=['next_run_at', 'updated_at'])
        return nxt


# ---------------------------------------------------------------------------
# Restore Job
# ---------------------------------------------------------------------------
class RestoreJob(models.Model):
    STATUS_REQUESTED  = 'requested'
    STATUS_VALIDATING = 'validating'
    STATUS_APPROVED   = 'approved'
    STATUS_REJECTED   = 'rejected'
    STATUS_PRE_BACKUP = 'pre_backup'
    STATUS_RESTORING  = 'restoring'
    STATUS_VALIDATING_RESULT = 'validating_result'
    STATUS_COMPLETED  = 'completed'
    STATUS_FAILED     = 'failed'
    STATUS_CHOICES = [
        (STATUS_REQUESTED,  'Requested'),
        (STATUS_VALIDATING, 'Validating Backup'),
        (STATUS_APPROVED,   'Approved'),
        (STATUS_REJECTED,   'Rejected'),
        (STATUS_PRE_BACKUP, 'Creating Pre-Restore Backup'),
        (STATUS_RESTORING,  'Restoring'),
        (STATUS_VALIDATING_RESULT, 'Validating Result'),
        (STATUS_COMPLETED,  'Completed'),
        (STATUS_FAILED,     'Failed'),
    ]

    SCOPE_FULL    = 'full'
    SCOPE_DB      = 'database'
    SCOPE_MEDIA   = 'media'
    SCOPE_CONFIG  = 'config'
    SCOPE_CHOICES = [
        (SCOPE_FULL,   'Full System'),
        (SCOPE_DB,     'Database Only'),
        (SCOPE_MEDIA,  'Media / Documents Only'),
        (SCOPE_CONFIG, 'Configuration Only'),
    ]

    restore_id      = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    backup          = models.ForeignKey(BackupJob, on_delete=models.CASCADE, related_name='restore_jobs')
    scope           = models.CharField(max_length=15, choices=SCOPE_CHOICES, default=SCOPE_FULL)
    status          = models.CharField(max_length=25, choices=STATUS_CHOICES, default=STATUS_REQUESTED,
                                       db_index=True)

    requested_by    = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                                        related_name='requested_restores')
    approved_by     = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='approved_restores')
    reason          = models.TextField(blank=True, default='')

    pre_restore_backup = models.ForeignKey(BackupJob, on_delete=models.SET_NULL, null=True, blank=True,
                                           related_name='pre_restore_for')

    # Validation results
    validation_json = models.JSONField(default=dict, blank=True)

    # Execution
    started_at      = models.DateTimeField(null=True, blank=True)
    completed_at    = models.DateTimeField(null=True, blank=True)
    duration_secs   = models.FloatField(null=True, blank=True)
    error_message   = models.TextField(blank=True, default='')

    # Post-restore validation
    post_validation_json = models.JSONField(default=dict, blank=True)

    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Restore {self.restore_id} from {self.backup.reference}"


# ---------------------------------------------------------------------------
# Backup Audit Log
# ---------------------------------------------------------------------------
class BackupAuditLog(models.Model):
    ACTION_CHOICES = [
        ('backup_created',    'Backup Created'),
        ('backup_started',    'Backup Started'),
        ('backup_completed',  'Backup Completed'),
        ('backup_failed',     'Backup Failed'),
        ('backup_verified',   'Backup Verified'),
        ('backup_downloaded', 'Backup Downloaded'),
        ('backup_deleted',    'Backup Deleted'),
        ('backup_imported',   'Backup Imported'),
        ('restore_requested', 'Restore Requested'),
        ('restore_approved',  'Restore Approved'),
        ('restore_rejected',  'Restore Rejected'),
        ('restore_started',   'Restore Started'),
        ('restore_completed', 'Restore Completed'),
        ('restore_failed',    'Restore Failed'),
        ('schedule_changed',  'Schedule Changed'),
        ('destination_changed', 'Destination Changed'),
        ('retention_changed', 'Retention Changed'),
        ('config_changed',    'Configuration Changed'),
    ]

    user        = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    action      = models.CharField(max_length=30, choices=ACTION_CHOICES)
    description = models.TextField()
    backup_job  = models.ForeignKey(BackupJob, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='audit_logs')
    restore_job = models.ForeignKey(RestoreJob, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='audit_logs')
    ip_address  = models.GenericIPAddressField(null=True, blank=True)
    extra_data  = models.JSONField(default=dict, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['action', '-created_at']),
        ]

    def __str__(self):
        return f"{self.action} by {self.user} at {self.created_at}"


# ---------------------------------------------------------------------------
# Encryption Key Reference
# ---------------------------------------------------------------------------
class EncryptionKeyRef(models.Model):
    """
    Tracks encryption keys used for backups.
    The actual key material is stored on the filesystem, NOT in the database.
    """
    key_id       = models.CharField(max_length=100, unique=True)
    algorithm    = models.CharField(max_length=30, default='AES-256-GCM')
    created_at   = models.DateTimeField(auto_now_add=True)
    is_active    = models.BooleanField(default=True)
    fingerprint  = models.CharField(max_length=64, blank=True, default='',
                                    help_text='SHA-256 of the key for identification')
    notes        = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Key {self.key_id} ({'active' if self.is_active else 'retired'})"
