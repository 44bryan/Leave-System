"""
Backup Storage Backends
========================
Handles writing backup archives to and reading from various destinations:
local filesystem, SFTP, and S3-compatible object storage.
"""
import os
import shutil
from pathlib import Path


class LocalStorage:
    """Store backups on the local server filesystem."""

    def __init__(self, base_path):
        self.base_path = Path(base_path)

    def ensure_dir(self):
        self.base_path.mkdir(parents=True, exist_ok=True)

    def upload(self, local_file, remote_name):
        self.ensure_dir()
        dest = self.base_path / remote_name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(local_file, dest)
        return str(dest)

    def download(self, remote_name, local_file):
        src = self.base_path / remote_name
        if not src.exists():
            raise FileNotFoundError(f"Backup file not found: {src}")
        shutil.copy2(src, local_file)
        return str(local_file)

    def delete(self, remote_name):
        target = self.base_path / remote_name
        if target.exists():
            target.unlink()

    def exists(self, remote_name):
        return (self.base_path / remote_name).exists()

    def list_files(self):
        self.ensure_dir()
        return [f.name for f in self.base_path.iterdir() if f.is_file()]

    def get_size(self, remote_name):
        p = self.base_path / remote_name
        return p.stat().st_size if p.exists() else 0

    def get_free_space(self):
        """Return free disk space in bytes."""
        try:
            stat = os.statvfs(str(self.base_path))
            return stat.f_bavail * stat.f_frsize
        except (OSError, AttributeError):
            # Windows or error
            try:
                total, used, free = shutil.disk_usage(str(self.base_path))
                return free
            except Exception:
                return -1

    def test_connection(self):
        """Test that the directory is writable."""
        try:
            self.ensure_dir()
            test_file = self.base_path / '.backup_test'
            test_file.write_text('ok')
            test_file.unlink()
            return True, 'Local storage is writable'
        except Exception as e:
            return False, str(e)


class SFTPStorage:
    """Store backups on a remote server via SFTP."""

    def __init__(self, host, port, username, password='', key_path='', remote_path='/backups'):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.key_path = key_path
        self.remote_path = remote_path

    def _connect(self):
        import paramiko
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        connect_kwargs = {
            'hostname': self.host,
            'port': self.port,
            'username': self.username,
        }
        if self.key_path and os.path.exists(self.key_path):
            connect_kwargs['key_filename'] = self.key_path
        elif self.password:
            connect_kwargs['password'] = self.password
        ssh.connect(**connect_kwargs)
        sftp = ssh.open_sftp()
        return ssh, sftp

    def _ensure_remote_dir(self, sftp):
        parts = self.remote_path.strip('/').split('/')
        current = ''
        for part in parts:
            current += f'/{part}'
            try:
                sftp.stat(current)
            except FileNotFoundError:
                sftp.mkdir(current)

    def upload(self, local_file, remote_name):
        ssh, sftp = self._connect()
        try:
            self._ensure_remote_dir(sftp)
            remote_full = f"{self.remote_path}/{remote_name}"
            sftp.put(local_file, remote_full)
            return remote_full
        finally:
            sftp.close()
            ssh.close()

    def download(self, remote_name, local_file):
        ssh, sftp = self._connect()
        try:
            remote_full = f"{self.remote_path}/{remote_name}"
            sftp.get(remote_full, local_file)
            return local_file
        finally:
            sftp.close()
            ssh.close()

    def delete(self, remote_name):
        ssh, sftp = self._connect()
        try:
            sftp.remove(f"{self.remote_path}/{remote_name}")
        finally:
            sftp.close()
            ssh.close()

    def exists(self, remote_name):
        ssh, sftp = self._connect()
        try:
            sftp.stat(f"{self.remote_path}/{remote_name}")
            return True
        except FileNotFoundError:
            return False
        finally:
            sftp.close()
            ssh.close()

    def test_connection(self):
        try:
            ssh, sftp = self._connect()
            self._ensure_remote_dir(sftp)
            # Write and remove test file
            test_path = f"{self.remote_path}/.backup_test"
            with sftp.open(test_path, 'w') as f:
                f.write('ok')
            sftp.remove(test_path)
            sftp.close()
            ssh.close()
            return True, f'SFTP connection to {self.host} successful'
        except Exception as e:
            return False, str(e)


class S3Storage:
    """Store backups in S3-compatible object storage (AWS S3, MinIO, Backblaze B2, Wasabi)."""

    def __init__(self, endpoint, bucket, access_key, secret_key, region='', prefix=''):
        self.endpoint = endpoint
        self.bucket = bucket
        self.access_key = access_key
        self.secret_key = secret_key
        self.region = region
        self.prefix = prefix.strip('/')

    def _get_client(self):
        import boto3
        kwargs = {
            'aws_access_key_id': self.access_key,
            'aws_secret_access_key': self.secret_key,
        }
        if self.endpoint:
            kwargs['endpoint_url'] = self.endpoint
        if self.region:
            kwargs['region_name'] = self.region
        return boto3.client('s3', **kwargs)

    def _key(self, remote_name):
        if self.prefix:
            return f"{self.prefix}/{remote_name}"
        return remote_name

    def upload(self, local_file, remote_name):
        client = self._get_client()
        key = self._key(remote_name)
        client.upload_file(local_file, self.bucket, key)
        return key

    def download(self, remote_name, local_file):
        client = self._get_client()
        key = self._key(remote_name)
        client.download_file(self.bucket, key, local_file)
        return local_file

    def delete(self, remote_name):
        client = self._get_client()
        client.delete_object(Bucket=self.bucket, Key=self._key(remote_name))

    def exists(self, remote_name):
        client = self._get_client()
        try:
            client.head_object(Bucket=self.bucket, Key=self._key(remote_name))
            return True
        except Exception:
            return False

    def test_connection(self):
        try:
            client = self._get_client()
            client.head_bucket(Bucket=self.bucket)
            return True, f'S3 connection to {self.bucket} successful'
        except Exception as e:
            return False, str(e)


def get_storage_backend(destination):
    """Factory: return the appropriate storage backend for a BackupDestination instance."""
    from .models import BackupDestination
    if destination.dest_type == BackupDestination.TYPE_LOCAL:
        return LocalStorage(destination.local_path)
    elif destination.dest_type == BackupDestination.TYPE_SFTP:
        return SFTPStorage(
            host=destination.sftp_host,
            port=destination.sftp_port,
            username=destination.sftp_username,
            password=destination.sftp_password,
            key_path=destination.sftp_key_path,
            remote_path=destination.sftp_path,
        )
    elif destination.dest_type == BackupDestination.TYPE_S3:
        return S3Storage(
            endpoint=destination.s3_endpoint,
            bucket=destination.s3_bucket,
            access_key=destination.s3_access_key,
            secret_key=destination.s3_secret_key,
            region=destination.s3_region,
            prefix=destination.s3_prefix,
        )
    raise ValueError(f"Unknown destination type: {destination.dest_type}")
