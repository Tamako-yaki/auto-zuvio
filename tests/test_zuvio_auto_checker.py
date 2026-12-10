"""
Unit tests for ZuvioAutoChecker class
"""

import unittest
from unittest.mock import patch, MagicMock, call
import sys
import os

# Add parent directory to path to import main module
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import (
    ZuvioAutoChecker, UserCredentials, AuthToken, Location, CourseService,
    SessionExpiredError,
)


class TestZuvioAutoChecker(unittest.TestCase):
    """Test cases for ZuvioAutoChecker class"""
    
    def setUp(self):
        """Set up test fixtures"""
        with patch('main.ConfigManager'), \
             patch('main.AuthService'):
            self.checker = ZuvioAutoChecker()
    
    def test_init(self):
        """Test ZuvioAutoChecker initialization"""
        self.assertIsNotNone(self.checker.config_manager)
        self.assertIsNotNone(self.checker.auth_service)
        self.assertIsNone(self.checker.course_service)
        self.assertTrue(self.checker.running)
    
    @patch('main.get_hidden_password', return_value='password123')
    @patch('builtins.input', return_value='test@example.com')
    @patch('builtins.print')
    def test_setup_user_credentials_new_user(self, mock_print, mock_input, mock_password):
        """Test setting up credentials for new user"""
        
        with patch.object(self.checker.config_manager, 'get_user_credentials', return_value=None), \
             patch.object(self.checker.config_manager, 'save_user_credentials') as mock_save:
            
            credentials = self.checker.setup_user_credentials()
            
            self.assertEqual(credentials.account, 'test@example.com')
            self.assertEqual(credentials.password, 'password123')
            mock_save.assert_called_once()
    
    def test_setup_user_credentials_existing_user(self):
        """Test setting up credentials for existing user"""
        existing_credentials = UserCredentials(account='existing@example.com', password='existingpass')
        
        with patch.object(self.checker.config_manager, 'get_user_credentials', return_value=existing_credentials):
            credentials = self.checker.setup_user_credentials()
            
            self.assertEqual(credentials.account, 'existing@example.com')
            self.assertEqual(credentials.password, 'existingpass')
    
    def test_test_login_and_setup_success_first_attempt(self):
        """Test successful login on first attempt"""
        credentials = UserCredentials(account='test@example.com', password='password123')
        auth_token = AuthToken(user_id='12345', access_token='abc123')
        
        with patch.object(self.checker.auth_service, 'login', return_value=auth_token), \
             patch('builtins.print') as mock_print:
            
            result = self.checker.test_login_and_setup(credentials)
            
            self.assertEqual(result, auth_token)
            mock_print.assert_called_with("登入測試成功！")
    
    @patch('main.get_hidden_password', return_value='password123')
    @patch('builtins.input', return_value='y')
    @patch('builtins.print')
    def test_test_login_and_setup_retry_success(self, mock_print, mock_input, mock_password):
        """Test successful login after retry"""
        credentials = UserCredentials(account='test@example.com', password='password123')
        auth_token = AuthToken(user_id='12345', access_token='abc123')
        
        with patch.object(self.checker.auth_service, 'login') as mock_login, \
             patch.object(self.checker.config_manager, 'save_user_credentials'):
            
            # First attempt fails, second succeeds
            mock_login.side_effect = [None, auth_token]
            
            result = self.checker.test_login_and_setup(credentials)
            
            self.assertEqual(result, auth_token)
            self.assertEqual(mock_login.call_count, 2)
    
    @patch('main.get_hidden_password', return_value='password123')
    @patch('builtins.input', return_value='y')
    @patch('builtins.print')
    def test_test_login_and_setup_max_attempts_exceeded(self, mock_print, mock_input, mock_password):
        """Test login failure after max attempts"""
        credentials = UserCredentials(account='test@example.com', password='password123')
        
        with patch.object(self.checker.auth_service, 'login', return_value=None), \
             patch.object(self.checker.config_manager, 'save_user_credentials'):
            
            result = self.checker.test_login_and_setup(credentials)
            
            self.assertIsNone(result)
            mock_print.assert_called_with("已達到最大嘗試次數，登入失敗")
    
    @patch('builtins.input')
    @patch('builtins.print')
    def test_setup_location_new_location(self, mock_print, mock_input):
        """Test setting up new location"""
        mock_input.side_effect = ['120.123', '22.456']
        
        with patch.object(self.checker.config_manager, 'get_location', return_value=None), \
             patch.object(self.checker.config_manager, 'save_location') as mock_save:
            
            location = self.checker.setup_location()
            
            self.assertEqual(location.longitude, '120.123')
            self.assertEqual(location.latitude, '22.456')
            mock_save.assert_called_once()
    
    def test_setup_location_existing_location(self):
        """Test setup with existing location"""
        existing_location = Location(latitude='22.123', longitude='120.456')
        
        with patch.object(self.checker.config_manager, 'get_location', return_value=existing_location):
            location = self.checker.setup_location()
            
            self.assertEqual(location.latitude, '22.123')
            self.assertEqual(location.longitude, '120.456')
    
    @patch('builtins.print')
    def test_display_courses(self, mock_print):
        """Test displaying course list"""
        courses = [
            {'course_name': 'Course 1', 'teacher_name': 'Teacher 1'},
            {'course_name': 'Course 2', 'teacher_name': 'Teacher 2'}
        ]
        
        with patch('main.datetime') as mock_datetime:
            mock_datetime.today.return_value.strftime.return_value = '2024/01/01'
            
            self.checker.display_courses(courses)
            
            # Should print date and course information
            self.assertTrue(mock_print.called)
    
    def test_run_checkin_loop_with_available_course(self):
        """An open rollcall is checked in only after the five-second delay."""
        auth_token = AuthToken(user_id='12345', access_token='abc123')
        location = Location(latitude='22.123', longitude='120.456')
        courses = [{'course_name': 'Test Course', 'course_id': 'course1'}]
        self.checker.course_service = MagicMock(spec=CourseService)
        self.checker.course_service.check_rollcall_availability.return_value = 'rollcall123'
        waited = False

        def wait(seconds):
            nonlocal waited
            if seconds == 5:
                waited = True
            else:
                self.checker.running = False

        def checkin(*args):
            self.assertTrue(waited)
            return True, "簽到成功！"

        self.checker.course_service.perform_checkin.side_effect = checkin
        with patch('builtins.print'), \
             patch('main.random.randint', return_value=1), \
             patch('main.time.sleep', side_effect=wait) as mock_sleep:
            self.checker.run_checkin_loop(auth_token, courses, location)

        self.assertEqual(mock_sleep.call_args_list, [call(5), call(1)])
        self.assertEqual(self.checker.course_service.check_rollcall_availability.call_count, 2)
        self.checker.course_service.perform_checkin.assert_called_once_with(
            auth_token, 'rollcall123', location
        )

    def test_run_checkin_loop_no_available_courses(self):
        """Test check-in loop with no available courses"""
        auth_token = AuthToken(user_id='12345', access_token='abc123')
        location = Location(latitude='22.123', longitude='120.456')
        courses = [{'course_name': 'Test Course', 'course_id': 'course1'}]
        self.checker.course_service = MagicMock(spec=CourseService)
        self.checker.course_service.check_rollcall_availability.return_value = None

        def stop_loop(seconds):
            self.checker.running = False

        with patch('main.random.randint', return_value=1), \
             patch('builtins.print'), \
             patch('main.time.sleep', side_effect=stop_loop) as mock_sleep:
            self.checker.run_checkin_loop(auth_token, courses, location)

        mock_sleep.assert_called_once_with(1)
        self.checker.course_service.perform_checkin.assert_not_called()

    def test_run_checkin_loop_rollcall_closes_or_changes_during_delay(self):
        """A closed or replaced rollcall is skipped, and a later one can succeed."""
        auth_token = AuthToken(user_id='12345', access_token='abc123')
        location = Location(latitude='22.123', longitude='120.456')
        courses = [{'course_name': 'Test Course', 'course_id': 'course1'}]

        for delayed_rollcall_id in (None, 'replacement123'):
            with self.subTest(delayed_rollcall_id=delayed_rollcall_id):
                self.checker.running = True
                service = MagicMock(spec=CourseService)
                self.checker.course_service = service
                service.check_rollcall_availability.return_value = 'rollcall123'
                service.perform_checkin.return_value = (True, "簽到成功！")
                poll_count = 0

                def wait(seconds):
                    nonlocal poll_count
                    if seconds == 5 and poll_count == 0:
                        service.check_rollcall_availability.return_value = delayed_rollcall_id
                    elif seconds == 1:
                        poll_count += 1
                        if poll_count == 1:
                            service.perform_checkin.assert_not_called()
                            service.check_rollcall_availability.return_value = 'later123'
                        else:
                            self.checker.running = False

                with patch('main.random.randint', return_value=1), \
                     patch('builtins.print') as mock_print, \
                     patch('main.time.sleep', side_effect=wait):
                    self.checker.run_checkin_loop(auth_token, courses, location)

                mock_print.assert_any_call("Test Course - 簽到已關閉或變更，略過此次簽到")
                service.perform_checkin.assert_called_once_with(auth_token, 'later123', location)

    def test_run_checkin_loop_failed_checkin_keeps_monitoring(self):
        """A server rejection after the delay does not prevent a later check-in."""
        auth_token = AuthToken(user_id='12345', access_token='abc123')
        location = Location(latitude='22.123', longitude='120.456')
        courses = [{'course_name': 'Test Course', 'course_id': 'course1'}]
        service = MagicMock(spec=CourseService)
        self.checker.course_service = service
        service.check_rollcall_availability.return_value = 'rollcall123'
        service.perform_checkin.side_effect = [(False, "簽到已結束"), (True, "簽到成功！")]

        def wait(seconds):
            if seconds == 1:
                if service.perform_checkin.call_count == 1:
                    service.check_rollcall_availability.return_value = 'later123'
                else:
                    self.checker.running = False

        with patch('main.random.randint', return_value=1), \
             patch('builtins.print') as mock_print, \
             patch('main.time.sleep', side_effect=wait):
            self.checker.run_checkin_loop(auth_token, courses, location)

        mock_print.assert_any_call("Test Course - 簽到已結束")
        self.assertEqual(service.perform_checkin.call_args_list, [
            call(auth_token, 'rollcall123', location),
            call(auth_token, 'later123', location)
        ])

    def test_run_checkin_loop_signs_next_rollcall_of_same_course(self):
        """A course keeps being monitored after a successful check-in.

        This is the regression test for the long-running bug: the first rollcall
        used to blacklist the whole course until the process was restarted.
        """
        auth_token = AuthToken(user_id='12345', access_token='abc123')
        location = Location(latitude='22.123', longitude='120.456')
        courses = [{'course_name': 'Test Course', 'course_id': 'course1'}]
        service = MagicMock(spec=CourseService)
        self.checker.course_service = service

        state = {'rollcall': 'rollcall1'}
        service.check_rollcall_availability.side_effect = lambda course_id: state['rollcall']
        service.perform_checkin.return_value = (True, "簽到成功！")

        polls = {'count': 0}

        def wait(seconds):
            if seconds != 1:
                return
            polls['count'] += 1
            if polls['count'] == 2:
                # Next rollcall of the same course starts later on
                state['rollcall'] = 'rollcall2'
            elif polls['count'] == 3:
                self.checker.running = False

        with patch('main.random.randint', return_value=1), \
             patch('builtins.print'), \
             patch('main.time.sleep', side_effect=wait):
            self.checker.run_checkin_loop(auth_token, courses, location)

        self.assertEqual(service.perform_checkin.call_args_list, [
            call(auth_token, 'rollcall1', location),
            call(auth_token, 'rollcall2', location)
        ])

    def test_run_checkin_loop_does_not_sign_same_rollcall_twice(self):
        """A rollcall that stays open is signed exactly once"""
        auth_token = AuthToken(user_id='12345', access_token='abc123')
        location = Location(latitude='22.123', longitude='120.456')
        courses = [{'course_name': 'Test Course', 'course_id': 'course1'}]
        service = MagicMock(spec=CourseService)
        self.checker.course_service = service
        service.check_rollcall_availability.return_value = 'rollcall1'
        service.perform_checkin.return_value = (True, "簽到成功！")

        polls = {'count': 0}

        def wait(seconds):
            if seconds == 1:
                polls['count'] += 1
                if polls['count'] == 3:
                    self.checker.running = False

        with patch('main.random.randint', return_value=1), \
             patch('builtins.print'), \
             patch('main.time.sleep', side_effect=wait):
            self.checker.run_checkin_loop(auth_token, courses, location)

        service.perform_checkin.assert_called_once_with(auth_token, 'rollcall1', location)

    def test_run_checkin_loop_relogins_when_session_expired(self):
        """An expired session is renewed instead of waiting forever"""
        auth_token = AuthToken(user_id='12345', access_token='abc123')
        location = Location(latitude='22.123', longitude='120.456')
        courses = [{'course_name': 'Test Course', 'course_id': 'course1'}]
        self.checker.credentials = UserCredentials(account='test@example.com', password='password123')
        new_token = AuthToken(user_id='12345', access_token='newtoken')
        service = MagicMock(spec=CourseService)
        self.checker.course_service = service

        calls = {'count': 0}

        def check(course_id):
            calls['count'] += 1
            if calls['count'] == 1:
                raise SessionExpiredError('session expired')
            return 'rollcall1'

        service.check_rollcall_availability.side_effect = check
        service.perform_checkin.return_value = (True, "簽到成功！")

        def wait(seconds):
            if seconds == 1:
                self.checker.running = False

        with patch.object(self.checker.auth_service, 'login', return_value=new_token) as mock_login, \
             patch('main.random.randint', return_value=1), \
             patch('builtins.print'), \
             patch('main.time.sleep', side_effect=wait):
            self.checker.run_checkin_loop(auth_token, courses, location)

        mock_login.assert_called_once_with(self.checker.credentials)
        service.perform_checkin.assert_called_once_with(new_token, 'rollcall1', location)

    def test_run_checkin_loop_gives_up_on_failing_rollcall_but_signs_next(self):
        """A rejected rollcall is retried a few times, then the next one signs"""
        auth_token = AuthToken(user_id='12345', access_token='abc123')
        location = Location(latitude='22.123', longitude='120.456')
        courses = [{'course_name': 'Test Course', 'course_id': 'course1'}]
        self.checker.max_checkin_attempts = 2
        service = MagicMock(spec=CourseService)
        self.checker.course_service = service
        state = {'rollcall': 'rollcall1'}
        service.check_rollcall_availability.side_effect = lambda course_id: state['rollcall']
        service.perform_checkin.side_effect = lambda token, rollcall_id, loc: (
            rollcall_id == 'rollcall2', "簽到成功！" if rollcall_id == 'rollcall2' else "簽到已結束"
        )

        polls = {'count': 0}

        def wait(seconds):
            if seconds != 1:
                return
            polls['count'] += 1
            if polls['count'] == 3:
                state['rollcall'] = 'rollcall2'
            elif polls['count'] == 4:
                self.checker.running = False

        with patch('main.random.randint', return_value=1), \
             patch('builtins.print'), \
             patch('main.time.sleep', side_effect=wait):
            self.checker.run_checkin_loop(auth_token, courses, location)

        rollcall_ids = [c.args[1] for c in service.perform_checkin.call_args_list]
        self.assertEqual(rollcall_ids, ['rollcall1', 'rollcall1', 'rollcall2'])

    def test_refresh_session_if_due_relogins(self):
        """The session is renewed periodically during a long run"""
        self.checker.credentials = UserCredentials(account='test@example.com', password='password123')
        self.checker.session_refresh_seconds = 60
        self.checker.last_session_refresh = 1000.0
        new_token = AuthToken(user_id='12345', access_token='newtoken')

        with patch.object(self.checker.auth_service, 'login', return_value=new_token) as mock_login, \
             patch('main.time.time', return_value=1061.0):
            self.checker.refresh_session_if_due()

        mock_login.assert_called_once()
        self.assertEqual(self.checker.auth_token, new_token)

    def test_refresh_session_if_due_skips_when_not_due(self):
        """No needless login while the session is still fresh"""
        self.checker.credentials = UserCredentials(account='test@example.com', password='password123')
        self.checker.session_refresh_seconds = 60
        self.checker.last_session_refresh = 1000.0

        with patch.object(self.checker.auth_service, 'login') as mock_login, \
             patch('main.time.time', return_value=1030.0):
            self.checker.refresh_session_if_due()

        mock_login.assert_not_called()

    def test_refresh_courses_if_due_updates_course_list(self):
        """The course list is refreshed, so new courses are monitored too"""
        auth_token = AuthToken(user_id='12345', access_token='abc123')
        self.checker.auth_token = auth_token
        self.checker.courses = [{'course_name': 'Old Course', 'course_id': 'course1'}]
        self.checker.course_refresh_seconds = 60
        self.checker.last_course_refresh = 1000.0
        self.checker.course_service = MagicMock(spec=CourseService)
        self.checker.course_service.get_courses.return_value = [
            {'course_name': 'New Course', 'course_id': 'course2'}
        ]

        with patch('main.time.time', return_value=1061.0):
            self.checker.refresh_courses_if_due()

        self.checker.course_service.get_courses.assert_called_once_with(auth_token)
        self.assertEqual(self.checker.courses, [{'course_name': 'New Course', 'course_id': 'course2'}])

    def test_apply_monitor_settings(self):
        """Monitor settings come from config.ini when available"""
        self.checker.config_manager = MagicMock()
        self.checker.config_manager.get_monitor_settings.return_value = {
            'session_refresh_minutes': 10,
            'course_refresh_minutes': 30,
            'max_checkin_attempts': 5,
        }

        self.checker.apply_monitor_settings()

        self.assertEqual(self.checker.session_refresh_seconds, 600)
        self.assertEqual(self.checker.course_refresh_seconds, 1800)
        self.assertEqual(self.checker.max_checkin_attempts, 5)




    def test_relogin_is_rate_limited_after_success(self):
        """A successful login does not allow another login on the next poll"""
        self.checker.credentials = UserCredentials(account='test@example.com', password='password123')
        new_token = AuthToken(user_id='12345', access_token='newtoken')

        with patch.object(self.checker.auth_service, 'login', return_value=new_token) as mock_login, \
             patch('main.time.time', return_value=1000.0):
            self.assertTrue(self.checker.relogin())
            self.assertFalse(self.checker.relogin())

        mock_login.assert_called_once()

    def test_relogin_backoff_escalates_when_session_keeps_expiring(self):
        """Repeated session expiry after a login slows down login attempts"""
        self.checker.credentials = UserCredentials(account='test@example.com', password='password123')
        self.checker.course_service = MagicMock(spec=CourseService)
        self.checker.course_service.check_rollcall_availability.side_effect = SessionExpiredError('expired')
        new_token = AuthToken(user_id='12345', access_token='newtoken')

        with patch.object(self.checker.auth_service, 'login', return_value=new_token), \
             patch('main.time.time', return_value=1000.0):
            # First poll: one login, then the page still asks for a login
            self.assertIsNone(self.checker.safe_check_rollcall('course1'))
            attempts_after_first = self.checker.auth_service.login.call_count
            self.assertEqual(attempts_after_first, 1)
            self.assertEqual(self.checker.relogin_backoff, 60)

            # Next polls are inside the cooldown, so no login at all
            for _ in range(5):
                self.assertIsNone(self.checker.safe_check_rollcall('course1'))
            self.assertEqual(self.checker.auth_service.login.call_count, 1)

            # Once the cooldown expires a login is tried again, with a longer backoff
            with patch('main.time.time', return_value=1061.0):
                self.assertIsNone(self.checker.safe_check_rollcall('course1'))
            self.assertEqual(self.checker.auth_service.login.call_count, 2)
            self.assertEqual(self.checker.relogin_backoff, 120)

    def test_note_session_healthy_resets_backoff(self):
        """A working session clears the login cooldown again"""
        self.checker.relogin_backoff = 480
        self.checker.next_relogin_at = 9999.0

        self.checker.note_session_healthy()

        self.assertEqual(self.checker.relogin_backoff, self.checker.RELOGIN_BACKOFF_INITIAL)
        self.assertEqual(self.checker.next_relogin_at, 0.0)

    def test_safe_check_rollcall_returns_none_on_expired_without_credentials(self):
        """Without stored credentials an expired session is reported, not retried"""
        self.checker.credentials = None
        self.checker.course_service = MagicMock(spec=CourseService)
        self.checker.course_service.check_rollcall_availability.side_effect = SessionExpiredError('expired')

        self.assertIsNone(self.checker.safe_check_rollcall('course1'))
        self.assertIsNone(self.checker.auth_token)




    def test_refresh_session_if_due_advances_while_cooling_down(self):
        """A blocked relogin does not make the periodic refresh retry every poll"""
        self.checker.credentials = UserCredentials(account='test@example.com', password='password123')
        self.checker.session_refresh_seconds = 60
        self.checker.last_session_refresh = 1000.0
        self.checker.next_relogin_at = 5000.0

        with patch.object(self.checker.auth_service, 'login') as mock_login, \
             patch('main.time.time', return_value=1061.0):
            self.checker.refresh_session_if_due()

        mock_login.assert_not_called()
        self.assertEqual(self.checker.last_session_refresh, 1061.0)


if __name__ == '__main__':
    unittest.main()
