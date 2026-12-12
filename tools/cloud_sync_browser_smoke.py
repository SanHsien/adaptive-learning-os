"""Synthetic two-device cloud snapshot browser smoke (no live server credentials)."""
import json
import uuid
from playwright.sync_api import sync_playwright, expect
from browser_smoke import local_server


def main():
    household = str(uuid.uuid4())
    epoch = str(uuid.uuid4())
    token = ['A' * 43]
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        first = browser.new_context()
        source = first.new_page()
        source.goto(url)
        payload = source.evaluate('''async () => {
            const db = await import('/src/storage.js');
            const learner = await db.addLearner('Synthetic source');
            const subject = await db.addSubject(learner.id, 'Synthetic subject', 'First version');
            await db.saveMaterial(learner.id, subject.id, 'Second version');
            return db.exportSyncScope(learner.id, subject.id);
        }''')
        learner = payload['subject']['learnerId']
        subject = payload['subject']['id']
        snapshot = {'epoch': epoch, 'revision': 1, 'payload': payload}
        second = browser.new_context()
        target = second.new_page()
        target.route('**/auth/csrf', lambda route: route.fulfill(json={'csrfToken': token[0]}))
        target.route('**/api/learning-scope', lambda route: route.fulfill(json={
            'learners': [{'id': learner, 'household_id': household}],
            'subjects': [{'id': subject, 'learner_id': learner, 'household_id': household}],
        }))
        target.route(f'**/api/households/{household}/learners/{learner}/subjects/{subject}/data',
                     lambda route: route.fulfill(json=snapshot))
        target.goto(url)

        def preview():
            target.locator('#bootstrapLoad').click()
            expect(target.locator('#bootstrapScope option')).to_have_count(2)
            target.locator('#bootstrapScope').select_option(index=1)
            target.locator('#bootstrapName').fill('Synthetic restored')
            target.locator('#bootstrapPreview').click()
            expect(target.locator('#bootstrapConsent')).to_be_enabled()
            expect(target.locator('#bootstrapApply')).to_be_disabled()
            assert json.loads(target.locator('#bootstrapRemote').input_value())['payload'] == payload
            target.locator('#bootstrapConsent').check()

        def learners():
            return target.evaluate("async () => (await import('/src/storage.js')).listLearners()")

        preview()
        token[0] = 'B' * 43
        target.locator('#bootstrapApply').click()
        expect(target.locator('#bootstrapStatus')).to_contain_text('操作未完成')
        assert learners() == []
        preview()
        snapshot['revision'] = 2
        target.locator('#bootstrapApply').click()
        expect(target.locator('#bootstrapStatus')).to_contain_text('操作未完成')
        assert learners() == []
        preview()
        target.locator('#bootstrapApply').click()
        expect(target.locator('#bootstrapStatus')).to_contain_text('已建立本機學習空間')
        assert learners()[0]['cloudHouseholdId'] == household
        restored = target.evaluate('''async ([learner, subject]) =>
            (await import('/src/storage.js')).exportSyncScope(learner, subject)''', [learner, subject])
        assert restored == payload
        second.close()
        first.close()
        browser.close()
    print('Synthetic two-device snapshot: consent, changed session, changed revision, stable IDs and material history passed')


if __name__ == '__main__':
    main()
