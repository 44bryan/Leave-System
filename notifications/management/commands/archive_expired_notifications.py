"""Auto-archive notifications past their expires_at timestamp."""
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = 'Archive notifications that have passed their expiry date.'

    def handle(self, *args, **options):
        from notifications.models import Notification

        now = timezone.now()
        expired = Notification.objects.filter(
            expires_at__lte=now,
            is_archived=False,
        )
        count = expired.update(is_archived=True)
        if count:
            self.stdout.write(self.style.SUCCESS(f'Archived {count} expired notification(s).'))
        else:
            self.stdout.write('No expired notifications to archive.')
