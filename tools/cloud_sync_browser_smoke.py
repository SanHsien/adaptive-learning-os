"""Synthetic two-device cloud snapshot browser smoke (no live server credentials)."""
import json
import uuid
from playwright.sync_api import sync_playwright, expect
from browser_smoke import local_server


def main():
    household = str(uuid.uuid4())
    epoch = str(uuid.uuid4())
    token = ['A' * 43]
    account = str(uuid.uuid4())
    def identity(page, session):
        page.route('**/api/account', lambda route: route.fulfill(json={'accountId': account}))
        page.route('**/auth/csrf', lambda route: route.fulfill(json={'csrfToken': session[0]}))
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        first = browser.new_context()
        source = first.new_page()
        source_token = ['A' * 43]
        identity(source, source_token)
        source.goto(url + '?mode=cloud')
        expect(source.locator('main')).to_be_visible()
        payload = source.evaluate('''async () => {
            const db = await import('/src/storage.js');
            const learner = await db.addLearner('Synthetic source');
            const subject = await db.addSubject(learner.id, 'Synthetic subject', 'First version');
            await db.saveMaterial(learner.id, subject.id, 'Second version');
            return db.exportSyncScope(learner.id, subject.id);
        }''')
        learner = payload['subject']['learnerId']
        subject = payload['subject']['id']
        snapshot = {'epoch': epoch, 'revision': 0, 'payload': None}
        scope = {'learners': [{'id': learner, 'household_id': household}],
                 'subjects': [{'id': subject, 'learner_id': learner, 'household_id': household}]}
        posts = []

        def data_response(route):
            if route.request.method == 'POST':
                operation = route.request.post_data_json
                assert route.request.headers['x-csrf-token'] == source_token[0]
                assert operation['epoch'] == epoch
                assert operation['baseRevision'] == snapshot['revision']
                posts.append(operation)
                snapshot.update(revision=snapshot['revision'] + 1, payload=operation['payload'])
                route.fulfill(json={'status': 'ok', 'revision': snapshot['revision']})
            else:
                route.fulfill(json=snapshot)

        def routes(page):

            page.route('**/api/learning-scope', lambda route: route.fulfill(json=scope))
            page.route(f'**/api/households/{household}/learners/{learner}/subjects/{subject}/data', data_response)

        def sync_preview(page):
            page.locator('#cloudLoad').click()
            expect(page.locator('#cloudHousehold option')).to_have_count(2)
            page.locator('#cloudHousehold').select_option(household)
            page.locator('#cloudPreviewButton').click()
            expect(page.locator('#cloudConsent')).to_be_enabled()
            expect(page.locator('#cloudSubmit')).to_be_disabled()

        routes(source)
        source.reload()
        source.locator('#learner').select_option(learner)
        source.locator('#subject').select_option(subject)
        sync_preview(source)
        assert not posts
        source.locator('#cloudConsent').check()
        source.locator('#cloudSubmit').click()
        expect(source.locator('#cloudStatus')).to_contain_text('同步成功')
        assert len(posts) == 1 and posts[0]['payload'] == payload
        second = browser.new_context()
        target = second.new_page()
        routes(target)
        identity(target, token)
        target.goto(url + '?mode=cloud')
        expect(target.locator('main')).to_be_visible()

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
        expect(target.locator('main')).to_be_hidden()
        assert learners() == []
        target.reload()
        expect(target.locator('main')).to_be_visible()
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
        updated = source.evaluate("""async ([learner, subject]) => {
            const db = await import('/src/storage.js');
            await db.saveMaterial(learner, subject, 'Third version');
            return db.exportSyncScope(learner, subject);
        }""", [learner, subject])
        sync_preview(source)
        source.locator('#cloudConsent').check()
        source.locator('#cloudSubmit').click()
        expect(source.locator('#cloudStatus')).to_contain_text('同步成功')
        assert len(posts) == 2 and snapshot['payload'] == updated
        sync_preview(target)
        expect(target.locator('#cloudRestore')).to_be_disabled()
        target.locator('#cloudRestoreConsent').check()
        target.locator('#cloudRestore').click()
        expect(target.locator('#cloudStatus')).to_contain_text('已還原雲端快照')
        assert target.evaluate('''async ([learner, subject]) =>
            (await import('/src/storage.js')).exportSyncScope(learner, subject)''', [learner, subject]) == updated
        second.close()
        first.close()
        browser.close()
    print('Synthetic two-device snapshot: consent, changed session, changed revision, stable IDs, material history, upload and existing-device restore passed')


if __name__ == '__main__':
    main()
