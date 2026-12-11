"""Focused dashboard browser smoke with synthetic learner and subject data."""
from playwright.sync_api import expect, sync_playwright
from browser_smoke import local_server, create_learner, create_subject, select_learner, select_subject


def run():
    with local_server() as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page()
            page.goto(origin)
            create_learner(page, "Dashboard A")
            create_subject(page, "Physics", "Synthetic material", "Free practice")

            def counts(recall, transfer, hinted, incorrect, unseen):
                for key, value in zip(
                    ("recall", "transfer", "hinted", "incorrect", "unseen"),
                    (recall, transfer, hinted, incorrect, unseen),
                ):
                    expect(page.locator("#dashboard-" + key)).to_have_text(str(value))

            def add_question(question, kind):
                page.locator("#bankQuestion").fill(question)
                page.locator("#bankKind").select_option(kind)
                page.locator("#questionForm button").click()
                expect(page.locator("#questionBank").get_by_text(question, exact=True)).to_be_visible()

            def attempt(question, result, hints=0):
                page.locator("#questionBank").get_by_text(question, exact=True).click()
                page.locator("#answer").fill("Synthetic answer")
                page.locator("#hints").fill(str(hints))
                page.locator(f'button[name="result"][value="{result}"]').click()

            counts(0, 0, 0, 0, 0)
            page.locator("#conceptName").fill("Synthetic concept")
            page.locator("#conceptForm button").click()
            expect(page.locator("#conceptChoice option").filter(has_text="Synthetic concept")).to_have_count(1)
            page.locator("#conceptChoice").select_option(label="Synthetic concept")
            add_question("Recall question", "recall")
            page.locator("#conceptChoice").select_option(label="Synthetic concept")
            add_question("Transfer question", "transfer")
            counts(0, 0, 0, 0, 2)
            attempt("Recall question", "correct")
            counts(1, 0, 0, 0, 1)
            attempt("Transfer question", "correct")
            counts(1, 1, 0, 0, 0)
            attempt("Recall question", "incorrect")
            counts(0, 1, 0, 1, 0)
            attempt("Transfer question", "correct", 1)
            counts(0, 0, 1, 1, 0)
            create_subject(page, "Biology", "Other material", "Other practice")
            counts(0, 0, 0, 0, 0)
            select_subject(page, "Physics")
            counts(0, 0, 1, 1, 0)
            create_learner(page, "Dashboard B")
            create_subject(page, "Physics", "Other learner material", "Other learner practice")
            counts(0, 0, 0, 0, 0)
            select_learner(page, "Dashboard A")
            select_subject(page, "Physics")
            counts(0, 0, 1, 1, 0)
            print("PASS: latest catalog outcomes, regression, free practice exclusion, subject and learner isolation")
        finally:
            browser.close()


if __name__ == "__main__":
    run()
