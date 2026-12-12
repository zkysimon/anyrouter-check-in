import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

import httpx

from utils.notify import NotificationKit, NotificationRejected


class NotificationTests(unittest.TestCase):
	def setUp(self):
		self.settings = patch.dict('os.environ', {
			'EMAIL_USER': 'fixture@example.com',
			'EMAIL_PASS': 'fixture',
			'EMAIL_TO': 'destination@example.com',
			'PUSHPLUS_TOKEN': 'fixture',
			'TELEGRAM_BOT_TOKEN': 'fake-telegram-token',
			'TELEGRAM_CHAT_ID': '123',
		}, clear=True)
		self.settings.start()
		self.addCleanup(self.settings.stop)
		self.kit = NotificationKit()

	def test_email_success_and_refusal(self):
		with patch('smtplib.SMTP_SSL') as smtp:
			server = MagicMock()
			smtp.return_value.__enter__.return_value = server
			server.send_message.return_value = {}
			self.kit.send_email('Test', 'Hello')
			server.send_message.assert_called_once()
			server.send_message.return_value = {'rejected': (550, 'not accepted')}
			with self.assertRaises(NotificationRejected):
				self.kit.send_email('Test', 'Hello')

	def test_provider_error_is_not_success_even_with_http_200(self):
		with self.fake_response(200, {'ok': False}):
			with self.assertRaises(NotificationRejected):
				self.kit.send_telegram('Test', 'Hello')

	def test_pushplus_uses_https_and_checks_provider_code(self):
		with self.fake_response(200, {'code': 200}) as mock:
			self.kit.send_pushplus('Test', 'Hello')
			request = mock.return_value.__enter__.return_value.post.call_args.args[0]
			self.assertEqual(request, 'https://www.pushplus.plus/send')

	def test_http_failure_does_not_leak_request_url_in_logs(self):
		stdout = io.StringIO()
		with self.fake_response(503, {'ok': False}), patch.object(self.kit, 'send_email'), redirect_stdout(stdout):
			self.kit.push_message('Test', 'Hello')
		logs = stdout.getvalue()
		self.assertIn('[Telegram]: Message push failed! Reason: HTTP 503', logs)
		self.assertNotIn('[Telegram]: Message push successful', logs)
		self.assertNotIn('fake-telegram-token', logs)

	def fake_response(self, status, body):
		mock = patch('httpx.Client')
		client = mock.start()
		self.addCleanup(mock.stop)

		def post(url, **kwargs):
			return httpx.Response(status, json=body, request=httpx.Request('POST', url))

		client.return_value.__enter__.return_value.post.side_effect = post
		from contextlib import nullcontext
		return nullcontext(client)
