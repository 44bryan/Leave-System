from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from .models import Employee
from .views import _new_import_password


class EmployeeSafetyTests(TestCase):
    def test_employee_delete_preserves_account_and_profile(self):
        admin = User.objects.create_superuser(username='test-admin')
        user = User.objects.create_user(username='test-employee')
        employee = Employee.objects.create(user=user, employee_id='TEST-001')
        self.client.force_login(admin)

        response = self.client.post(reverse('accounts:employee_delete', args=[employee.pk]))

        self.assertRedirects(response, reverse('accounts:employee_list'), fetch_redirect_response=False)
        self.assertTrue(Employee.objects.filter(pk=employee.pk, user=user).exists())

    def test_import_passwords_are_unique(self):
        first = _new_import_password()
        second = _new_import_password()
        self.assertGreaterEqual(len(first), 32)
        self.assertNotEqual(first, second)

    def test_password_reset_only_sends_for_confirmed_username(self):
        for username in ('test-first', 'test-second'):
            User.objects.create_user(
                username=username, first_name=username, email='shared@example.test',
                password=_new_import_password(),
            )
        response = self.client.post(reverse('accounts:password_reset'), {
            'step': '2', 'username': 'test-first', 'email': 'shared@example.test',
        })
        self.assertRedirects(response, reverse('accounts:password_reset_done'), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('test-first', mail.outbox[0].body)
