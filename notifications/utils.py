import logging
import threading
from .models import Notification

logger = logging.getLogger(__name__)


# Map notification_type -> source_module for auto-detection
_TYPE_MODULE_MAP = {
    'leave_submitted': 'leaves', 'leave_manager_approved': 'leaves',
    'leave_hr_approved': 'leaves', 'leave_approved': 'leaves',
    'leave_rejected': 'leaves', 'leave_cancelled': 'leaves',
    'discipline': 'discipline',
    'contract_issued': 'contracts', 'contract_renewed': 'contracts',
    'contract_terminated': 'contracts', 'contract_expiry': 'contracts',
    'account_activated': 'accounts',
    'appraisal_warning': 'appraisals', 'appraisal': 'appraisals',
    'payslip': 'payroll',
    'recognition': 'recognition',
    'recruitment': 'recruitment',
    'medical_leave': 'medical',
    'announcement': 'system',
    'escalation': 'system',
    'reminder': 'system',
    'birthday': 'system',
    'system': 'system',
}

# Types that imply an action is required from the recipient
_ACTION_TYPES = {
    'leave_submitted',
    'appraisal',
    'appraisal_warning',
    'escalation',
    'medical_leave',
}


def notify(recipient_user, title, message, notification_type='system', url='',
           source_module='', entity_type='', entity_id=None,
           priority='normal', action_required=None):
    """Create an in-app notification with metadata, send email and WhatsApp in background."""
    # Auto-detect source module if not provided
    if not source_module:
        source_module = _TYPE_MODULE_MAP.get(notification_type, 'system')

    # Auto-detect action_required if not explicitly set
    if action_required is None:
        action_required = notification_type in _ACTION_TYPES

    # Only allow local URLs (prevent open redirect / phishing)
    if url and not url.startswith('/'):
        url = ''

    notif = Notification.objects.create(
        recipient=recipient_user,
        title=title,
        message=message,
        notification_type=notification_type,
        url=url,
        source_module=source_module,
        entity_type=entity_type,
        entity_id=entity_id,
        priority=priority,
        action_required=action_required,
    )

    # Check user preferences before sending external notifications
    _check_prefs_and_send(recipient_user, title, message, notification_type, url)

    return notif


def mark_entity_notifications_actioned(entity_type, entity_id, recipient_user=None):
    """Mark all action_required notifications for a given entity as completed.
    Call this when an approval/rejection is performed to auto-clear pending tasks."""
    qs = Notification.objects.filter(
        entity_type=entity_type,
        entity_id=entity_id,
        action_required=True,
        action_completed=False,
    )
    if recipient_user:
        qs = qs.filter(recipient=recipient_user)
    qs.update(action_completed=True)


def _check_prefs_and_send(user, title, message, notification_type, url):
    """Check notification preferences before dispatching to external channels."""
    from .models import NotificationPreference

    try:
        prefs = NotificationPreference.objects.get(user=user)
    except NotificationPreference.DoesNotExist:
        prefs = None  # Default: send all

    send_email = True
    send_whatsapp = True

    if prefs:
        send_email = prefs.email_enabled
        send_whatsapp = prefs.whatsapp_enabled

        # Check category preferences for optional notification types
        _cat_map = {
            'leaves': prefs.cat_leave,
            'medical': prefs.cat_leave,
            'appraisals': prefs.cat_appraisal,
            'contracts': prefs.cat_contract,
            'discipline': prefs.cat_discipline,
            'payroll': prefs.cat_payroll,
            'recognition': prefs.cat_recognition,
        }
        module = _TYPE_MODULE_MAP.get(notification_type, 'system')
        if module in _cat_map and not _cat_map[module]:
            send_email = False
            send_whatsapp = False

        if notification_type == 'birthday' and not prefs.cat_birthday:
            send_email = False
            send_whatsapp = False
        if notification_type == 'reminder' and not prefs.cat_reminder:
            send_email = False
            send_whatsapp = False
        if notification_type == 'announcement' and not prefs.cat_announcement:
            send_email = False
            send_whatsapp = False

    # Always send for critical action-required items regardless of preferences
    if notification_type in ('escalation',):
        send_email = True

    # Enforce quiet hours — suppress non-critical external delivery during quiet period
    if prefs and prefs.quiet_start and prefs.quiet_end:
        if notification_type not in ('escalation',):
            from django.utils import timezone as _tz
            now_time = _tz.localtime().time()
            if prefs.quiet_start <= prefs.quiet_end:
                in_quiet = prefs.quiet_start <= now_time <= prefs.quiet_end
            else:
                # Overnight range, e.g. 20:00–07:00
                in_quiet = now_time >= prefs.quiet_start or now_time <= prefs.quiet_end
            if in_quiet:
                send_email = False
                send_whatsapp = False

    if send_email:
        threading.Thread(
            target=_send_email,
            args=(user, title, message, notification_type, url),
            daemon=True,
        ).start()

    if send_whatsapp:
        threading.Thread(
            target=_send_whatsapp,
            args=(user, title, message, url),
            daemon=True,
        ).start()


