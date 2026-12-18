from django.contrib import admin
from .models import (
    DisciplineRecord, DisciplineDocument, DisciplineInvestigation,
    DisciplineAppeal, CorrectiveAction, DisciplineComment, Grievance,
)


class DisciplineDocumentInline(admin.TabularInline):
    model = DisciplineDocument
    extra = 0


@admin.register(DisciplineRecord)
class DisciplineRecordAdmin(admin.ModelAdmin):
    list_display = ['case_number', 'employee', 'action_type', 'status', 'issued_by', 'date_issued']
    list_filter = ['action_type', 'status', 'date_issued', 'is_proposal']
    search_fields = ['case_number', 'employee__user__first_name', 'employee__user__last_name', 'reason']
    ordering = ['-date_issued']
    inlines = [DisciplineDocumentInline]


@admin.register(DisciplineDocument)
class DisciplineDocumentAdmin(admin.ModelAdmin):
    list_display = ['record', 'filename', 'uploaded_by', 'uploaded_at']
    list_filter = ['uploaded_at']


@admin.register(DisciplineInvestigation)
class DisciplineInvestigationAdmin(admin.ModelAdmin):
    list_display = ['record', 'investigator', 'status', 'started_at', 'completed_at']
    list_filter = ['status']


@admin.register(DisciplineAppeal)
class DisciplineAppealAdmin(admin.ModelAdmin):
    list_display = ['record', 'appellant', 'status', 'submitted_at', 'reviewed_at']
    list_filter = ['status']


@admin.register(CorrectiveAction)
class CorrectiveActionAdmin(admin.ModelAdmin):
    list_display = ['record', 'description', 'due_date', 'status']
    list_filter = ['status', 'due_date']


@admin.register(DisciplineComment)
class DisciplineCommentAdmin(admin.ModelAdmin):
    list_display = ['record', 'author', 'is_internal', 'created_at']
    list_filter = ['is_internal']


@admin.register(Grievance)
class GrievanceAdmin(admin.ModelAdmin):
    list_display = ['grievance_number', 'employee', 'category', 'status', 'submitted_at']
    list_filter = ['status', 'category']
    search_fields = ['grievance_number', 'subject', 'employee__user__first_name', 'employee__user__last_name']
