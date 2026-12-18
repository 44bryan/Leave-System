from datetime import date

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from accounts.models import Employee
from leaves.models import LeaveBalance, LeaveRequest, LeaveType


class TrackerTests(TestCase):
    def test_tracker_query_growth_and_missing_balances(self):
        def employee(index, role='employee'):
            user = User.objects.create_user(username=f'synthetic{index}')
            return Employee.objects.create(user=user, employee_id=f'T{index}', role=role)

        hr = employee(0, 'hr')
        self.client.force_login(hr.user)
        LeaveBalance.objects.create(employee=hr, year=2027, total_entitlement=20)
        LeaveRequest.objects.create(employee=hr, leave_type=LeaveType.objects.create(name='Test'),
                                    start_date=date(2027, 1, 4), end_date=date(2027, 1, 5),
                                    status='approved', reason='Synthetic')
        url = reverse('dashboard:tracker') + '?year=2027'
        self.client.get(url)
        with CaptureQueriesContext(connection) as small:
            self.client.get(url)
        for index in range(1, 11):
            employee(index)
        with CaptureQueriesContext(connection) as large:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        print(f'Tracker queries for 1 and 11 employees: {len(small)}, {len(large)}')
        self.assertLessEqual(len(large), len(small) + 1, (len(small), len(large)))
        self.assertEqual(LeaveBalance.objects.count(), 1)
        self.assertContains(response, 'Not configured', count=10)
        row = next(r for r in response.context['balances'] if r['employee'] == hr)
        self.assertEqual(row['balance'].remaining_days, 18)
