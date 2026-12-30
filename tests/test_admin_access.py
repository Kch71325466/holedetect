"""Exercise the local console role boundary without loading cameras or touching production data."""

from functools import partial
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1] / 'app'
sys.path.insert(0, str(APP))
from admin_access import AdminAccess, IDLE_SECONDS, set_password
from pipe_inspection import DEBUG_TEMPLATE_ID, PipeInspection


class PasswordTests(unittest.TestCase):
    def setUp(self):
        self.file = Path(self.enterContext(TemporaryDirectory())) / 'password.json'
        self.admin = AdminAccess(self.file)

    def test_setup_is_local_and_change_requires_the_old_password(self):
        with self.assertRaisesRegex(PermissionError, '尚未设置'):
            self.admin.login('test-only')
        set_password(self.file, 'test-only')
        self.assertNotIn('test-only', self.file.read_text())
        token = self.admin.login('test-only')
        with self.assertRaises(ValueError):
            set_password(self.file, 'different', 'wrong-password')
        set_password(self.file, '新密码-test2', 'test-only')
        self.assertFalse(self.admin.authorized(token))
        with self.assertRaises(PermissionError):
            self.admin.login('test-only')
        self.assertTrue(self.admin.authorized(self.admin.login('新密码-test2')))

    def test_new_password_length_and_whitespace(self):
        for invalid in ('', '   ', 'x' * 11):
            with self.subTest(length=len(invalid)), self.assertRaisesRegex(ValueError, '1 至 10'):
                set_password(self.file, invalid)
        self.assertFalse(self.file.exists())
        set_password(self.file, '7')
        self.assertTrue(self.admin.authorized(self.admin.login('7')))
        with self.assertRaises(ValueError):
            set_password(self.file, 'a' * 11, '7')
        set_password(self.file, 'a' * 10, '7')
        self.assertTrue(self.admin.authorized(self.admin.login('a' * 10)))

    def test_previous_long_password_can_still_be_changed_locally(self):
        with patch('admin_access.MAX_PASSWORD_LENGTH', 128):
            set_password(self.file, 'previous-long-password')
        with self.assertRaisesRegex(ValueError, '原密码不正确'):
            set_password(self.file, 'new', 'wrong')
        set_password(self.file, 'new', 'previous-long-password')
        self.assertTrue(self.admin.authorized(self.admin.login('new')))

    def test_only_interaction_renews_session(self):
        set_password(self.file, 'test-only')
        with patch('admin_access.time') as clock:
            clock.monotonic.return_value = 0
            token = self.admin.login('test-only')
            clock.monotonic.return_value = IDLE_SECONDS - 1
            self.assertTrue(self.admin.authorized(token, active=True))
            clock.monotonic.return_value += 2
            self.assertTrue(self.admin.authorized(token))  # background poll
            clock.monotonic.return_value = 2 * IDLE_SECONDS
            self.assertFalse(self.admin.authorized(token, active=True))


class ConsoleAccessTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.inspection = self.enterContext(PipeInspection(root / 'inspection.json'))
        self.inspection._templates['model-a'] = dict(id='model-a', name='A', pipe_id='sample', holes=[{}])
        self.inspection.check_inference_ready = Mock(return_value='')
        self.camera = Mock(mode='idle')
        self.camera.get_state.return_value = dict(
            mode='idle', sdk_ready=True, sdk_version='test', line0_armed=False, line0_capturing=False, pipe_count=0,
            latest_unwrapped=None, save_pipe_id='', save_phase='idle', output_path=str(root),
            cameras=[dict(status='online', serial='private')], config={'line_rate_hz': 4100}, logs=[],
        )
        spec = importlib.util.spec_from_file_location('test_console', APP / 'server.py')
        console = importlib.util.module_from_spec(spec)
        with patch('hikrobot_camera.HikRobotService', return_value=self.camera), \
                patch('pipe_inspection.PipeInspection', return_value=self.inspection), \
                patch('voice_announcer.VoiceAnnouncer'):
            spec.loader.exec_module(console)
        console.ADMIN = AdminAccess(root / 'password.json')
        set_password(console.ADMIN.path, 'test-only')
        handler = partial(console.CaptureHandler, directory=str(APP))
        console.CaptureHandler.log_message = lambda *args: None
        self.http = self.enterContext(ThreadingHTTPServer(('127.0.0.1', 0), handler))
        threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.http.shutdown)

    def request(self, path, body=None, token='', expected=200):
        conn = HTTPConnection(*self.http.server_address, timeout=5)
        try:
            headers = {'X-Admin-Token': token} if token else {}
            payload = None if body is None else json.dumps(body)
            conn.request('GET' if body is None else 'POST', path, payload, headers)
            response = conn.getresponse()
            self.assertEqual(response.status, expected, path)
            data = response.read()
            if response.getheader('Content-Type', '').startswith('application/json'):
                return json.loads(data)
            return data
        finally:
            conn.close()

    def test_round_preview_is_admin_only_and_returns_binary(self):
        path = '/api/inspection/round-calibration/preview'
        request = dict(scope='current', pipe_id='pipe_1')
        self.request(path, request, expected=401)
        self.camera.get_latest_unwrapped.assert_not_called()
        token = self.request('/api/admin/login', {'password': 'test-only'})['token']
        self.camera.get_latest_unwrapped.return_value = (b'png', {'pipe_id': 'pipe_1'})
        self.assertEqual(self.request(path, request, token), b'png')
        self.request('/api/admin/logout', {}, token)
        self.request(path, request, token, expected=401)

    def test_console_supports_admin_login_and_operator_settings(self):
        self.assertEqual(self.request('/api/health')['console_api'], 2)
        self.request('/api/admin/login', {}, expected=400)
        self.assertIn('tolerances', self.request('/api/inspection')['state'])

    def test_operator_can_select_production_and_control_line(self):
        self.request('/api/inspection/enabled', {'enabled': True}, expected=409)
        self.camera.start_acquisition.assert_not_called()
        for cfg in [{'active_template': DEBUG_TEMPLATE_ID}, {'active_template': ''},
                    {'active_template': 'model-a', 'backend': 'cpu'}, {'tolerances': {}}]:
            self.request('/api/inspection/config', cfg, expected=401)
        saved = self.request('/api/inspection/config', {'active_template': 'model-a'})['state']
        self.assertIn('tolerances', saved)
        self.assertEqual(saved['active_template'], 'model-a')
        self.assertTrue(self.request('/api/inspection/enabled', {'enabled': True})['state']['enabled'])
        self.camera.start_acquisition.assert_called_once()
        self.assertFalse(self.request('/api/inspection/enabled', {'enabled': False})['state']['enabled'])

    def test_operator_limits_are_validated_and_locked_during_production(self):
        path = '/api/inspection/config'
        self.request(path, {'active_template': 'model-a'})
        values = dict(max_rotation_deg=90, max_axial_pct=4, position_pct=1.2, size_pct=30, shape_iou=.61)
        state = self.request(path, {'tolerances': values})['state']
        self.assertEqual(state['tolerances'], values)
        self.assertNotIn('backend', state)
        self.assertNotIn('classified_storage', state)
        self.request(path, {'tolerances': values, 'backend': 'cpu'}, expected=401)
        self.request(path, {'tolerances': {'shape_iou': 61}}, expected=400)
        self.request(path, {'tolerances': {'unknown': 1}}, expected=400)
        self.request('/api/inspection/enabled', {'enabled': True})
        self.request(path, {'tolerances': {'position_pct': 0.1}}, expected=409)
        self.request('/api/inspection/sample-capture/start', {}, expected=409)
        self.assertEqual(self.inspection.state()['tolerances'], values)

    def test_operator_can_capture_cancel_and_record_both_template_sources(self):
        self.camera.start_acquisition.side_effect = lambda: setattr(self.camera, 'mode', 'acquisition')
        started = self.request('/api/inspection/sample-capture/start', {})
        self.assertTrue(started['sample_capture']['active'])
        self.assertNotIn('backend', started['state'])
        self.request('/api/inspection/config', {'tolerances': {'size_pct': 20}}, expected=409)
        stopped = self.request('/api/inspection/sample-capture/stop', {})
        self.assertFalse(stopped['sample_capture']['active'])
        self.camera.stop_acquisition.assert_called_once()
        self.camera.get_latest_unwrapped.return_value = (b'png', {'pipe_id': 'sample-1'})
        with patch.object(self.inspection, '_segment', return_value={'holes': [{}] * 3}):
            saved = self.request('/api/inspection/templates', {'name': 'sample', 'pipe_id': 'sample-1'})['state']
        self.assertNotIn('backend', saved)
        self.assertTrue(any(t['name'] == 'sample' and t['id'] == saved['active_template'] for t in saved['templates']))
        with patch.object(self.inspection, 'record_template_from_history', return_value=self.inspection.state()) as record:
            self.request('/api/inspection/templates', {'name': 'history', 'folder_name': 'sample-2'})
            record.assert_called_once_with('history', self.camera.output_dir.return_value, 'sample-2')
        self.request('/api/inspection/templates/delete', {'template_id': saved['active_template']}, expected=401)

    def test_login_and_logout_protect_settings_and_device_controls(self):
        self.request('/?view=single')
        self.request('/settings.json', expected=404)
        self.request('/inspection_settings.json', expected=404)
        state = self.request('/api/state')['state']
        self.assertNotIn('config', state)
        self.assertEqual(state['cameras'], [{'status': 'online'}])
        for path in ['camera-mapping', 'camera-xml/0', 'preview/0.bmp', 'audio/settings', 'inspection/storage']:
            self.request('/api/' + path, expected=401)
        for path in ['config', 'connect', 'acquisition/start', 'unwrap-size', 'audio/settings',
                     'inspection/storage', 'inspection/history/delete', 'inspection/history/replay',
                     'inspection/history/replay/apply', 'inspection/training-samples',
                     'inspection/templates/delete', 'select-output-dir']:
            self.request('/api/' + path, {}, expected=401)
        self.request('/api/admin/login', {'password': 'wrong-password'}, expected=401)
        token = self.request('/api/admin/login', {'password': 'test-only'})['token']
        self.assertIn('config', self.request('/api/state', token=token)['state'])
        self.assertIn('tolerances', self.request('/api/inspection/config', {'tolerances': {}}, token)['state'])
        self.request('/api/inspection/enabled', {'enabled': True}, token)
        self.request('/api/admin/logout', {}, token)
        self.request('/api/inspection/storage', {}, token, expected=401)
        self.assertTrue(self.inspection.state()['enabled'])  # relocking never stops equipment
        self.assertFalse(self.request('/api/inspection/enabled', {'enabled': False})['state']['enabled'])
