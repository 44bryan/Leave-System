from django.test import TestCase

from .models import AppraisalRecord


class ScoringTests(TestCase):
    def test_independent_review_totals(self):
        for prefix in ('hr_ind', 'dir_ind', 'ceo_ind'):
            record = AppraisalRecord()
            self.assertIsNone(record._ind_total(prefix))
            for field in record._IND_PF + record._IND_AA:
                setattr(record, f'{prefix}_{field}', 5)
            self.assertEqual(record._ind_total(prefix), 20)
