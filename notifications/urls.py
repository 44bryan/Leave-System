from django.urls import path
from . import views

app_name = 'notifications'

urlpatterns = [
    # Notification Centre
    path('',                        views.notification_list,     name='list'),
    path('<int:pk>/',               views.notification_detail,   name='detail'),
    path('<int:pk>/read/',          views.mark_read,             name='mark_read'),
    path('mark-all-read/',          views.mark_all_read,         name='mark_all_read'),
    path('<int:pk>/archive/',       views.archive_notification,  name='archive'),
    path('<int:pk>/unarchive/',     views.unarchive_notification, name='unarchive'),
    path('archive-all-read/',       views.archive_all_read,      name='archive_all_read'),
    path('delete-archived/',        views.delete_archived,       name='delete_archived'),
    path('delete-all-archived/',    views.delete_all_archived,   name='delete_all_archived'),
    path('count/',                  views.unread_count,          name='count'),

    # My Tasks / Approval Centre
    path('tasks/',                  views.my_tasks,              name='my_tasks'),

    # Preferences
    path('preferences/',            views.preferences,           name='preferences'),

    # Announcements
    path('announcements/',          views.announcement_list,     name='announcements'),
    path('announcements/<int:pk>/', views.announcement_detail,   name='announcement_detail'),
    path('announcements/<int:pk>/acks/', views.announcement_ack_report, name='announcement_ack_report'),
    path('announcements/manage/',   views.announcement_manage,   name='announcement_manage'),

    # Admin
    path('admin-dashboard/',        views.admin_dashboard,       name='admin_dashboard'),

    # WhatsApp
    path('whatsapp/',               views.whatsapp_config,       name='whatsapp_config'),
    path('whatsapp/log/',           views.whatsapp_log,          name='whatsapp_log'),

    # Test
    path('test-email/',             views.test_email,            name='test_email'),
]
