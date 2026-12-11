"""Local Chrome encrypted backup acceptance using an isolated synthetic profile."""
import json
from playwright.sync_api import expect, sync_playwright
from browser_smoke import local_server, create_learner, create_subject


def run():
    with local_server() as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='chrome', headless=True)
        try:
            page = browser.new_page(accept_downloads=True)
            page.goto(origin)
            create_learner(page, 'Synthetic encrypted A')
            create_subject(page, 'Synthetic subject', 'Synthetic confidential material', 'Synthetic question')
            count = page.locator('#learner option').count()
            password = 'synthetic-strong-passphrase'
            page.locator('#exportEncrypted').click()
            expect(page.locator('#backupDialog')).to_be_visible()
            page.locator('#backupCancel').click()
            expect(page.locator('#exportEncrypted')).to_be_enabled()
            page.locator('#exportEncrypted').click()
            page.locator('#backupPassword').fill(password)
            page.locator('#backupConfirm').fill('different-password')
            page.locator('#backupPasswordForm button[type=submit]').click()
            expect(page.locator('#backupPasswordError')).not_to_be_empty()
            page.locator('#backupConfirm').fill(password)
            with page.expect_download() as download:
                page.locator('#backupPasswordForm button[type=submit]').click()
            data = download.value.path().read_bytes()
            assert json.loads(data)['schema'] == 'learnforge/encrypted-v1'
            assert b'Synthetic confidential material' not in data
            expect(page.locator('#backupPassword')).to_have_value('')
            expect(page.locator('#exportEncrypted')).to_be_enabled()
            def restore(secret):
                page.locator('#importFullFile').set_input_files({'name':'synthetic.json','mimeType':'application/json','buffer':data})
                page.locator('#backupPassword').fill(secret)
                page.locator('#backupPasswordForm button[type=submit]').click()
                expect(page.locator('#exportEncrypted')).to_be_enabled()
            restore('incorrect-password')
            expect(page.locator('#learner option')).to_have_count(count)
            restore(password)
            expect(page.locator('#learner option')).to_have_count(count+1)
            expect(page.locator('#material')).to_have_value('Synthetic confidential material')
            expect(page.locator('#backupPassword')).to_have_value('')
            print('PASS: Chrome encrypted download, cancellation, mismatch, wrong-password isolation, IndexedDB restore')
        finally:
            browser.close()


if __name__ == '__main__':
    run()
