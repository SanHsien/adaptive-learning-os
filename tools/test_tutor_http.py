"""Loopback tutor API integration with a synthetic provider."""
import http.client
from contextlib import closing
import json
import threading
import unittest
from unittest.mock import patch

from local_server import Handler, LocalServer


class TutorHttpTests(unittest.TestCase):
    def test_consent_and_authorization(self):
        with LocalServer(('127.0.0.1', 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            def post(body, token=server.token, origin=None):
                with closing(http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)) as conn:
                    conn.request('POST', '/api/tutor', json.dumps(body), {
                        'Content-Type': 'application/json',
                        'Origin': origin or f'http://127.0.0.1:{server.server_port}',
                        'X-Local-Token': token,
                    })
                    response = conn.getresponse()
                    return response.status, json.loads(response.read())
            try:
                with patch('tutor_provider.configured_providers', return_value=['openai']), patch(
                    'tutor_provider.request_tutor', return_value='synthetic answer'
                ) as request:
                    self.assertEqual(post({'action': 'providers'}), (200, {'providers': ['openai']}))
                    body = {'provider': 'openai', 'prompt': 'synthetic question', 'consent': True}
                    self.assertEqual(post(body, token='bad')[0], 403)
                    self.assertEqual(post(body, origin='https://example.com')[0], 403)
                    self.assertEqual(post(dict(body, consent=False))[0], 400)
                    self.assertEqual(post(dict(body, provider='google'))[0], 503)
                    request.assert_not_called()
                    self.assertEqual(post(body), (200, {'answer': 'synthetic answer'}))
                    request.assert_called_once_with('openai', 'synthetic question')
            finally:
                server.shutdown()
                thread.join(timeout=5)
