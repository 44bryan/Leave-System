from django.urls import path
from . import views

app_name = 'backups'

urlpatterns = [
    # Dashboard
    path('',                              views.dashboard,            name='dashboard'),

    # Backup operations
    path('create/',                       views.create_backup,        name='create'),
    path('catalogue/',                    views.catalogue,            name='catalogue'),
    path('job/<uuid:backup_id>/',         views.job_detail,           name='job_detail'),
    path('job/<uuid:backup_id>/verify/',  views.verify_job,           name='verify'),
    path('job/<uuid:backup_id>/download/', views.download_backup,     name='download'),
    path('job/<uuid:backup_id>/delete/',  views.delete_backup,        name='delete'),
    path('job/<uuid:backup_id>/status/',  views.job_status_api,       name='job_status'),

    # Schedules
    path('schedules/',                    views.schedules,            name='schedules'),
    path('schedules/create/',             views.schedule_create,      name='schedule_create'),
    path('schedules/<int:pk>/toggle/',    views.schedule_toggle,      name='schedule_toggle'),
    path('schedules/<int:pk>/run-now/',   views.schedule_run_now,     name='schedule_run_now'),
    path('schedules/<int:pk>/delete/',    views.schedule_delete,      name='schedule_delete'),

    # Storage destinations
    path('destinations/',                 views.destinations,         name='destinations'),
    path('destinations/create/',          views.destination_create,   name='destination_create'),
    path('destinations/<int:pk>/test/',   views.destination_test,     name='destination_test'),
    path('destinations/<int:pk>/delete/', views.destination_delete,   name='destination_delete'),

    # Restoration
    path('restore/',                      views.restore_centre,       name='restore'),
    path('restore/<uuid:backup_id>/',     views.restore_wizard,       name='restore_wizard'),
    path('restore-history/',              views.restore_history,      name='restore_history'),

    # Retention
    path('retention/',                    views.retention,            name='retention'),
    path('retention/create/',             views.retention_create,     name='retention_create'),

    # Audit
    path('audit/',                        views.audit_log,            name='audit'),

    # Disaster Recovery
    path('disaster-recovery/',            views.disaster_recovery,    name='disaster_recovery'),
]