def _send_email(user, title, message, notification_type='system', url=''):
    """Send a professional HTML email if EMAIL_NOTIFICATIONS_ENABLED=True."""
    try:
        import html as _html
        from django.conf import settings
        if not getattr(settings, 'EMAIL_NOTIFICATIONS_ENABLED', False):
            logger.debug('EMAIL_NOTIFICATIONS_ENABLED is False -- skipping email for "%s"', title)
            return
        if not user.email:
            logger.warning('Email skipped: user "%s" has no email address.', user.username)
            return

        from django.core.mail import EmailMultiAlternatives

        color      = '#2db4c3'
        first_name = _html.escape(user.first_name or user.username)
        safe_title = _html.escape(title)

        site_base = getattr(settings, 'SITE_URL', '').rstrip('/')
        app_url   = (site_base + url) if (url and url.startswith('/')) else url

        plain = (
            f"Dear {first_name},\n\n"
            f"{title}\n\n"
            f"{message}\n\n"
            + (f"View in AEF HRM: {app_url}\n\n" if app_url else "")
            + "---\nAEF HRM | Africa Eye Foundation\n"
              "This is an automated message. Please do not reply."
        )

        btn = (
            f'<tr><td style="padding-top:28px;">'
            f'<a href="{app_url}" style="display:inline-block;'
            f'background-color:{color};color:#ffffff;text-decoration:none;'
            f'font-size:14px;font-weight:600;padding:12px 30px;'
            f'border-radius:6px;font-family:Arial,sans-serif;">'
            f'Open in AEF HRM &rarr;</a></td></tr>'
        ) if app_url else ''

        logo_url = f"{site_base}/static/LOGO.png" if site_base else ''
        if logo_url:
            logo_img = (
                f'<img src="{logo_url}" '
                f'alt="Africa Eye Foundation" '
                f'width="160" style="max-width:160px;height:auto;display:block;margin:0 auto;" />'
            )
        else:
            logo_img = (
                '<p style="margin:0;font-size:16px;font-weight:800;color:#0A4D68;'
                'letter-spacing:1px;">Africa Eye Foundation</p>'
            )

        email = EmailMultiAlternatives(
            subject=f'[AEF HRM] {title}',
            body=plain,
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'AEF HRM <noreply@aef-hrm.com>'),
            to=[user.email],
        )

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
</head>
<body style="margin:0;padding:0;background:#f0f4f8;
             font-family:Arial,'Helvetica Neue',sans-serif;color:#1a202c;">

  <table width="100%" cellpadding="0" cellspacing="0"
         style="background:#f0f4f8;padding:40px 16px;">
    <tr><td align="center">
      <table width="580" cellpadding="0" cellspacing="0"
             style="max-width:580px;width:100%;">

        <tr>
          <td style="background:#ffffff;border-radius:10px 10px 0 0;
                     padding:24px 40px;border-bottom:1px solid #e8edf2;
                     text-align:center;">
            {logo_img}
          </td>
        </tr>

        <tr>
          <td style="background:#ffffff;border-radius:0 0 10px 10px;
                     border-top:3px solid {color};
                     box-shadow:0 4px 16px rgba(0,0,0,0.08);">
            <table width="100%" cellpadding="0" cellspacing="0">
              <tr>
                <td style="padding:32px 40px 0 40px;">
                  <p style="margin:0 0 6px 0;font-size:11px;font-weight:700;
                             color:{color};letter-spacing:2px;
                             text-transform:uppercase;">HR Notification</p>
                  <h1 style="margin:0 0 20px 0;font-size:20px;font-weight:700;
                              color:#0d1b2a;line-height:1.35;">{safe_title}</h1>
                  <p style="margin:0;font-size:15px;color:#374151;">
                    Dear <strong>{first_name}</strong>,
                  </p>
                </td>
              </tr>
              <tr>
                <td style="padding:16px 40px 0 40px;">
                  <div style="font-size:15px;color:#4a5568;line-height:1.8;
                               border-left:3px solid {color};padding-left:16px;">
                    {_html.escape(message).replace(chr(10), '<br>')}
                  </div>
                </td>
              </tr>
              <tr>
                <td style="padding:0 40px;">
                  <table cellpadding="0" cellspacing="0">{btn}</table>
                </td>
              </tr>
              <tr>
                <td style="padding:32px 40px 0 40px;">
                  <div style="height:1px;background:#e2e8f0;"></div>
                </td>
              </tr>
              <tr>
                <td style="padding:20px 40px 32px 40px;">
                  <p style="margin:0;font-size:12px;color:#a0aec0;line-height:1.7;">
                    This is an automated notification from
                    <strong style="color:#718096;">AEF HRM</strong>
                    &mdash; Africa Eye Foundation.<br>
                    Please do not reply. Log in to manage your notifications.
                  </p>
                </td>
              </tr>
            </table>
          </td>
        </tr>

        <tr>
          <td style="padding-top:18px;text-align:center;">
            <p style="margin:0;font-size:11px;color:#a0aec0;">
              &copy; Africa Eye Foundation &mdash; All rights reserved
            </p>
          </td>
        </tr>

      </table>
    </td></tr>
  </table>

