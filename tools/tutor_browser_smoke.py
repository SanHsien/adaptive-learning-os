"""Chrome tutor integration smoke; all provider replies are synthetic."""
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from browser_smoke import create_learner, create_subject, select_learner, select_subject
from local_server import Handler, LocalServer


def run():
    with LocalServer(("127.0.0.1", 0), Handler) as server, sync_playwright() as playwright:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        calls = []
        external = []
        def answer(provider, prompt):
            calls.append((provider, prompt))
            return "<b>synthetic answer</b>"
        try:
            with patch("tutor_provider.configured_providers", return_value=["openai", "anthropic", "google"]), patch("tutor_provider.request_tutor", side_effect=answer):
                browser = playwright.chromium.launch(channel="chrome", headless=True)
                try:
                    context = browser.new_context()
                    def guard(route):
                        url = urlsplit(route.request.url)
                        if url.scheme in ("http", "https") and f"{url.scheme}://{url.netloc}" != origin:
                            external.append(route.request.url)
                            route.abort()
                        else:
                            route.continue_()
                    context.route("**/*", guard)
                    page = context.new_page()
                    page.goto(origin)
                    create_learner(page, "Synthetic A")
                    create_subject(page, "Physics", "Physics saved material", "Physics practice")
                    create_subject(page, "Biology", "Biology saved material", "Biology practice")
                    create_learner(page, "Synthetic B")
                    create_subject(page, "Astronomy", "Astronomy saved material", "Astronomy practice")
                    select_learner(page, "Synthetic A")
                    select_subject(page, "Physics")
                    def preview(provider, question):
                        page.locator("#tutorProvider").select_option(provider)
                        page.locator("#tutorQuestion").fill(question)
                        page.locator("#previewPrompt").click()
                        expect(page.locator("#tutorConsent")).to_be_enabled()
                        expect(page.locator("#sendTutor")).to_be_disabled()
                        return page.locator("#tutorPreview").input_value()
                    for label, provider in [("ChatGPT", "openai"), ("Claude", "anthropic"), ("Gemini", "google")]:
                        prompt = preview(label, "Synthetic question")
                        assert "Synthetic A" not in prompt and "Physics saved material" not in prompt
                        assert "Synthetic question" in prompt
                        before = len(calls)
                        page.locator("#tutorConsent").check()
                        expect(page.locator("#sendTutor")).to_be_enabled()
                        page.locator("#sendTutor").click()
                        expect(page.locator("#tutorAnswer")).to_have_text("<b>synthetic answer</b>")
                        expect(page.locator("#tutorAnswer b")).to_have_count(0)
                        assert calls[before:] == [(provider, prompt)]
                        expect(page.locator("#tutorConsent")).not_to_be_checked()
                    # Follow-up is excluded by default; explicit inclusion must be previewed and sent verbatim.
                    page.locator("#tutorQuestion").fill("Follow-up question")
                    expect(page.locator("#tutorAnswer")).to_have_text("<b>synthetic answer</b>")
                    page.locator("#previewPrompt").click()
                    expect(page.locator("#tutorConsent")).to_be_enabled()
                    assert "Synthetic question" not in page.locator("#tutorPreview").input_value()
                    page.locator("#tutorConsent").check()
                    page.locator("#tutorHistoryConsent").check()
                    expect(page.locator("#sendTutor")).to_be_disabled()
                    page.locator("#previewPrompt").click()
                    expect(page.locator("#tutorConsent")).to_be_enabled()
                    prompt = page.locator("#tutorPreview").input_value()
                    assert "Synthetic question" in prompt and "synthetic answer" in prompt and "Follow-up question" in prompt
                    before = len(calls)
                    page.locator("#tutorConsent").check()
                    page.locator("#sendTutor").click()
                    expect(page.locator("#tutorStatus")).to_contain_text("已收到回覆")
                    assert calls[before:] == [("google", prompt)]
                    expect(page.locator("#tutorHistoryConsent")).not_to_be_checked()
                    expect(page.locator("#tutorHistory")).to_contain_text("Synthetic question")
                    page.locator("#clearTutorHistory").click()
                    expect(page.locator("#tutorHistoryConsent")).to_be_disabled()
                    expect(page.locator("#tutorHistory")).to_be_empty()
                    expect(page.locator("#tutorAnswer")).to_be_empty()
                    # Diagnosis is derived only from the current catalog and explicitly selected attempts.
                    page.locator("#conceptName").fill("Synthetic concept marker")
                    page.locator("#conceptForm button").click()
                    expect(page.locator("#conceptChoice option").filter(has_text="Synthetic concept marker")).to_have_count(1)
                    page.locator("#conceptChoice").select_option(label="Synthetic concept marker")
                    page.locator("#bankQuestion").fill("Diagnostic recall marker")
                    page.locator("#questionForm button").click()
                    expect(page.locator("#questionBank").get_by_text("Diagnostic recall marker", exact=True)).to_be_visible()
                    page.locator("#questionBank").get_by_text("Diagnostic recall marker", exact=True).click()
                    page.locator("#answer").fill("Private answer marker")
                    page.locator("#hints").fill("1")
                    page.locator('button[name="result"][value="correct"]').click()
                    expect(page.locator("#dashboard-hinted")).to_have_text("1")
                    prompt = preview("ChatGPT", "Diagnostic opt-in")
                    assert "本機診斷摘要" not in prompt and "Diagnostic recall marker" not in prompt
                    page.locator("#tutorAttempts").check()
                    prompt = preview("ChatGPT", "Diagnostic opt-in")
                    assert "提示後答對 1" in prompt and "Diagnostic recall marker" in prompt
                    assert "Private answer marker" not in prompt and "Synthetic concept marker" not in prompt
                    assert "Astronomy practice" not in prompt and "Biology practice" not in prompt
                    before = len(calls)
                    page.locator("#tutorConsent").check()
                    page.locator("#sendTutor").click()
                    expect(page.locator("#tutorStatus")).to_contain_text("已收到回覆")
                    assert calls[before:] == [("openai", prompt)]
                    page.locator("#tutorAttempts").uncheck()
                    assert "本機診斷摘要" not in preview("ChatGPT", "Diagnostic opt-out")
                    page.locator("#tutorMaterial").check()
                    prompt = preview("ChatGPT", "Scope check")
                    assert "Physics saved material" in prompt and "Biology saved material" not in prompt
                    page.locator("#tutorConsent").check()
                    page.locator("#tutorQuestion").fill("Changed")
                    expect(page.locator("#sendTutor")).to_be_disabled()
                    preview("ChatGPT", "Stale response")
                    page.locator("#tutorConsent").check()
                    page.evaluate("""() => {
                        const original = window.fetch;
                        window.fetch = (input, options) =>
                          input === '/api/tutor' && JSON.parse(options.body).consent === true
                          ? new Promise(resolve => { window.releaseTutor = () => resolve(new Response(JSON.stringify({answer:'STALE RESPONSE'}), {status:200})); })
                          : original(input, options);
                    }""")
                    page.locator("#sendTutor").click()
                    page.wait_for_function("typeof window.releaseTutor === 'function'")
                    select_learner(page, "Synthetic B")
                    select_subject(page, "Astronomy")
                    page.evaluate("() => window.releaseTutor()")
                    page.evaluate("() => new Promise(resolve => setTimeout(resolve, 0))")
                    expect(page.locator("#tutorAnswer")).to_be_empty()
                    expect(page.locator("#tutorQuestion")).to_be_empty()
                    expect(page.locator("#tutorConsent")).not_to_be_checked()
                    assert not external, external
                    print("PASS: three synthetic providers, exact consent payload, plaintext response, multi-turn consent, history clear, diagnostic opt-in/out and exact payload, scope isolation, stale response rejection, zero external browser requests")
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)


if __name__ == "__main__":
    run()
