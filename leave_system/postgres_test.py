"""Run Django tests against a disposable loopback-only PostgreSQL cluster."""
import os
import secrets
import socket
import subprocess
import tempfile
from pathlib import Path


def main():
    from . import test_settings
    from django.core.management import execute_from_command_line

    binaries = Path(os.getenv('PG_TEST_BIN', 'C:/Program Files/PostgreSQL/18/bin'))
    password = secrets.token_urlsafe(32)
    with tempfile.TemporaryDirectory(prefix='hrm-pg-') as folder:
        data = Path(folder) / 'cluster'
        credential = Path(folder) / 'init-password'
        credential.write_text(password, encoding='ascii')
        subprocess.run([binaries / 'initdb', '-D', data, '-U', 'hrmtest', '-A',
                        'scram-sha-256', f'--pwfile={credential}', '--encoding=UTF8', '--locale=C'],
                       check=True)
        credential.unlink()
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        control = [binaries / 'pg_ctl', '-D', data, '-w']
        subprocess.run(control + ['-l', Path(folder) / 'test.log', '-o',
                                  f'-h 127.0.0.1 -p {port}', 'start'], check=True)
        try:
            test_settings.DATABASES = {'default': {
                'ENGINE': 'django.db.backends.postgresql', 'NAME': 'postgres',
                'USER': 'hrmtest', 'PASSWORD': password, 'HOST': '127.0.0.1', 'PORT': port,
            }}
            os.environ['DJANGO_SETTINGS_MODULE'] = 'leave_system.test_settings'
            execute_from_command_line(['manage.py', 'test', '--noinput'])
        finally:
            subprocess.run(control + ['stop', '-m', 'fast'], check=True)


if __name__ == '__main__':
    main()