</body>
</html>"""

        email.attach_alternative(html, 'text/html')

        try:
            email.send()
            logger.info('Email sent to %s: "%s"', user.email, title)
        except Exception as smtp_err:
            logger.error('Failed to send email to %s ("%s"): %s', user.email, title, smtp_err)

    except Exception as e:
        logger.error('Unexpected error in _send_email for user %s: %s',
                     getattr(user, 'username', '?'), e)


def _send_whatsapp(user, title, message, url=''):
    """Send a WhatsApp message via Meta WhatsApp Business Cloud API."""
    try:
        from .models import WhatsAppConfig, WhatsAppLog

        config = WhatsAppConfig.load()
        if not config.is_active:
            return
        if not config.phone_number_id or not config.access_token:
            logger.warning('WhatsApp skipped: Meta Cloud API credentials not configured.')
            return

        try:
            phone = user.employee.phone.strip()
        except Exception:
            phone = ''

        if not phone:
            logger.debug('WhatsApp skipped: user "%s" has no phone number.', user.username)
            return

        # Normalize to E.164 format
        phone = _normalize_phone(phone, config.default_country_code)
        if not phone:
            logger.warning('WhatsApp skipped: invalid phone for user "%s".', user.username)
            return

        from django.conf import settings
        site_base = getattr(settings, 'SITE_URL', '').rstrip('/')
        app_url = (site_base + url) if (url and url.startswith('/')) else url

        first_name = user.first_name or user.username
        body = (
            f"*AEF HRM — {title}*\n\n"
            f"Dear {first_name},\n\n"
            f"{message}"
            + (f"\n\n{app_url}" if app_url else "")
            + "\n\n_Africa Eye Foundation — Automated notification_"
        )

        # Create log entry
        log_entry = WhatsAppLog.objects.create(
            recipient=user,
            phone_number=phone,
            message_body=body[:2000],
            status=WhatsAppLog.STATUS_PENDING,
        )

        # Send via Meta Cloud API
        import requests as req
        api_url = (
            f'https://graph.facebook.com/{config.graph_api_version}'
            f'/{config.phone_number_id}/messages'
        )
        headers = {
            'Authorization': f'Bearer {config.access_token}',
            'Content-Type': 'application/json',
        }
        payload = {
            'messaging_product': 'whatsapp',
            'recipient_type': 'individual',
            'to': phone.lstrip('+'),
            'type': 'text',
            'text': {'preview_url': True, 'body': body},
        }

        resp = req.post(api_url, json=payload, headers=headers, timeout=15)

        if resp.status_code in (200, 201):
            data = resp.json()
            meta_msg_id = ''
            if 'messages' in data and data['messages']:
                meta_msg_id = data['messages'][0].get('id', '')
            log_entry.status = WhatsAppLog.STATUS_SENT
            log_entry.meta_message_id = meta_msg_id
            log_entry.save(update_fields=['status', 'meta_message_id', 'updated_at'])
            logger.info('WhatsApp sent to %s: "%s" (msg_id=%s)', phone, title, meta_msg_id)
        else:
            error_text = resp.text[:500]
            log_entry.status = WhatsAppLog.STATUS_FAILED
            log_entry.error_message = f'HTTP {resp.status_code}: {error_text}'
            log_entry.save(update_fields=['status', 'error_message', 'updated_at'])
            logger.error('WhatsApp failed for %s ("%s"): %s %s',
                         phone, title, resp.status_code, error_text)

    except Exception as e:
        logger.error('Unexpected error in _send_whatsapp for user %s: %s',
                     getattr(user, 'username', '?'), e)
        try:
            from .models import WhatsAppLog
            WhatsAppLog.objects.create(
                recipient=user,
                phone_number=phone if 'phone' in dir() else '?',
                message_body=str(title)[:200],
                status=WhatsAppLog.STATUS_FAILED,
                error_message=str(e)[:500],
            )
        except Exception:
            pass


def _normalize_phone(phone, default_country_code='+237'):
    """Normalize a phone number to E.164 format for Cameroon (+237)."""
    import re
    phone = re.sub(r'[\s\-\(\)]', '', phone)
    if not phone:
        return ''
    if phone.startswith('+'):
        return phone
    if phone.startswith('00'):
        return '+' + phone[2:]
    # Cameroon numbers: 6xxxxxxxx or 2xxxxxxxx (9 digits)
    phone = phone.lstrip('0')
    if len(phone) >= 9 and not phone.startswith(default_country_code.lstrip('+')):
        return default_country_code + phone
    return '+' + phone
