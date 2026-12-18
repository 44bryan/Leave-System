from django.test import TestCase
from django.contrib.auth.models import User
from recruitment.models import (
    JobPosting, FormFieldConfig, ScoringCriterion, Application, ApplicationAnswer, FIELD_TYPE_TEXT,
)


class RecruitmentTests(TestCase):
    def test_posting_fields_and_score(self):
        posting = JobPosting.objects.create(
            title='Synthetic', description='Test', employment_type='full_time',
            status='draft', created_by=User.objects.create_user(username='reviewer'),
        )
        posting.create_default_fields()
        self.assertTrue(posting.form_fields.get(field_name='education_level').get_options_list())
        FormFieldConfig.objects.create(
            posting=posting, field_name='custom_example', label='Example',
            field_type=FIELD_TYPE_TEXT, is_custom=True, field_order=100,
        )
        self.assertFalse(JobPosting.objects.filter(status='open', pk=posting.pk).exists())
        ScoringCriterion.objects.create(
            posting=posting, field_name='education_level', label='Degree',
            condition='equals', value='Bachelor Degree', points=10,
        )
        applicant = Application.objects.create(
            posting=posting, applicant_name='Synthetic', applicant_email='sample@example.test',
            cv_file='test.pdf', status='submitted',
        )
        self.assertEqual(applicant.compute_score(), 0)
        ApplicationAnswer.objects.create(
            application=applicant, field_name='education_level', value='Bachelor Degree',
        )
        self.assertEqual(applicant.compute_score(), 10)
        self.assertEqual(applicant.compute_score(), 10)
