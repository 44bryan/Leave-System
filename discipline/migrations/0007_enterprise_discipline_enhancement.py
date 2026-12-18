"""
Enterprise Discipline & Employee Relations Enhancement

Adds: case numbers, status lifecycle, employee response/acknowledgment,
hearing management, investigations, appeals, corrective actions,
comments timeline, and grievance system.
"""
import django.db.models.deletion
from datetime import date
from django.conf import settings
from django.db import migrations, models


def populate_case_numbers(apps, schema_editor):
    """Assign case numbers to all existing DisciplineRecords."""
    DisciplineRecord = apps.get_model('discipline', 'DisciplineRecord')
    records = DisciplineRecord.objects.filter(case_number='').order_by('created_at')
    counters = {}  # year -> seq
    for rec in records:
        year = rec.date_issued.year if rec.date_issued else date.today().year
        counters.setdefault(year, 0)
        counters[year] += 1
        rec.case_number = f'DISC-{year}-{counters[year]:04d}'
        rec.save(update_fields=['case_number'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0031_deputy_admin_director_role'),
        ('discipline', '0006_disciplinerecord_suspension_resume_date_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # ── DisciplineRecord new fields ──────────────────────────────────
        # Step 1: Add case_number without unique constraint
        migrations.AddField(
            model_name='disciplinerecord',
            name='case_number',
            field=models.CharField(default='', max_length=20, help_text='Auto-generated case reference'),
        ),
        # Step 2: Populate existing records
        migrations.RunPython(populate_case_numbers, migrations.RunPython.noop),
        # Step 3: Add unique constraint
        migrations.AlterField(
            model_name='disciplinerecord',
            name='case_number',
            field=models.CharField(default='', max_length=20, unique=True, help_text='Auto-generated case reference (e.g. DISC-2027-0001)'),
        ),

        migrations.AddField(
            model_name='disciplinerecord',
            name='status',
            field=models.CharField(choices=[('open', 'Open'), ('under_investigation', 'Under Investigation'), ('hearing_scheduled', 'Hearing Scheduled'), ('resolved', 'Resolved'), ('closed', 'Closed'), ('appealed', 'Appealed')], default='open', help_text='Current lifecycle stage of the case', max_length=25),
        ),
        migrations.AddField(
            model_name='disciplinerecord',
            name='employee_response',
            field=models.TextField(blank=True, default='', help_text='Employee written response or statement'),
        ),
        migrations.AddField(
            model_name='disciplinerecord',
            name='employee_response_date',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='disciplinerecord',
            name='employee_acknowledged',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='disciplinerecord',
            name='acknowledged_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='disciplinerecord',
            name='resolved_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='disciplinerecord',
            name='resolution_notes',
            field=models.TextField(blank=True, default=''),
        ),
        migrations.AddField(
            model_name='disciplinerecord',
            name='hearing_date',
            field=models.DateTimeField(blank=True, help_text='Scheduled hearing date/time', null=True),
        ),
        migrations.AddField(
            model_name='disciplinerecord',
            name='hearing_location',
            field=models.CharField(blank=True, default='', max_length=200),
        ),
        migrations.AddField(
            model_name='disciplinerecord',
            name='hearing_notes',
            field=models.TextField(blank=True, default='', help_text='Outcome or minutes of the hearing'),
        ),
        migrations.AddField(
            model_name='disciplinerecord',
            name='updated_at',
            field=models.DateTimeField(auto_now=True),
        ),

        # ── New models ───────────────────────────────────────────────────
        migrations.CreateModel(
            name='DisciplineInvestigation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('status', models.CharField(choices=[('in_progress', 'In Progress'), ('completed', 'Completed'), ('inconclusive', 'Inconclusive')], default='in_progress', max_length=20)),
                ('findings', models.TextField(blank=True, default='')),
                ('recommendation', models.TextField(blank=True, default='')),
                ('started_at', models.DateTimeField(auto_now_add=True)),
                ('completed_at', models.DateTimeField(blank=True, null=True)),
                ('assigned_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('investigator', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='investigations_led', to='accounts.employee')),
                ('record', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='investigations', to='discipline.disciplinerecord')),
            ],
            options={'ordering': ['-started_at']},
        ),
        migrations.CreateModel(
            name='DisciplineAppeal',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('grounds', models.TextField(help_text='Reason for appeal')),
                ('supporting_document', models.FileField(blank=True, null=True, upload_to='discipline_appeals/')),
                ('status', models.CharField(choices=[('pending', 'Pending Review'), ('under_review', 'Under Review'), ('upheld', 'Appeal Upheld (Sanction Reversed/Reduced)'), ('dismissed', 'Appeal Dismissed')], default='pending', max_length=20)),
                ('review_notes', models.TextField(blank=True, default='')),
                ('outcome_sanction', models.CharField(blank=True, choices=[('verbal_warning', 'Verbal Warning'), ('written_caution', 'Written Caution'), ('final_warning', 'Final Written Warning'), ('suspension', 'Suspension'), ('dismissal', 'Dismissal')], default='', help_text='Revised sanction if appeal is upheld', max_length=20)),
                ('submitted_at', models.DateTimeField(auto_now_add=True)),
                ('reviewed_at', models.DateTimeField(blank=True, null=True)),
                ('appellant', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='discipline_appeals', to='accounts.employee')),
                ('record', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='appeals', to='discipline.disciplinerecord')),
                ('reviewed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ['-submitted_at']},
        ),
        migrations.CreateModel(
            name='CorrectiveAction',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('description', models.TextField(help_text='What the employee must do')),
                ('due_date', models.DateField()),
                ('status', models.CharField(choices=[('pending', 'Pending'), ('in_progress', 'In Progress'), ('completed', 'Completed'), ('overdue', 'Overdue')], default='pending', max_length=20)),
                ('completion_notes', models.TextField(blank=True, default='')),
                ('completed_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('assigned_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('record', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='corrective_actions', to='discipline.disciplinerecord')),
            ],
            options={'ordering': ['due_date']},
        ),
        migrations.CreateModel(
            name='DisciplineComment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('text', models.TextField()),
                ('is_internal', models.BooleanField(default=True, help_text='Internal comments are only visible to HR/Director/CEO')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('author', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('record', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='comments', to='discipline.disciplinerecord')),
            ],
            options={'ordering': ['created_at']},
        ),
        migrations.CreateModel(
            name='Grievance',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('grievance_number', models.CharField(blank=True, max_length=20, unique=True)),
                ('category', models.CharField(choices=[('unfair_treatment', 'Unfair Treatment'), ('harassment', 'Harassment'), ('working_conditions', 'Working Conditions'), ('management_conduct', 'Management Conduct'), ('policy_dispute', 'Policy Dispute'), ('other', 'Other')], max_length=30)),
                ('subject', models.CharField(max_length=255)),
                ('description', models.TextField()),
                ('supporting_document', models.FileField(blank=True, null=True, upload_to='grievance_docs/')),
                ('status', models.CharField(choices=[('submitted', 'Submitted'), ('under_review', 'Under Review'), ('resolved', 'Resolved'), ('dismissed', 'Dismissed')], default='submitted', max_length=20)),
                ('resolution_notes', models.TextField(blank=True, default='')),
                ('resolved_at', models.DateTimeField(blank=True, null=True)),
                ('submitted_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('against_employee', models.ForeignKey(blank=True, help_text='Employee the grievance is against (optional)', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='grievances_against', to='accounts.employee')),
                ('assigned_to', models.ForeignKey(blank=True, help_text='HR officer handling this grievance', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='grievances_assigned', to='accounts.employee')),
                ('discipline_record', models.ForeignKey(blank=True, help_text='Linked discipline case if applicable', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='grievances', to='discipline.disciplinerecord')),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='grievances', to='accounts.employee')),
            ],
            options={'ordering': ['-submitted_at']},
        ),
    ]
