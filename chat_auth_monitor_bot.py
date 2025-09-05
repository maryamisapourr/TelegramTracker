import os
import asyncio
import logging
from datetime import datetime
from typing import Dict, Optional, Any
import hashlib
import json
import re
from dotenv import load_dotenv

from telethon import TelegramClient, events
from telethon.tl.functions.users import GetFullUserRequest
from telethon.errors import SessionPasswordNeededError, FloodWaitError, UserDeactivatedError, PhoneCodeInvalidError, PhoneNumberInvalidError
import aiohttp

# Load environment variables
load_dotenv()

# Set up logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)


class ChatAuthMonitorBot:
    def __init__(self, api_id: int, api_hash: str, bot_token: str):
        self.api_id = api_id
        self.api_hash = api_hash
        self.bot_token = bot_token
        
        # Authentication state
        self.auth_state = {
            'stage': 'none',  # none, waiting_phone, waiting_code, waiting_password, authenticated
            'phone': None,
            'phone_code_hash': None,
            'chat_id': None
        }
        
        # Create clients
        self.user_client = TelegramClient('user_session', api_id, api_hash)
        self.bot_client = TelegramClient('bot_session', api_id, api_hash)
        
        self.monitored_users: Dict[int, Dict[str, Any]] = {}
        self.user_data_cache: Dict[int, Dict[str, Any]] = {}
        self.notification_chat_id: Optional[int] = None
        self.is_authenticated = False
    
    async def start_bot_client(self):
        """Start the bot client for receiving commands and handling authentication"""
        try:
            await self.bot_client.start(bot_token=self.bot_token)
            bot_info = await self.bot_client.get_me()
            logger.info(f"Bot started successfully: @{bot_info.username}")
            
            # Set up event handlers
            @self.bot_client.on(events.NewMessage(pattern='/start'))
            async def start_handler(event):
                self.notification_chat_id = event.chat_id
                self.auth_state['chat_id'] = event.chat_id
                
                await self.check_authentication_status(event)
                
            @self.bot_client.on(events.NewMessage())
            async def message_handler(event):
                # Skip if it's a command we handle elsewhere
                if event.message.text and event.message.text.startswith('/'):
                    return
                    
                # Handle authentication flow
                if self.auth_state['stage'] != 'authenticated':
                    await self.handle_authentication_message(event)
                    return
                    
                # Handle regular monitoring commands if authenticated
                text = event.message.text.strip()
                
                # Handle username input (@username)
                if text.startswith('@'):
                    username = text[1:]  # Remove @
                    self.notification_chat_id = event.chat_id
                    await self.add_user_by_username(username, event)
                    return
                    
                # Handle user ID input
                if text.isdigit():
                    user_id = int(text)
                    self.notification_chat_id = event.chat_id
                    await self.add_user_to_monitor(user_id, event)
                    
            @self.bot_client.on(events.NewMessage(pattern='/list'))
            async def list_handler(event):
                if not self.is_authenticated:
                    await event.respond("❌ Please complete authentication first using /start")
                    return
                    
                if not self.monitored_users:
                    await event.respond("📝 **No users being monitored yet.**")
                    return
                    
                message = "📝 **Currently monitoring:**\n\n"
                for user_id, data in self.monitored_users.items():
                    name = f"{data.get('first_name', 'Unknown')} {data.get('last_name', '') or ''}"
                    username = f"@{data.get('username')}" if data.get('username') else "No username"
                    message += f"• **{user_id}**: {name.strip()} ({username})\n"
                    
                await event.respond(message)
                
            @self.bot_client.on(events.NewMessage(pattern=r'^/remove (\d+)$'))
            async def remove_handler(event):
                if not self.is_authenticated:
                    await event.respond("❌ Please complete authentication first using /start")
                    return
                    
                user_id = int(event.pattern_match.group(1))
                if user_id in self.monitored_users:
                    user_data = self.monitored_users[user_id]
                    del self.monitored_users[user_id]
                    if user_id in self.user_data_cache:
                        del self.user_data_cache[user_id]
                    
                    name = f"{user_data.get('first_name', 'Unknown')} {user_data.get('last_name', '') or ''}"
                    await event.respond(f"✅ **Stopped monitoring user {user_id}** ({name.strip()})")
                else:
                    await event.respond(f"❌ **User {user_id} is not being monitored.**")
                    
            @self.bot_client.on(events.NewMessage(pattern='/auth'))
            async def auth_handler(event):
                """Force restart authentication process"""
                self.auth_state['stage'] = 'none'
                self.is_authenticated = False
                await self.check_authentication_status(event)
                    
            return True
        except Exception as e:
            logger.error(f"Bot client startup failed: {e}")
            return False
    
    async def check_authentication_status(self, event):
        """Check if user client is already authenticated or start auth process"""
        try:
            # Try to connect and check if already authenticated
            await self.user_client.connect()
            if await self.user_client.is_user_authorized():
                me = await self.user_client.get_me()
                self.is_authenticated = True
                self.auth_state['stage'] = 'authenticated'
                logger.info(f"User already authenticated as: {me.first_name}")
                
                await event.respond(
                    f"✅ **Authentication Complete!**\n\n"
                    f"**Logged in as:** {me.first_name} (@{me.username or 'no username'})\n\n"
                    f"🔍 **Ready to monitor users!**\n\n"
                    f"**Commands:**\n"
                    f"• Send user ID (like `7543989349`) to monitor\n"
                    f"• Send username (like `@john_doe`) to monitor\n"
                    f"• `/list` - Show monitored users\n"
                    f"• `/remove 123456` - Stop monitoring user\n"
                    f"• `/auth` - Restart authentication\n\n"
                    f"🎯 **Send a user ID or @username to start monitoring!**"
                )
                return
            else:
                # Need authentication
                await self.start_authentication_flow(event)
        except Exception as e:
            logger.error(f"Error checking auth status: {e}")
            await self.start_authentication_flow(event)
    
    async def start_authentication_flow(self, event):
        """Start the authentication flow by requesting phone number"""
        self.auth_state['stage'] = 'waiting_phone'
        await event.respond(
            "🔐 **Authentication Required**\n\n"
            "To monitor users, I need to authenticate with your Telegram account.\n\n"
            "📱 **Please send your phone number** (with country code)\n"
            "Example: `+1234567890` or `+12345678901`\n\n"
            "⚠️ This is secure and only used for authentication."
        )
    
    async def handle_authentication_message(self, event):
        """Handle messages during authentication flow"""
        text = event.message.text.strip()
        
        if self.auth_state['stage'] == 'waiting_phone':
            await self.handle_phone_input(event, text)
        elif self.auth_state['stage'] == 'waiting_code':
            await self.handle_code_input(event, text)
        elif self.auth_state['stage'] == 'waiting_password':
            await self.handle_password_input(event, text)
    
    async def handle_phone_input(self, event, phone):
        """Handle phone number input"""
        try:
            # Validate phone number format
            if not re.match(r'^\+[1-9]\d{1,14}$', phone):
                await event.respond(
                    "❌ **Invalid phone number format**\n\n"
                    "Please send your phone number with country code.\n"
                    "Example: `+1234567890`"
                )
                return
            
            # Send code request
            await event.respond("📱 **Sending verification code...**")
            
            if not self.user_client.is_connected():
                await self.user_client.connect()
            
            result = await self.user_client.send_code_request(phone)
            
            self.auth_state['phone'] = phone
            self.auth_state['phone_code_hash'] = result.phone_code_hash
            self.auth_state['stage'] = 'waiting_code'
            
            
            await event.respond(
                f"✅ **Verification code sent to {phone}**\n\n"
                f"📨 **Please send the verification code** you received via SMS.\n"
                f"Just send the code numbers (like `12345`)."
            )
            
        except PhoneNumberInvalidError:
            await event.respond(
                "❌ **Invalid phone number**\n\n"
                "Please check the phone number and try again.\n"
                "Make sure to include the country code (like `+1234567890`)."
            )
        except Exception as e:
            logger.error(f"Error sending code: {e}")
            await event.respond(f"❌ **Error sending code:** {str(e)}\n\nPlease try again.")
    
    async def handle_code_input(self, event, code):
        """Handle verification code input"""
        try:
            # Validate code format
            if not re.match(r'^\d{5,6}$', code):
                await event.respond(
                    "❌ **Invalid code format**\n\n"
                    "Please send the 5-6 digit verification code.\n"
                    "Example: `12345`"
                )
                return
            
            await event.respond("🔐 **Verifying code...**")
            
            # Sign in with code
            try:
                me = await self.user_client.sign_in(
                    phone=self.auth_state['phone'],
                    code=code,
                    phone_code_hash=self.auth_state['phone_code_hash']
                )
                
                # Success!
                self.is_authenticated = True
                self.auth_state['stage'] = 'authenticated'
                
                
                await event.respond(
                    f"🎉 **Authentication Successful!**\n\n"
                    f"**Logged in as:** {me.first_name} (@{me.username or 'no username'})\n\n"
                    f"✅ **Ready to monitor users!**\n\n"
                    f"**How to use:**\n"
                    f"• Send any user ID (like `7543989349`) to start monitoring\n"
                    f"• `/list` - Show all monitored users\n"
                    f"• `/remove 123456` - Stop monitoring a user\n\n"
                    f"🎯 **Send a user ID to start monitoring!**"
                )
                
                logger.info(f"User authenticated successfully as: {me.first_name}")
                
            except SessionPasswordNeededError:
                # Two-factor authentication enabled
                self.auth_state['stage'] = 'waiting_password'
                await event.respond(
                    "🔐 **Two-Factor Authentication Detected**\n\n"
                    "Your account has 2FA enabled.\n"
                    "📝 **Please send your 2FA password.**"
                )
                
        except PhoneCodeInvalidError:
            await event.respond(
                "❌ **Invalid verification code**\n\n"
                "Please check the code and try again.\n"
                "Send the 5-6 digit code you received via SMS."
            )
        except Exception as e:
            logger.error(f"Error verifying code: {e}")
            await event.respond(f"❌ **Error verifying code:** {str(e)}\n\nPlease try again.")
    
    async def handle_password_input(self, event, password):
        """Handle 2FA password input"""
        try:
            await event.respond("🔐 **Verifying 2FA password...**")
            
            me = await self.user_client.sign_in(password=password)
            
            # Success!
            self.is_authenticated = True
            self.auth_state['stage'] = 'authenticated'
            
            
            await event.respond(
                f"🎉 **Authentication Successful!**\n\n"
                f"**Logged in as:** {me.first_name} (@{me.username or 'no username'})\n\n"
                f"✅ **Ready to monitor users!**\n\n"
                f"Send any user ID to start monitoring!"
            )
            
            logger.info(f"User authenticated successfully with 2FA as: {me.first_name}")
            
        except Exception as e:
            logger.error(f"Error with 2FA: {e}")
            await event.respond(
                f"❌ **Invalid 2FA password**\n\n"
                f"Please check your password and try again."
            )
    
    async def add_user_by_username(self, username: str, event):
        """Add user to monitoring by username - resolves username to ID first"""
        if not self.is_authenticated:
            await event.respond("❌ Please complete authentication first using /start")
            return
            
        try:
            await event.respond(f"🔍 **Looking up @{username}...**")
            
            # Resolve username to get user entity and ID
            user = await self.user_client.get_entity(username)
            user_id = user.id
            
            await event.respond(f"✅ **Found @{username}** (ID: {user_id})")
            
            # Now monitor using the resolved user ID
            await self.add_user_to_monitor(user_id, event, resolved_user=user)
            
        except Exception as e:
            logger.error(f"Error resolving username {username}: {e}")
            await event.respond(
                f"❌ **Could not find @{username}**\n\n"
                "This could mean:\n"
                "• The username doesn't exist\n"
                "• The username was typed incorrectly\n" 
                "• The user has privacy settings enabled\n\n"
                "Please check the username and try again."
            )
    
    async def add_user_to_monitor(self, user_id: int, event, resolved_user=None):
        """Add a user to monitoring list"""
        if not self.is_authenticated:
            await event.respond("❌ Please complete authentication first using /start")
            return
            
        try:
            # Use resolved user if available, otherwise get user info
            if resolved_user:
                user_data = await self.get_user_info_from_entity(resolved_user)
            else:
                user_data = await self.get_user_info(user_id)
            
            if user_data:
                self.monitored_users[user_id] = user_data
                self.user_data_cache[user_id] = user_data.copy()
                
                await event.respond(
                    f"✅ **Started monitoring user {user_id}**\n\n"
                    f"**Name:** {user_data.get('first_name', 'N/A')} {user_data.get('last_name', '') or ''}\n"
                    f"**Username:** @{user_data.get('username', 'N/A')}\n"
                    f"**Bio:** {user_data.get('bio', 'N/A')}\n"
                    f"**Profile Photo:** {'Yes' if user_data.get('has_photo') else 'No'}\n"
                    f"**Status:** {user_data.get('status', 'Unknown')}\n\n"
                    f"🔄 **Monitoring active!** I'll check for changes every 5 minutes."
                )
            else:
                await event.respond(
                    f"❌ **Could not access user {user_id}**\n\n"
                    "This could mean:\n"
                    "• The user ID doesn't exist\n"
                    "• The user account has been deleted\n"
                    "• Temporary network issues"
                )
        except Exception as e:
            logger.error(f"Error adding user {user_id} to monitor: {e}")
            await event.respond(f"❌ **Error accessing user {user_id}:**\n{str(e)}")
    
    async def get_user_info_from_entity(self, user) -> Optional[Dict[str, Any]]:
        """Get user information from already resolved user entity"""
        try:
            # Get full user info
            full_user = await self.user_client(GetFullUserRequest(user))
            
            # Get user status
            status = "Unknown"
            if hasattr(user, 'status'):
                if hasattr(user.status, '__class__'):
                    status_type = user.status.__class__.__name__
                    if 'Online' in status_type:
                        status = "Online"
                    elif 'Offline' in status_type:
                        status = "Offline"
                    elif 'Recently' in status_type:
                        status = "Recently"
                    else:
                        status = status_type.replace('UserStatus', '')
            
            user_data = {
                'user_id': user.id,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'username': user.username,
                'bio': full_user.full_user.about,
                'has_photo': user.photo is not None,
                'photo_hash': None,
                'photo_id': None,
                'status': status,
                'is_bot': user.bot if hasattr(user, 'bot') else False,
                'is_verified': user.verified if hasattr(user, 'verified') else False
            }
            
            # Get profile photo info if available
            if user.photo:
                user_data['photo_id'] = user.photo.photo_id
                user_data['photo_hash'] = self.get_photo_hash(str(user.photo.photo_id))
            
            return user_data
            
        except Exception as e:
            logger.error(f"Error getting user info from entity: {e}")
            return None
    
    async def get_user_info(self, user_id: int) -> Optional[Dict[str, Any]]:
        """Get comprehensive user information using user client"""
        try:
            # Try multiple methods to get user entity
            user = None
            
            # Method 1: Direct ID lookup (works if cached)
            try:
                user = await self.user_client.get_entity(user_id)
            except Exception:
                pass
            
            # Method 2: Try to resolve through InputPeerUser
            if not user:
                try:
                    from telethon.tl.types import InputPeerUser
                    # This is a workaround - try to get the user through different means
                    user = await self.user_client.get_entity(InputPeerUser(user_id, 0))
                except Exception:
                    pass
            
            # Method 3: Search in dialogs (if user has messaged you)
            if not user:
                try:
                    async for dialog in self.user_client.iter_dialogs():
                        if dialog.entity.id == user_id:
                            user = dialog.entity
                            break
                except Exception:
                    pass
            
            # Method 4: Try username lookup if possible
            if not user:
                try:
                    # Get recent messages to find username references
                    async for message in self.user_client.iter_messages(None, limit=100):
                        if hasattr(message, 'from_id') and message.from_id and message.from_id.user_id == user_id:
                            user = await message.get_sender()
                            break
                except Exception:
                    pass
            
            if not user:
                logger.warning(f"Could not resolve user entity for {user_id}")
                return None
            
            # Get full user info
            full_user = await self.user_client(GetFullUserRequest(user))
            
            # Get user status
            status = "Unknown"
            if hasattr(user, 'status'):
                if hasattr(user.status, '__class__'):
                    status_type = user.status.__class__.__name__
                    if 'Online' in status_type:
                        status = "Online"
                    elif 'Offline' in status_type:
                        status = "Offline"
                    elif 'Recently' in status_type:
                        status = "Recently"
                    else:
                        status = status_type.replace('UserStatus', '')
            
            user_data = {
                'user_id': user.id,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'username': user.username,
                'bio': full_user.full_user.about,
                'has_photo': user.photo is not None,
                'photo_hash': None,
                'photo_id': None,
                'status': status,
                'is_bot': user.bot if hasattr(user, 'bot') else False,
                'is_verified': user.verified if hasattr(user, 'verified') else False
            }
            
            # Get profile photo info if available
            if user.photo:
                user_data['photo_id'] = user.photo.photo_id
                user_data['photo_hash'] = self.get_photo_hash(str(user.photo.photo_id))
            
            return user_data
            
        except UserDeactivatedError:
            logger.info(f"User {user_id} account has been deactivated/deleted")
            return None
        except Exception as e:
            logger.error(f"Error getting user info for {user_id}: {e}")
            return None
    
    def get_photo_hash(self, photo_id: str) -> str:
        """Generate a hash for the photo ID to detect changes"""
        return hashlib.md5(photo_id.encode()).hexdigest()
    
    async def download_and_send_photo(self, user_id: int):
        """Download and send user's profile photo"""
        try:
            user = await self.user_client.get_entity(user_id)
            if user.photo and self.notification_chat_id:
                # Download the profile photo using user client
                photo_path = f"profile_photo_{user_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
                await self.user_client.download_profile_photo(user, file=photo_path)
                
                # Send the photo using bot client
                await self.bot_client.send_file(
                    self.notification_chat_id,
                    photo_path,
                    caption=f"🖼️ **New profile picture for user {user_id}**"
                )
                
                # Clean up the downloaded file
                try:
                    os.remove(photo_path)
                except Exception as cleanup_error:
                    logger.warning(f"Could not remove photo file: {cleanup_error}")
                    
        except Exception as e:
            logger.error(f"Error downloading/sending photo for user {user_id}: {e}")
    
    async def check_for_changes(self):
        """Check all monitored users for changes"""
        if not self.monitored_users or not self.notification_chat_id or not self.is_authenticated:
            return
            
        for user_id in list(self.monitored_users.keys()):
            try:
                current_data = await self.get_user_info(user_id)
                if not current_data:
                    await self.bot_client.send_message(
                        self.notification_chat_id,
                        f"⚠️ **User {user_id} is no longer accessible**\n"
                        "They may have been deleted or become unreachable."
                    )
                    # Remove from monitoring
                    if user_id in self.monitored_users:
                        del self.monitored_users[user_id]
                    if user_id in self.user_data_cache:
                        del self.user_data_cache[user_id]
                    continue
                
                cached_data = self.user_data_cache.get(user_id, {})
                
                changes = []
                
                # Check for name changes
                if current_data.get('first_name') != cached_data.get('first_name'):
                    old_name = cached_data.get('first_name', 'N/A')
                    new_name = current_data.get('first_name', 'N/A')
                    changes.append(f"📝 **First name:** `{old_name}` → `{new_name}`")
                
                if current_data.get('last_name') != cached_data.get('last_name'):
                    old_last = cached_data.get('last_name', 'N/A')
                    new_last = current_data.get('last_name', 'N/A')
                    changes.append(f"📝 **Last name:** `{old_last}` → `{new_last}`")
                
                # Check for username changes
                if current_data.get('username') != cached_data.get('username'):
                    old_username = cached_data.get('username', 'N/A')
                    new_username = current_data.get('username', 'N/A')
                    changes.append(f"👤 **Username:** `@{old_username}` → `@{new_username}`")
                
                # Check for bio changes
                if current_data.get('bio') != cached_data.get('bio'):
                    old_bio = cached_data.get('bio', 'N/A')
                    new_bio = current_data.get('bio', 'N/A')
                    # Truncate long bios for display
                    old_bio_display = (old_bio[:50] + "...") if old_bio and len(old_bio) > 50 else old_bio
                    new_bio_display = (new_bio[:50] + "...") if new_bio and len(new_bio) > 50 else new_bio
                    changes.append(f"ℹ️ **Bio:** `{old_bio_display}` → `{new_bio_display}`")
                
                # Check for status changes
                if current_data.get('status') != cached_data.get('status'):
                    old_status = cached_data.get('status', 'Unknown')
                    new_status = current_data.get('status', 'Unknown')
                    changes.append(f"🔘 **Status:** `{old_status}` → `{new_status}`")
                
                # Check for profile picture changes
                if current_data.get('photo_hash') != cached_data.get('photo_hash'):
                    if current_data.get('has_photo'):
                        if cached_data.get('has_photo'):
                            changes.append("🖼️ **Profile picture changed**")
                        else:
                            changes.append("🖼️ **Profile picture added**")
                        # Download and send the new profile picture
                        await self.download_and_send_photo(user_id)
                    elif cached_data.get('has_photo'):
                        changes.append("🖼️ **Profile picture removed**")
                
                # Send changes if any
                if changes:
                    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    user_info = f"{current_data.get('first_name', 'Unknown')} {current_data.get('last_name', '') or ''}"
                    username_info = f"(@{current_data.get('username')})" if current_data.get('username') else ""
                    
                    message = f"🔔 **Changes detected!**\n"
                    message += f"**User:** {user_info.strip()} {username_info}\n"
                    message += f"**ID:** {user_id}\n"
                    message += f"**Time:** {timestamp}\n\n"
                    message += "\n".join(changes)
                    
                    await self.bot_client.send_message(
                        self.notification_chat_id,
                        message
                    )
                
                # Update cache
                self.user_data_cache[user_id] = current_data.copy()
                
            except FloodWaitError as e:
                logger.warning(f"Rate limited, waiting {e.seconds} seconds")
                await asyncio.sleep(e.seconds)
            except Exception as e:
                logger.error(f"Error checking user {user_id}: {e}")
    
    async def monitoring_loop(self):
        """Main monitoring loop that runs every 5 minutes"""
        while True:
            try:
                if self.is_authenticated:
                    await self.check_for_changes()
                await asyncio.sleep(300)  # 5 minutes
            except Exception as e:
                logger.error(f"Error in monitoring loop: {e}")
                await asyncio.sleep(60)  # Wait 1 minute before retrying
    
    async def run(self):
        """Start the bot and begin monitoring"""
        try:
            # Start bot client
            logger.info("Starting bot client...")
            bot_success = await self.start_bot_client()
            
            if not bot_success:
                logger.error("Failed to start bot client")
                return
            
            logger.info("Bot ready for authentication and monitoring")
            logger.info("Starting monitoring loop...")
            
            # Start monitoring loop
            await self.monitoring_loop()
            
        except KeyboardInterrupt:
            logger.info("Shutting down...")
        except Exception as e:
            logger.error(f"Error in main run loop: {e}")
        finally:
            try:
                await self.user_client.disconnect()
                await self.bot_client.disconnect()
            except:
                pass

async def main():
    """Main function"""
    # Load environment variables
    api_id = os.getenv('TELEGRAM_API_ID')
    api_hash = os.getenv('TELEGRAM_API_HASH')
    bot_token = os.getenv('TELEGRAM_BOT_TOKEN')
    
    # Validate environment variables
    missing_vars = []
    if not api_id:
        missing_vars.append('TELEGRAM_API_ID')
    if not api_hash:
        missing_vars.append('TELEGRAM_API_HASH')
    if not bot_token:
        missing_vars.append('TELEGRAM_BOT_TOKEN')
    
    if missing_vars:
        logger.error(f"Missing required environment variables: {', '.join(missing_vars)}")
        return
    
    # Validate API ID
    try:
        api_id = int(api_id)
    except ValueError:
        logger.error("TELEGRAM_API_ID must be a valid integer")
        return
    
    # Log configuration (without sensitive data)
    logger.info(f"Starting bot with API ID: {api_id}")
    
    try:
        monitor = ChatAuthMonitorBot(api_id, api_hash, bot_token)
        await monitor.run()
    except Exception as e:
        logger.error(f"Failed to start bot: {e}")
        raise

if __name__ == '__main__':
    asyncio.run(main())