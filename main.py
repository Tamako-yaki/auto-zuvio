"""
Zuvio 自動簽到系統
"""

import random
import json
import time
import os
import logging
import re
import getpass
from datetime import datetime
from typing import Optional, Dict, List, Tuple
from dataclasses import dataclass

import requests
from bs4 import BeautifulSoup
import configparser
from secure_input import get_hidden_password, set_file_permissions


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('zuvio.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# HTML markers Zuvio returns when the session is no longer valid.
LOGIN_PAGE_MARKERS = (
    b'submitLogin',
    b'name="password"',
    b'id="password"',
    b'irs.zuvio.com.tw/irs/login',
)


class SessionExpiredError(Exception):
    """Raised when Zuvio answers with a login page instead of the requested data."""


@dataclass
class UserCredentials:
    """User credentials data class"""
    account: str
    password: str
    
    @property
    def email(self) -> str:
        """Get complete email address"""
        if '@' not in self.account:
            email = f"{self.account}@nkust.edu.tw"
            logger.info(f"Auto-appended default domain: {email}")
            return email
        logger.info(f"使用完整 mail：{self.account}")
        return self.account


@dataclass
class Location:
    """Location information data class"""
    latitude: str
    longitude: str


@dataclass
class AuthToken:
    """Authentication token data class"""
    user_id: str
    access_token: str


class ConfigManager:
    """Configuration management class"""
    
    def __init__(self, config_file: str = "config.ini"):
        self.config_file = config_file
        self.config = configparser.ConfigParser()
        self.load_config()
    
    def load_config(self) -> None:
        """Load configuration file"""
        if os.path.exists(self.config_file):
            self.config.read(self.config_file, encoding='utf-8')
    
    def save_config(self) -> None:
        """Save configuration file with restricted permissions"""
        with open(self.config_file, 'w', encoding='utf-8') as f:
            self.config.write(f)
        # Set restricted permissions (owner read/write only)
        set_file_permissions(self.config_file)
    
    def get_user_credentials(self) -> Optional[UserCredentials]:
        """Get user credentials"""
        if 'user' not in self.config.sections():
            return None
        
        user_section = self.config['user']
        return UserCredentials(
            account=user_section.get('account', ''),
            password=user_section.get('password', '')
        )
    
    def save_user_credentials(self, credentials: UserCredentials) -> None:
        """Save user credentials"""
        if 'user' not in self.config.sections():
            self.config.add_section('user')
        
        self.config['user']['account'] = credentials.account
        self.config['user']['password'] = credentials.password
        self.save_config()
    
    def get_monitor_settings(self) -> Dict[str, int]:
        """Get long-running monitor settings, falling back to safe defaults"""
        defaults = {
            'session_refresh_minutes': 20,
            'course_refresh_minutes': 60,
            'max_checkin_attempts': 3,
        }

        if 'monitor' not in self.config.sections():
            return defaults

        section = self.config['monitor']
        settings: Dict[str, int] = {}

        for key, default in defaults.items():
            try:
                value = int(section.get(key, str(default)))
            except (TypeError, ValueError):
                logger.warning(f"設定值無效，使用預設值 {key}={default}")
                value = default

            if value <= 0:
                logger.warning(f"設定值必須大於 0，使用預設值 {key}={default}")
                value = default

            settings[key] = value

        return settings

    def get_location(self) -> Optional[Location]:
        """Get location information"""
        if 'location' not in self.config.sections():
            return None
        
        location_section = self.config['location']
        return Location(
            latitude=location_section.get('lat', ''),
            longitude=location_section.get('lng', '')
        )
    
    def save_location(self, location: Location) -> None:
        """Save location information"""
        if 'location' not in self.config.sections():
            self.config.add_section('location')
        
        self.config['location']['lat'] = location.latitude
        self.config['location']['lng'] = location.longitude
        self.save_config()


class AuthService:
    """Authentication service class"""
    
    def __init__(self):
        self.session = requests.Session()
        self.login_url = "https://irs.zuvio.com.tw/irs/submitLogin"
    
    def login(self, credentials: UserCredentials) -> Optional[AuthToken]:
        """Perform login"""
        try:
            data = {
                'email': credentials.email,
                'password': credentials.password,
                'current_language': "zh-TW"
            }
            
            logger.info("嘗試登入...")
            response = self.session.post(self.login_url, data=data)
            response.raise_for_status()
            
            return self._extract_tokens(response.content)
            
        except requests.RequestException as e:
            logger.error(f"登入請求失敗: {e}")
            return None
        except Exception as e:
            logger.error(f"登入過程中發生錯誤: {e}")
            return None
    
    def _extract_tokens(self, html_content: bytes) -> Optional[AuthToken]:
        """Extract authentication tokens from HTML response"""
        try:
            soup = BeautifulSoup(html_content, 'html.parser')
            scripts = soup.find_all("script", string=re.compile('var accessToken = "(.*?)";'))
            
            if not scripts:
                logger.error("無法找到認證Token")
                return None
            
            script_content = str(scripts[0])
            user_id = script_content.split('var user_id = ')[1].split(";")[0].strip('"')
            access_token = script_content.split('var accessToken = "')[1].split("\";")[0]
            
            logger.info("成功取得認證Token")
            return AuthToken(user_id=user_id, access_token=access_token)
            
        except Exception as e:
            logger.error(f"提取認證Token失敗: {e}")
            return None


class CourseService:
    """Course management service class"""
    
    def __init__(self, session: requests.Session):
        self.session = session
        self.signed_courses: set = set()
    
    def get_courses(self, auth_token: AuthToken) -> Optional[List[Dict]]:
        """Get course list"""
        try:
            url = f"https://irs.zuvio.com.tw/course/listStudentCurrentCourses?user_id={auth_token.user_id}&accessToken={auth_token.access_token}"
            
            response = self.session.get(url)
            response.raise_for_status()
            
            course_data = response.json()
            
            if not course_data.get('status'):
                logger.error("取得課程資料失敗")
                return None
            
            # Filter out Zuvio official activities
            valid_courses = [
                course for course in course_data.get('courses', [])
                if "Zuvio" not in course.get('teacher_name', '')
            ]
            
            logger.info(f"成功取得 {len(valid_courses)} 門課程")
            return valid_courses
            
        except requests.RequestException as e:
            logger.error(f"取得課程資料請求失敗: {e}")
            return None
        except json.JSONDecodeError as e:
            logger.error(f"解析課程資料失敗: {e}")
            return None
    
    def _looks_logged_out(self, content: bytes, final_url: str = '') -> bool:
        """Check whether Zuvio answered with a login page instead of the rollcall page"""
        if 'login' in str(final_url).lower():
            return True
        return any(marker in content for marker in LOGIN_PAGE_MARKERS)

    def check_rollcall_availability(self, course_id: str) -> Optional[str]:
        """Get the open rollcall id for a course

        Returns None when no rollcall is currently open. Raises
        SessionExpiredError when Zuvio requires a fresh login, so the caller can
        renew the session instead of silently waiting forever.
        """
        try:
            url = f"https://irs.zuvio.com.tw/student5/irs/rollcall/{course_id}"

            response = self.session.get(url)
        except requests.RequestException as e:
            logger.error(f"檢查簽到可用性請求失敗 (課程ID: {course_id}): {e}")
            return None
        except Exception as e:
            logger.error(f"檢查簽到可用性失敗 (課程ID: {course_id}): {e}")
            return None

        if response.status_code in (401, 403):
            raise SessionExpiredError(f"HTTP {response.status_code}")

        try:
            response.raise_for_status()

            content = response.content

            if self._looks_logged_out(content, getattr(response, 'url', '') or ''):
                raise SessionExpiredError("簽到頁面被導向登入頁")

            soup = BeautifulSoup(content, 'html.parser')
            scripts = soup.find_all("script", string=re.compile("var rollcall_id = '(.*?)';"))

            if not scripts:
                return None

            script_content = str(scripts[0])
            rollcall_id = script_content.split("var rollcall_id = '")[1].split("';")[0]

            return rollcall_id if rollcall_id else None

        except SessionExpiredError:
            raise
        except Exception as e:
            logger.error(f"檢查簽到可用性失敗 (課程ID: {course_id}): {e}")
            return None
    
    def perform_checkin(self, auth_token: AuthToken, rollcall_id: str, location: Location) -> Tuple[bool, str]:
        """Perform check-in"""
        try:
            url = "https://irs.zuvio.com.tw/app_v2/makeRollcall"
            
            data = {
                'user_id': auth_token.user_id,
                'accessToken': auth_token.access_token,
                'rollcall_id': rollcall_id,
                'device': 'WEB',
                'lat': location.latitude,
                'lng': location.longitude
            }
            
            response = self.session.post(url, data=data)
            response.raise_for_status()
            
            result = response.json()
            
            if result.get('status'):
                logger.info(f"簽到成功 (Rollcall ID: {rollcall_id})")
                return True, "簽到成功！"
            else:
                error_msg = result.get('msg', '未知錯誤')
                logger.warning(f"簽到失敗: {error_msg}")
                return False, f"簽到失敗：{error_msg}"
                
        except requests.RequestException as e:
            logger.error(f"簽到請求失敗: {e}")
            return False, f"簽到請求失敗：{e}"
        except json.JSONDecodeError as e:
            logger.error(f"解析簽到回應失敗: {e}")
            return False, f"解析簽到回應失敗：{e}"


class ZuvioAutoChecker:
    """Zuvio auto check-in main class"""
    
    def __init__(self):
        self.config_manager = ConfigManager()
        self.auth_service = AuthService()
        self.course_service = None
        self.running = True

        # Runtime state needed to keep a single process working across many rollcalls
        self.credentials: Optional[UserCredentials] = None
        self.auth_token: Optional[AuthToken] = None
        self.location: Optional[Location] = None
        self.courses: List[Dict] = []
        # course_id -> rollcall_id already checked in, so the same rollcall is
        # never signed twice while a later rollcall is still picked up
        self.handled_rollcalls: Dict[str, str] = {}
        # (course_id, rollcall_id) -> failed attempts
        self.failed_attempts: Dict[Tuple[str, str], int] = {}

        self.max_checkin_attempts = 3
        self.session_refresh_seconds = 20 * 60
        self.course_refresh_seconds = 60 * 60
        self.last_session_refresh = 0.0
        self.last_course_refresh = 0.0

        # Cooldown between login attempts, so a rejected login never turns into a
        # burst of requests against Zuvio
        self.relogin_backoff = self.RELOGIN_BACKOFF_INITIAL
        self.next_relogin_at = 0.0

    RELOGIN_BACKOFF_INITIAL = 30
    RELOGIN_BACKOFF_MAX = 900

    def apply_monitor_settings(self) -> None:
        """Apply monitor settings from config.ini"""
        try:
            settings = self.config_manager.get_monitor_settings()
            self.session_refresh_seconds = int(settings['session_refresh_minutes']) * 60
            self.course_refresh_seconds = int(settings['course_refresh_minutes']) * 60
            self.max_checkin_attempts = int(settings['max_checkin_attempts'])
        except (AttributeError, KeyError, TypeError, ValueError) as e:
            logger.warning(f"讀取監控設定失敗，使用預設值: {e}")

    def relogin(self) -> bool:
        """Log in again so a long-running process keeps a valid session"""
        if not self.credentials:
            logger.error("缺少帳號密碼，無法重新登入")
            return False

        now = time.time()
        if now < self.next_relogin_at:
            # Logged at debug level: this runs on every poll while cooling down
            logger.debug(f"重新登入冷卻中，{int(self.next_relogin_at - now) + 1} 秒後再試")
            return False

        logger.info("重新登入以更新認證資訊...")
        auth_token = self.auth_service.login(self.credentials)
        self.last_session_refresh = time.time()

        if not auth_token:
            self.increase_relogin_backoff()
            logger.error(f"重新登入失敗，{self.relogin_backoff} 秒後再試")
            return False

        self.auth_token = auth_token
        # Even a successful login is rate limited: if the session is still asked
        # for right afterwards, retrying on every poll would flood the login page
        self.next_relogin_at = time.time() + self.relogin_backoff
        # Force a course list refresh with the new token
        self.last_course_refresh = 0.0
        logger.info("重新登入成功，繼續監控簽到")
        return True

    def note_session_healthy(self) -> None:
        """Reset the login cooldown after a successful Zuvio page read"""
        self.relogin_backoff = self.RELOGIN_BACKOFF_INITIAL
        self.next_relogin_at = 0.0

    def increase_relogin_backoff(self) -> None:
        """Slow down login retries while Zuvio keeps rejecting the session"""
        self.relogin_backoff = min(self.relogin_backoff * 2, self.RELOGIN_BACKOFF_MAX)
        self.next_relogin_at = time.time() + self.relogin_backoff

    def refresh_session_if_due(self) -> None:
        """Periodically renew the login session"""
        if self.session_refresh_seconds <= 0:
            return
        if time.time() - self.last_session_refresh < self.session_refresh_seconds:
            return

        logger.info("定期更新登入狀態，避免長時間執行後認證失效")
        # Mark as done first: relogin may refuse while cooling down, and this must
        # not turn into a retry on every poll
        self.last_session_refresh = time.time()
        self.relogin()

    def refresh_courses_if_due(self) -> None:
        """Periodically refresh the course list"""
        if self.course_refresh_seconds <= 0:
            return
        if time.time() - self.last_course_refresh < self.course_refresh_seconds:
            return

        self.last_course_refresh = time.time()
        logger.info("定期更新課程清單...")

        courses = self.course_service.get_courses(self.auth_token)
        if not courses:
            logger.warning("無法更新課程清單，嘗試重新登入")
            if self.relogin():
                courses = self.course_service.get_courses(self.auth_token)

        if courses:
            self.courses = courses
            logger.info(f"課程清單已更新，共 {len(courses)} 門課程")

    def safe_check_rollcall(self, course_id: str) -> Optional[str]:
        """Read rollcall state, renewing the session once when it has expired"""
        try:
            rollcall_id = self.course_service.check_rollcall_availability(course_id)
        except SessionExpiredError:
            logger.warning("登入狀態已失效，嘗試重新登入")
            if not self.relogin():
                return None

            try:
                rollcall_id = self.course_service.check_rollcall_availability(course_id)
            except SessionExpiredError as e:
                # A fresh login did not help: slow down instead of hammering Zuvio
                self.increase_relogin_backoff()
                logger.error(f"重新登入後仍無法讀取簽到頁面 (課程ID: {course_id}): {e}")
                return None
            except requests.RequestException as e:
                logger.error(f"重新登入後仍無法讀取簽到頁面 (課程ID: {course_id}): {e}")
                return None
        except requests.RequestException as e:
            logger.error(f"檢查簽到可用性時發生網路錯誤 (課程ID: {course_id}): {e}")
            return None

        self.note_session_healthy()
        return rollcall_id
    
    def setup_user_credentials(self) -> UserCredentials:
        """Setup user credentials"""
        credentials = self.config_manager.get_user_credentials()
        
        if not credentials:
            print("首次使用，請設定您的帳號資訊")
            account = input("請輸入完整帳號：")
            password = get_hidden_password("請輸入密碼：")
            
            credentials = UserCredentials(account=account, password=password)
            self.config_manager.save_user_credentials(credentials)
        
        return credentials
    
    def test_login_and_setup(self, credentials: UserCredentials) -> Optional[AuthToken]:
        """Test login and handle login failure cases"""
        max_attempts = 3
        attempt = 0
        
        while attempt < max_attempts:
            print(f"\n正在測試登入... (嘗試 {attempt + 1}/{max_attempts})")
            
            auth_token = self.auth_service.login(credentials)
            
            if auth_token:
                print("登入測試成功！")
                return auth_token
            else:
                attempt += 1
                print(f"登入測試失敗！(嘗試 {attempt}/{max_attempts})")
                
                if attempt < max_attempts:
                    print("\n請檢查您的帳號密碼是否正確")
                    retry = input("是否要重新輸入帳號密碼？(y/n): ").lower().strip()
                    
                    if retry == 'y' or retry == 'yes':
                        print("\n請重新輸入帳號資訊")
                        account = input("請輸入完整帳號：")
                        password = get_hidden_password("請輸入密碼：")
                        
                        credentials = UserCredentials(account=account, password=password)
                        self.config_manager.save_user_credentials(credentials)
                    else:
                        print("取消登入測試")
                        return None
                else:
                    print("已達到最大嘗試次數，登入失敗")
                    return None
        
        return None
    
    def setup_location(self) -> Location:
        """Setup location information"""
        location = self.config_manager.get_location()
        
        if not location:
            print("\n登入成功！現在請設定您的位置資訊")
            print("預設位置為楠梓校區大仁樓")
            
            lng = input('請輸入經度（直接按 Enter 使用預設值 120.31566086504968）：')
            lat = input('請輸入緯度（直接按 Enter 使用預設值 22.725946571118374）：')
            
            location = Location(
                longitude=lng or "120.31566086504968",
                latitude=lat or "22.725946571118374"
            )
            
            self.config_manager.save_location(location)
            print("位置資訊已儲存")
        
        return location
    
    def display_courses(self, courses: List[Dict]) -> None:
        """Display course list"""
        print(f"今天是 {datetime.today().strftime('%Y/%m/%d')}")
        print("這學期有修的課為：")
        
        for course in courses:
            print(f"{course['course_name']} - {course['teacher_name']}")
    
    def run_checkin_loop(self, auth_token: AuthToken, courses: List[Dict], location: Location) -> None:
        """Execute check-in loop

        The loop is designed to stay alive for days: a checked rollcall is only
        remembered by its rollcall id, so the next rollcall of the same course
        is still signed, and the login session is renewed automatically.
        """
        self.auth_token = auth_token
        self.location = location
        self.courses = list(courses)
        self.handled_rollcalls = {}
        self.failed_attempts = {}
        self.last_session_refresh = time.time()
        self.last_course_refresh = time.time()

        while self.running:
            self.refresh_session_if_due()
            self.refresh_courses_if_due()

            has_course_available = False

            for course in self.courses:
                if not self.running:
                    break

                course_id = course['course_id']
                rollcall_id = self.safe_check_rollcall(course_id)

                if rollcall_id is None:
                    # No rollcall open (or a transient error); keep polling.
                    continue

                if self.handled_rollcalls.get(course_id) == rollcall_id:
                    # This exact rollcall was already handled; wait for the next one.
                    has_course_available = True
                    continue

                has_course_available = True

                attempt_key = (course_id, rollcall_id)
                attempts = self.failed_attempts.get(attempt_key, 0)
                if attempts >= self.max_checkin_attempts:
                    # Give up on this rollcall only, a later rollcall is still handled.
                    continue

                logger.info(f"偵測到簽到 (課程ID: {course_id})，等待 5 秒後確認")
                time.sleep(5)

                # Confirm the same rollcall is still open before checking in.
                current_rollcall_id = self.safe_check_rollcall(course_id)
                if current_rollcall_id != rollcall_id:
                    print(f"{course['course_name']} - 簽到已關閉或變更，略過此次簽到")
                    continue

                success, message = self.course_service.perform_checkin(
                    self.auth_token, rollcall_id, self.location
                )

                print(f"{course['course_name']} - {message}")

                if success:
                    self.handled_rollcalls[course_id] = rollcall_id
                    self.failed_attempts.pop(attempt_key, None)
                else:
                    self.failed_attempts[attempt_key] = attempts + 1

            if not has_course_available:
                current_time = datetime.now().strftime('%H:%M:%S')
                print(f"{current_time} 尚未有課程開放簽到", end='\r')

            # Random wait 1-5 seconds
            time.sleep(random.randint(1, 5))
    
    def run(self) -> None:
        """Execute main program"""
        try:
            logger.info("啟動 Zuvio 自動簽到系統")

            # Load long-running monitor settings (session/course refresh intervals)
            self.apply_monitor_settings()

            # Setup user credentials
            credentials = self.setup_user_credentials()
            self.credentials = credentials
            
            # Test login first, then proceed with subsequent setup after confirmation
            auth_token = self.test_login_and_setup(credentials)
            if not auth_token:
                print("登入測試失敗，程式結束")
                return
            self.auth_token = auth_token
            
            # After successful login, setup location information
            location = self.setup_location()
            self.location = location
            
            # Initialize course service
            self.course_service = CourseService(self.auth_service.session)
            
            # Get course list
            courses = self.course_service.get_courses(auth_token)
            if not courses:
                print("無法取得課程資料")
                return
            self.courses = courses
            
            # Display course list
            self.display_courses(courses)
            
            # Start check-in loop
            print("\n開始監控簽到...")
            self.run_checkin_loop(auth_token, courses, location)
            
        except KeyboardInterrupt:
            logger.info("使用者中斷程式")
            print("\n程式已停止")
        except Exception as e:
            logger.error(f"程式執行過程中發生未預期的錯誤: {e}")
            print(f"程式執行失敗：{e}")


def main():
    """Main function"""
    try:
        app = ZuvioAutoChecker()
        app.run()
    except KeyboardInterrupt:
        print("\n程式已停止")
    except Exception as e:
        print(f"程式執行失敗：{e}")


if __name__ == '__main__':
    main()
