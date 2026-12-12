"""Synthetic browser-account partition and session-switch regression."""
from playwright.sync_api import sync_playwright, expect
from browser_smoke import local_server


def main():
    state = {'account': 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'token': 'A' * 43}
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context()
        context.route('**/api/account', lambda route: route.fulfill(json={'accountId': state['account']}) if state['account'] else route.fulfill(status=401))
        context.route('**/auth/csrf', lambda route: route.fulfill(json={'csrfToken': state['token']}) if state['account'] else route.fulfill(status=401))
        def logout(route):
            assert route.request.headers['x-csrf-token'] == state['token']
            state['account'] = None
            route.fulfill(status=204)
        context.route('**/auth/logout', logout)
        def open_page(mode=''):
            page = context.new_page()
            page.goto(url.rstrip('/') + '/' + mode)
            expect(page.locator('main')).to_be_visible()
            return page
        def add(page, name):
            page.locator('#learnerName').fill(name)
            page.locator('#addLearner button').click()
            expect(page.locator('#learner')).to_contain_text(name)
        offline = open_page()
        add(offline, 'Offline synthetic learner')
        expect(offline.locator('[data-cloud-only]').first).to_be_hidden()
        offline.locator('#bootstrapLoad').evaluate('(button) => button.click()')
        expect(offline.locator('#bootstrapScope option')).to_have_count(0)
        a = open_page('?mode=cloud')
        expect(a.locator('#learner')).not_to_contain_text('Offline synthetic learner')
        add(a, 'Account A synthetic learner')
        second = open_page('?mode=cloud')
        expect(second.locator('#learner')).to_contain_text('Account A synthetic learner')
        a.locator('#accountLogout').click()
        expect(a.locator('#accountStatus')).to_contain_text('已登出')
        expect(second.locator('main')).to_be_hidden()
        expect(second.locator('#learner')).to_have_count(0)
        denied = context.new_page()
        denied.goto(url.rstrip('/') + '/?mode=cloud')
        expect(denied.locator('#accountLogin')).to_be_visible()
        expect(denied.locator('main')).to_be_hidden()
        state.update(account='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', token='B' * 43)
        b = open_page('?mode=cloud')
        expect(b.locator('#learner')).not_to_contain_text('Account A synthetic learner')
        add(b, 'Account B synthetic learner')
        state.update(account='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', token='C' * 43)
        b.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(b.locator('main')).to_be_hidden()
        reopened = open_page('?mode=cloud')
        expect(reopened.locator('#learner')).to_contain_text('Account A synthetic learner')
        expect(reopened.locator('#learner')).not_to_contain_text('Account B synthetic learner')
        offline.reload()
        expect(offline.locator('#learner')).to_contain_text('Offline synthetic learner')
        expect(offline.locator('#learner')).not_to_contain_text('Account A synthetic learner')
        browser.close()
    print('Account browser isolation smoke passed')


if __name__ == '__main__':
    main()
