"""Windows ACL tests using synthetic directories."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(sys.platform == 'win32', 'Windows ACL')
class WindowsStorageTests(unittest.TestCase):
    def test_create_and_reopen_private_directory(self):
        from windows_storage import private_directory, is_private_directory
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / 'private'
            private_directory(path)
            self.assertTrue(is_private_directory(path))
            private_directory(path)
            self.assertTrue(is_private_directory(path))
            with self.assertRaises(OSError):
                private_directory(path, exist_ok=False)

    def test_reject_inherited_directory_and_regular_file(self):
        from windows_storage import private_directory, is_private_directory
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch) / 'inherited'
            directory.mkdir()
            self.assertFalse(is_private_directory(directory))
            with self.assertRaises(OSError):
                private_directory(directory)
            path = Path(scratch) / 'file'
            path.write_text('synthetic')
            self.assertFalse(is_private_directory(path))
            with self.assertRaises(OSError):
                private_directory(path)
            self.assertEqual(path.read_text(), 'synthetic')

    def test_reject_junction(self):
        from windows_storage import private_directory, is_private_directory
        with tempfile.TemporaryDirectory() as scratch:
            target = Path(scratch) / 'target'
            private_directory(target)
            junction = Path(scratch) / 'junction'
            subprocess.run(['cmd', '/c', 'mklink', '/J', str(junction), str(target)],
                           check=True, capture_output=True)
            try:
                self.assertFalse(is_private_directory(junction))
                with self.assertRaises(OSError):
                    private_directory(junction)
                self.assertTrue(is_private_directory(target))
            finally:
                junction.rmdir()


if __name__ == '__main__':
    unittest.main()
