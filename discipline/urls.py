from django.urls import path
from . import views

app_name = 'discipline'

urlpatterns = [
    path('', views.discipline_list, name='list'),
    path('issue/', views.issue_discipline, name='issue'),
    path('direct-issue/', views.direct_issue_discipline, name='direct_issue'),
    path('my-notices/', views.my_discipline_notices, name='my_notices'),
    path('<int:pk>/', views.discipline_detail, name='detail'),
    path('<int:pk>/propose/', views.propose_sanction, name='propose_sanction'),
    path('<int:pk>/execute/', views.execute_proposal, name='execute_proposal'),
    path('<int:pk>/delete/', views.delete_discipline_record, name='delete'),
    path('<int:pk>/upload/', views.discipline_upload_doc, name='upload_doc'),
    path('doc/<int:doc_pk>/delete/', views.discipline_delete_doc, name='delete_doc'),
    path('stats/', views.discipline_stats, name='stats'),
    # Case management
    path('<int:pk>/respond/', views.employee_respond, name='employee_respond'),
    path('<int:pk>/status/', views.update_case_status, name='update_status'),
    path('<int:pk>/hearing/', views.schedule_hearing, name='schedule_hearing'),
    path('<int:pk>/investigate/', views.start_investigation, name='start_investigation'),
    path('investigation/<int:inv_pk>/complete/', views.complete_investigation, name='complete_investigation'),
    # Appeals
    path('<int:pk>/appeal/', views.submit_appeal, name='submit_appeal'),
    path('appeal/<int:appeal_pk>/review/', views.review_appeal, name='review_appeal'),
    # Corrective actions
    path('<int:pk>/corrective-action/', views.add_corrective_action, name='add_corrective_action'),
    path('corrective-action/<int:ca_pk>/complete/', views.complete_corrective_action, name='complete_corrective_action'),
    # Comments
    path('<int:pk>/comment/', views.add_comment, name='add_comment'),
    # Grievances
    path('grievances/', views.grievance_list, name='grievance_list'),
    path('grievances/submit/', views.submit_grievance, name='submit_grievance'),
    path('grievances/my/', views.my_grievances, name='my_grievances'),
    path('grievances/<int:pk>/', views.grievance_detail, name='grievance_detail'),
    path('grievances/<int:pk>/update/', views.update_grievance, name='update_grievance'),
]
