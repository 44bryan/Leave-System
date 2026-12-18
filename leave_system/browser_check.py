"""Render synthetic Django pages in local Chrome at desktop and phone widths."""
import os
from pathlib import Path
from urllib.parse import urlsplit


def main():
    os.environ['DJANGO_SETTINGS_MODULE'] = 'leave_system.test_settings'
    import django
    django.setup()
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.test import Client, override_settings
    from playwright.sync_api import sync_playwright
    from accounts.models import Employee

    call_command('migrate', verbosity=0, interactive=False)
    client = Client()
    with override_settings(ALLOWED_HOSTS=['testserver']):
        pages = {'login': client.get('/accounts/login/')}
        user = User.objects.create_user(username='synthetic', first_name='Example')
        Employee.objects.create(user=user, role='hr', employee_id='TEST')
        client.force_login(user)
        pages['tracker'] = client.get('/dashboard/tracker/')
        pages['requests'] = client.get('/leaves/my-requests/')
    output = Path('audit_and_improvement/screenshots')
    output.mkdir(exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='chrome', headless=True)
        for width, height in [(390, 844), (1440, 900)]:
            page = browser.new_page(viewport={'width': width, 'height': height})
            for name, response in pages.items():
                assert response.status_code == 200, (name, response.status_code)
                def serve(route):
                    url = urlsplit(route.request.url)
                    if url.hostname == 'testserver' and url.path == '/' + name:
                        route.fulfill(content_type='text/html', body=response.content)
                    elif url.hostname in {'cdn.jsdelivr.net', 'cdnjs.cloudflare.com'} and route.request.resource_type in {'stylesheet', 'font'}:
                        route.continue_()
                    else:
                        route.abort()
                page.route('**/*', serve)
                page.goto('http://testserver/' + name, timeout=45000)
                page.screenshot(path=output / f'{name}-{width}.png')
                print(name, width, page.evaluate('document.documentElement.scrollWidth'))
                page.unroute('**/*', serve)
            page.close()
        browser.close()


if __name__ == '__main__':
    main()
