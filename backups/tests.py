import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import TestCase

from . import engine


class RecoveryTests(TestCase):
    def test_isolated_database_and_media_recovery(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source.sqlite3'
            restored = root / 'restored.sqlite3'
            media = root / 'source' / 'media'
            media.mkdir(parents=True)
            (media / 'sample.txt').write_bytes(b'synthetic document')
            with closing(sqlite3.connect(source)) as db:
                db.execute('CREATE TABLE sample (id INTEGER PRIMARY KEY)')
                db.execute('INSERT INTO sample VALUES (17)')
                db.commit()
            config = {'engine': 'sqlite3', 'name': source}
            with patch.object(engine, '_get_db_settings', return_value=config):
                engine._dump_database(folder)
                config['name'] = restored
                engine._restore_database(folder)
            with closing(sqlite3.connect(restored)) as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(), ('ok',))
                self.assertEqual(db.execute('SELECT * FROM sample').fetchall(), [(17,)])
            with self.settings(MEDIA_ROOT=media):
                self.assertEqual(engine._archive_media(folder)[1], 1)
            destination = root / 'restored' / 'media'
            with self.settings(MEDIA_ROOT=destination):
                engine._restore_media(folder)
            self.assertEqual((destination / 'sample.txt').read_bytes(), b'synthetic document')

    def test_missing_components_fail(self):
        with TemporaryDirectory() as folder:
            for restore in (engine._restore_database, engine._restore_media):
                with self.assertRaises(ValueError):
                    restore(folder)
