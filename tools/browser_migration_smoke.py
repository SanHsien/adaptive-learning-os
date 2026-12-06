"""Cross-origin backup migration using synthetic browser data only."""
import json
import os
from threading import Thread

from browser_smoke import create_learner, create_subject, sync_playwright
from local_server import Handler, LocalServer


def export_backup(page):
    with page.expect_download() as pending:
        page.locator('#export').click()
    return json.loads(pending.value.path().read_text(encoding='utf-8'))


def main():
    with LocalServer(('127.0.0.1', 0), Handler, legacy_export=True) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                executable = os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE')
                options = {'executable_path': executable} if executable else {'channel': 'chrome'}
                browser = playwright.chromium.launch(**options, headless=True)
                try:
                    context = browser.new_context(accept_downloads=True)
                    page = context.new_page()
                    old = f'http://localhost:{server.server_port}'
                    new = f'http://127.0.0.1:{server.server_port}'
                    page.goto(old)
                    create_learner(page, 'Migration synthetic')
                    create_subject(page, 'Math', 'Version one', 'Migration question')
                    page.locator('#material').fill('Version two')
                    page.locator('#materialForm button').click()
                    page.wait_for_function("document.querySelector('#materialVersions').value === '2'")
                    backup = export_backup(page)
                    assert len(backup['materialVersions']) == 2
                    assert len(backup['attempts']) == 1
                    page.goto(new)
                    page.locator('#learnerName').wait_for()
                    assert page.locator('#learner option').count() == 1
                    page.locator('#importFile').set_input_files({'name': 'migration.json', 'mimeType': 'application/json', 'buffer': json.dumps(backup).encode()})
                    page.wait_for_function("document.querySelector('#material').value === 'Version two' && !document.querySelector('#workspace').hidden")
                    restored = export_backup(page)
                    for field in ('subject', 'materialVersions', 'attempts'):
                        assert restored[field] == backup[field], field
                    page.goto(old)
                    page.locator('#learner').select_option(label='Migration synthetic')
                    page.locator('#subject').select_option(label='Math')
                    page.wait_for_function("document.querySelector('#material').value === 'Version two' && !document.querySelector('#workspace').hidden")
                    assert export_backup(page)['attempts'] == backup['attempts']
                    context.close()
                    print('Migration: isolated origins; material, versions and attempts preserved; source retained.')
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(5)


if __name__ == '__main__':
    main()
