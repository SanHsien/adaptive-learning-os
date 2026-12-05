import unittest
from pathlib import Path
from browser_ocr_resource_smoke import darwin_browser_processes, darwin_browser_root


class DarwinBrowserScopeTests(unittest.TestCase):
    def test_versioned_root_includes_sibling_xpc_bundle(self):
        root = Path('/cache/ms-playwright/webkit-1234')
        executable = root / 'pw_run.sh'
        self.assertEqual(darwin_browser_root(executable), root.resolve())
        executable = root / 'Playwright.app/Contents/MacOS/Playwright'
        self.assertEqual(darwin_browser_root(executable), root.resolve())

    def test_scope_requires_executable_prefix_and_preserves_ancestry(self):
        root = '/cache/ms-playwright/webkit-1234'
        rows = {
            10: (1, 0, 'old', root + '/pw_run.sh'),
            11: (1, 0, 'new', root + '/Sibling.xpc/Contents/MacOS/Helper --flag'),
            12: (1, 0, 'new', root + '5/Other'),
            13: (1, 0, 'new', '/usr/bin/tool --path=' + root + '/Helper'),
            14: (99, 0, 'new', '/usr/bin/descendant'),
            15: (14, 0, 'new', '/usr/bin/child'),
        }
        found = darwin_browser_processes(rows, 99, root)
        self.assertEqual(found, {10, 11, 14, 15})
        baseline = {(10, 'old')}
        self.assertEqual({(pid, rows[pid][2]) for pid in found} - baseline,
                         {(11, 'new'), (14, 'new'), (15, 'new')})


if __name__ == '__main__':
    unittest.main()
