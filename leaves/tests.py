from datetime import date

from django.contrib.auth.models import User
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse

from accounts.models import Employee
from notifications.models import Notification
from .models import LeaveBalance, LeaveRequest, LeaveType, PublicHoliday


class WorkflowTests(TestCase):
    def setUp(self):
        def create(role):
            user = User.objects.create_user(username=role)
            return Employee.objects.create(user=user, employee_id=role, role=role)

        self.manager = create('manager')
        self.hr = create('hr')
        self.staff = create('employee')
        self.staff.supervisor = self.manager
        self.staff.unit_head = create('unit_head')
        self.staff.requires_nurse_supt = True
        self.staff.nurse_superintendent = create('nurse_superintendent')
        self.staff.save()
        self.leave = LeaveRequest.objects.create(
            employee=self.staff, leave_type=LeaveType.objects.create(name='Synthetic'),
            start_date=date(2027, 1, 4), end_date=date(2027, 1, 5), reason='Test',
        )

    def test_required_reviews(self):
        for reviewer, route, status in (
            (self.manager, 'manager_action', 'pending'),
            (self.hr, 'hr_action', 'manager_approved'),
        ):
            self.leave.status = status
            self.leave.save()
            self.client.force_login(reviewer.user)
            response = self.client.post(reverse('leaves:' + route, args=[self.leave.pk]),
                                        {'action': 'approve'})
            self.assertEqual(response.status_code, 302)
            self.leave.refresh_from_db()
            self.assertEqual(self.leave.status, status)

    def test_cancel_requires_post_and_owner(self):
        url = reverse('leaves:cancel', args=[self.leave.pk])
        self.client.force_login(self.manager.user)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.staff.user)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'pending')
        self.client.post(url)
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'cancelled')

    def test_balance_and_calendar(self):
        balance = LeaveBalance.objects.create(employee=self.staff, year=2027, total_entitlement=18)
        self.assertEqual(balance.remaining_days, 18)
        self.leave.status = 'approved'
        self.leave.save()
        self.assertEqual(balance.remaining_days, 16)
        self.leave.save()
        self.assertEqual(balance.remaining_days, 16)
        PublicHoliday.objects.create(name='Annual', date=date(2026, 1, 4), recurring=True)
        PublicHoliday.objects.create(name='Fixed', date=date(2027, 1, 5), recurring=False)
        self.assertEqual(LeaveRequest._count_working_days(date(2027, 1, 2), date(2027, 1, 6)), 1)

    def test_notification_recipient(self):
        item = Notification.objects.create(recipient=self.staff.user, title='Test', message='Example')
        self.client.force_login(self.manager.user)
        self.assertEqual(self.client.get(reverse('notifications:detail', args=[item.pk])).status_code, 404)
        item.refresh_from_db()
        self.assertFalse(item.is_read)

    def test_reconciliation_reports_missing_balances_without_writes(self):
        import json
        from io import StringIO
        from django.core.management import call_command
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.leave.status = 'approved'
        self.leave.save()
        output = StringIO()
        with CaptureQueriesContext(connection) as queries:
            call_command('audit_leave_balances', year=2027, stdout=output)
        self.assertTrue(all(query['sql'].startswith('SELECT') for query in queries))
        report = json.loads(output.getvalue())
        self.assertEqual(report['days_without_balance'], 2)
        self.assertEqual(report['remaining_days_on_existing_balances'], 0)
        self.assertEqual(report['employees_missing_balance_with_deductions'], 1)


class ConcurrentLeaveTests(TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update')
    def test_two_cancellations_notify_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from unittest.mock import patch
        from django.db import connections

        manager = Employee.objects.create(user=User.objects.create_user(username='boss'),
                                          employee_id='B', role='manager')
        staff = Employee.objects.create(user=User.objects.create_user(username='staff'),
                                        employee_id='S', supervisor=manager)
        leave = LeaveRequest.objects.create(
            employee=staff, leave_type=LeaveType.objects.create(name='Synthetic'),
            start_date=date(2027, 1, 4), end_date=date(2027, 1, 5), reason='Test',
        )
        url = reverse('leaves:cancel', args=[leave.pk])
        barrier = Barrier(2)

        def cancel(client):
            try:
                barrier.wait(timeout=10)
                return client.post(url).status_code
            finally:
                connections.close_all()

        clients = [Client(), Client()]
        for client in clients:
            client.force_login(staff.user)
        with patch('leaves.views.notify') as notify, ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(cancel, clients)), [302, 302])
            notify.assert_called_once()
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'cancelled')
