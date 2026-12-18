from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import Employee
from .models import DisciplineDocument, DisciplineRecord


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class DisciplineDocumentAuthorizationTests(TestCase):
    def make_employee(self, username, employee_id, role='employee'):
        user = User.objects.create_user(username=username, password='test-password')
        employee = Employee.objects.create(
            user=user, employee_id=employee_id, role=role,
        )
        return user, employee

    def setUp(self):
        self.manager_user, self.manager = self.make_employee('manager', 'M001', 'manager')
        self.other_user, self.other_manager = self.make_employee('other-manager', 'M002', 'manager')
        _, target = self.make_employee('target', 'E001')
        self.proposal = DisciplineRecord.objects.create(
            employee=target,
            action_type='verbal_warning',
            issued_by=self.manager_user,
            reason='Test proposal',
            is_proposal=True,
        )

    def test_unrelated_manager_cannot_attach_to_case(self):
        self.client.force_login(self.other_user)
        response = self.client.post(
            reverse('discipline:upload_doc', args=[self.proposal.pk]),
            {'documents': SimpleUploadedFile('evidence.pdf', b'%PDF-test')},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(DisciplineDocument.objects.filter(record=self.proposal).exists())

    def test_proposal_submitter_can_attach_safe_document(self):
        self.client.force_login(self.manager_user)
        response = self.client.post(
            reverse('discipline:upload_doc', args=[self.proposal.pk]),
            {'documents': SimpleUploadedFile('evidence.pdf', b'%PDF-test')},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(DisciplineDocument.objects.filter(record=self.proposal).exists())

    def test_document_delete_rejects_get(self):
        document = DisciplineDocument.objects.create(
            record=self.proposal,
            file=SimpleUploadedFile('evidence.pdf', b'%PDF-test'),
            uploaded_by=self.manager_user,
        )
        self.client.force_login(User.objects.create_user(username='test-admin', is_superuser=True))
        response = self.client.get(reverse('discipline:delete_doc', args=[document.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(DisciplineDocument.objects.filter(pk=document.pk).exists())

    def test_disallowed_upload_extension_is_rejected(self):
        self.client.force_login(self.manager_user)
        response = self.client.post(
            reverse('discipline:upload_doc', args=[self.proposal.pk]),
            {'documents': SimpleUploadedFile('payload.exe', b'not-an-executable')},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(DisciplineDocument.objects.filter(record=self.proposal).exists())
