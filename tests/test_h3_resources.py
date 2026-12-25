"""Regression for exhausted database handles and mounted media placement."""
import gc
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from hapa_media_node.db import open_conn
from hapa_media_node.h3.service import H3Service, ServiceError
from hapa_media_node.h3.backends import BackendRegistry
from test_h3 import settings
from h3_fixtures import FixtureBackend
from PIL import Image

class Resources(unittest.TestCase):
    def test_connections_close_without_garbage_collection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            service = H3Service(settings(root), BackendRegistry([FixtureBackend()]))
            gc.disable()
            try:
                for _ in range(300):
                    with open_conn(root/'assets.sqlite') as db:
                        db.execute('SELECT 1')
                    with self.assertRaises(sqlite3.ProgrammingError):
                        db.execute('SELECT 1')
                    with service.connect() as db:
                        db.execute('SELECT 1')
                    with self.assertRaises(sqlite3.ProgrammingError):
                        db.execute('SELECT 1')
            finally:
                gc.enable()
            with open_conn(root/'test.sqlite') as db:
                db.execute('CREATE TABLE t (n INTEGER)')
                db.execute('INSERT INTO t VALUES (1)')
            with self.assertRaises(ValueError), open_conn(root/'test.sqlite') as db:
                db.execute('INSERT INTO t VALUES (2)')
                raise ValueError('rollback')
            with open_conn(root/'test.sqlite') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM t').fetchone()[0], 1)

    def test_external_import_and_missing_mount_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = root/'mount'/'media'
            media.mkdir(parents=True)
            env = {'HAPA_H3_MEDIA_ROOT': str(media), 'HAPA_H3_MEDIA_MOUNT': str(root/'mount')}
            with patch.dict(os.environ, env), patch.object(Path, 'is_mount', return_value=True):
                service = H3Service(settings(root/'local'), BackendRegistry([FixtureBackend()]))
                source = root/'source.png'
                Image.new('RGB', (32,32)).save(source)
                first = service.import_file(source, 'image')
                second = service.import_file(source, 'image')
                self.assertEqual(first['asset_id'],second['asset_id'])
                path,_ = service.asset_path(first['asset_id'])
                self.assertTrue(path.is_relative_to(media.resolve()))
                self.assertEqual(list((root/'local'/'artifacts').iterdir()), [])
                with patch.object(Path, 'is_mount', return_value=False), self.assertRaises(ServiceError):
                    service.import_file(source, 'image')
