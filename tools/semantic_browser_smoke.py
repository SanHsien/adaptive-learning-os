"""Focused Chrome smoke for local semantic search using synthetic data only."""
import argparse
import tempfile
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect

from browser_smoke import create_learner, create_subject, select_learner, select_subject
from local_server import Handler, LocalServer
from semantic_search import LocalEmbedder


def run(model_path):
    first = "Water freezes at zero degrees Celsius."
    second = "Plants use sunlight to produce sugars through photosynthesis."
    third = "The Earth orbits the Sun."
    with tempfile.TemporaryDirectory() as storage, sync_playwright() as playwright:
        server = LocalServer(("127.0.0.1", 0), Handler, storage=Path(storage),
                             semantic_embedder=LocalEmbedder(model_path))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        external = []
        requests = []
        try:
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
                page.on("request", lambda request: requests.append(request.post_data_json)
                        if request.method == "POST" and urlsplit(request.url).path == "/api/semantic-search" else None)
                page.goto(origin)
                create_learner(page, "Synthetic A")
                create_subject(page, "Physics", first, "What freezes?")
                create_subject(page, "Biology", second, "What makes sugars?")
                create_learner(page, "Synthetic B")
                create_subject(page, "Astronomy", third, "What orbits?")
                select_learner(page, "Synthetic A")
                select_subject(page, "Physics")

                def search(query, saved, expected):
                    page.locator("#semanticQuery").fill(query)
                    with page.expect_response(lambda r: urlsplit(r.url).path == "/api/semantic-search") as pending:
                        page.locator("#semanticSubmit").click()
                    response = pending.value
                    assert response.status == 200
                    assert requests[-1] == {"query": query, "material": saved}
                    expect(page.locator("#semanticResults")).to_contain_text(expected)
                    expect(page.locator("#semanticSubmit")).to_be_enabled()

                page.locator("#material").fill("Unsaved confidential synthetic draft")
                search("Water freezes at zero degrees Celsius.", first, first)
                select_subject(page, "Biology")
                expect(page.locator("#semanticResults li")).to_have_count(0)
                search(second, second, second)

                # Simulate a response that ignores cancellation and arrives after a scope change.
                page.evaluate("""() => {
                    const originalFetch = window.fetch;
                    window.releaseSemantic = null;
                    window.fetch = (input, options) => input === '/api/semantic-search'
                      ? new Promise(resolve => {
                          window.releaseSemantic = () => resolve(new Response(JSON.stringify({
                            results: [{text: 'STALE SYNTHETIC RESULT', score: 1}]
                          }), {status: 200, headers: {'Content-Type': 'application/json'}}));
                        })
                      : originalFetch(input, options);
                    window.restoreSemantic = () => { window.fetch = originalFetch; };
                }""")
                page.locator("#semanticQuery").fill(second)
                page.locator("#semanticSubmit").click()
                page.wait_for_function("window.releaseSemantic !== null")
                select_learner(page, "Synthetic B")
                select_subject(page, "Astronomy")
                page.evaluate("() => { window.releaseSemantic(); window.restoreSemantic(); }")
                page.evaluate("() => new Promise(resolve => setTimeout(resolve, 0))")
                expect(page.locator("#semanticResults li")).to_have_count(0)
                search(third, third, third)

                server.semantic_embedder = None
                page.locator("#semanticQuery").fill(third)
                with page.expect_response(lambda r: urlsplit(r.url).path == "/api/semantic-search") as pending:
                    page.locator("#semanticSubmit").click()
                assert pending.value.status == 503
                expect(page.locator("#semanticStatus")).to_contain_text("\u672c\u6a5f\u8a9e\u610f\u6a21\u578b\u672a\u555f\u7528")
                expect(page.locator("#semanticResults li")).to_have_count(0)
                expect(page.locator("#semanticSubmit")).to_be_enabled()
                assert not external, external
                print("PASS: saved material, subject/learner isolation, simulated stale response, real 503, zero external requests")
            finally:
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_directory", type=Path)
    run(parser.parse_args().model_directory)
