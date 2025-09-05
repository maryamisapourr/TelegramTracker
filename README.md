# Telegram User Tracker Bot

A powerful Telegram bot that monitors user profile changes including name, username, bio, status, and profile picture updates. The bot uses in-memory storage and is ready for deployment on Railway.

## Features

- 🔍 **User Monitoring**: Track changes in Telegram user profiles
- 📱 **Real-time Notifications**: Get instant alerts when monitored users change their profiles
- 🖼️ **Profile Picture Tracking**: Download and send new profile pictures
- 🔐 **Secure Authentication**: Two-factor authentication support
- 💾 **In-Memory Storage**: Uses efficient in-memory storage for fast access
- 🚀 **Railway Ready**: Pre-configured for easy deployment on Railway

## What the Bot Monitors

- **Name Changes**: First name and last name updates
- **Username Changes**: @username modifications
- **Bio Updates**: Profile description changes
- **Status Changes**: Online/Offline status updates
- **Profile Pictures**: New, changed, or removed profile photos

## Prerequisites

Before setting up the bot, you'll need:

1. **Telegram Bot Token**: Create a bot via [@BotFather](https://t.me/botfather)
2. **Telegram API Credentials**: Get from [my.telegram.org](https://my.telegram.org)

## Setup Instructions

### 1. Clone the Repository

```bash
git clone <your-repo-url>
cd TelegramTracker
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Environment Configuration

Create a `.env` file in the root directory:

```env
# Telegram Bot Configuration
TELEGRAM_API_ID=your_api_id_here
TELEGRAM_API_HASH=your_api_hash_here
TELEGRAM_BOT_TOKEN=your_bot_token_here
```

### 4. Get Telegram API Credentials

1. Go to [my.telegram.org](https://my.telegram.org)
2. Log in with your phone number
3. Go to "API development tools"
4. Create a new application
5. Copy the `api_id` and `api_hash`

### 5. Create a Telegram Bot

1. Message [@BotFather](https://t.me/botfather) on Telegram
2. Use `/newbot` command
3. Follow the instructions to create your bot
4. Copy the bot token

## Running the Bot

### Local Development

```bash
python chat_auth_monitor_bot.py
```

### Using Docker (Optional)

```bash
# Build the image
docker build -t telegram-tracker .

# Run the container
docker run --env-file .env telegram-tracker
```

## Bot Commands

- `/start` - Initialize the bot and start authentication
- `/list` - Show all currently monitored users
- `/remove <user_id>` - Stop monitoring a specific user
- `/auth` - Restart the authentication process

## Usage

1. **Start the Bot**: Send `/start` to begin
2. **Authenticate**: Follow the authentication flow with your phone number
3. **Add Users**: Send user IDs or @usernames to start monitoring
4. **Monitor**: The bot will check for changes every 5 minutes
5. **Get Notifications**: Receive alerts when changes are detected

## Railway Deployment

### 1. Prepare for Deployment

Make sure your `.env` file is ready with all required variables.

### 2. Deploy to Railway

1. Connect your GitHub repository to Railway
2. Railway will automatically detect the configuration files
3. Add environment variables in Railway dashboard:
   - `TELEGRAM_API_ID`
   - `TELEGRAM_API_HASH`
   - `TELEGRAM_BOT_TOKEN`

### 3. Deploy

Railway will automatically build and deploy your bot using the provided configuration.

## Project Structure

```
TelegramTracker/
├── chat_auth_monitor_bot.py    # Main bot application
├── requirements.txt            # Python dependencies
├── pyproject.toml             # Project configuration
├── railway.json               # Railway deployment config
├── Procfile                   # Process file for Railway
├── nixpacks.toml             # Nixpacks configuration
├── .env                       # Environment variables (create this)
└── README.md                  # This file
```

## Data Storage

The bot uses in-memory storage:

- **monitored_users**: Dictionary storing users being monitored
- **user_data_cache**: Dictionary caching user data for change detection
- **auth_state**: Dictionary storing authentication state

## Security Features

- Environment variable configuration
- Secure session management
- Two-factor authentication support
- In-memory data storage

## Troubleshooting

### Common Issues

1. **Authentication Failed**: Check your API credentials
2. **Bot Not Responding**: Check if the bot is running and has proper permissions
3. **Memory Usage**: Bot uses in-memory storage, restart to clear data

### Logs

The bot provides detailed logging for debugging:
- Authentication status
- User monitoring activities
- Error messages
- Memory operations

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

## License

This project is open source and available under the MIT License.

## Support

For support and questions:
- Create an issue in the repository
- Check the troubleshooting section
- Review the logs for error details

## Changelog

### Version 1.0.0
- Initial release
- In-memory storage
- Railway deployment support
- Environment variable configuration
- Comprehensive monitoring features
