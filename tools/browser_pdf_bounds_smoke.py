"""Focused browser regression for bounded PDF text and page extraction."""
import base64
import os
from threading import Thread

from browser_smoke import sync_playwright
from local_server import Handler, LocalServer


def make_pdf(count, lines):
    font = 3
    pages = [4 + i * 2 for i in range(count)]
    objects = [
        '<< /Type /Catalog /Pages 2 0 R >>',
        f'<< /Type /Pages /Kids [{" ".join(f"{p} 0 R" for p in pages)}] /Count {count} >>',
        '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    stream = ('BT /F1 9 Tf 12 TL 35 750 Td\n' +
              '\n'.join(f'({"Synthetic bounded extraction text " * 3}) Tj T*' for _ in range(lines)) +
              '\nET\n')
    for page in pages:
        objects.extend([
            f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 {font} 0 R >> >> /Contents {page + 1} 0 R >>',
            f'<< /Length {len(stream)} >>\nstream\n{stream}endstream',
        ])
    output = bytearray(b'%PDF-1.4\n')
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f'{number} 0 obj\n{obj}\nendobj\n'.encode('ascii'))
    start = len(output)
    output.extend(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode())
    for offset in offsets[1:]:
        output.extend(f'{offset:010d} 00000 n \n'.encode())
    output.extend(f'trailer\n<< /Root 1 0 R /Size {len(offsets)} >>\nstartxref\n{start}\n%%EOF\n'.encode())
    return bytes(output)


def main():
    with LocalServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                exe = os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE')
                options = {'executable_path': exe} if exe else {'channel': 'chrome'}
                browser = playwright.chromium.launch(**options, headless=True)
                try:
                    page = browser.new_page()
                    page.goto(f'http://127.0.0.1:{server.server_port}')
                    for count, lines, expected in [(1, 2, None), (101, 1, 'PDF 超過 100 頁上限'), (30, 50, '擷取文字超過十萬字元')]:
                        data = base64.b64encode(make_pdf(count, lines)).decode()
                        result = page.evaluate("""async data => {
                            const {parseMaterialFile} = await import('/src/material-import.js');
                            const file = new File([Uint8Array.from(atob(data), c => c.charCodeAt(0))], 'synthetic.pdf', {type: 'application/pdf'});
                            try {
                                const parsed = await parseMaterialFile(file);
                                return {length: parsed.content.length};
                            } catch (error) {
                                return {error: error.message};
                            }
                        }""", data)
                        if expected:
                            assert expected in result.get('error', ''), (count, lines, result)
                        else:
                            assert result.get('length', 0) > 0, result
                        print(count, lines, result)
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(5)


if __name__ == '__main__':
    main()
