# Basic configurations

user_path = "wp-json/wp/v2/users"

# User Agent for making requests

useragent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# Proxy settings (optional). Will use it if provided, system settings if not.

proxy_url = ""
proxy_username = ""
proxy_password = ""

# Delay between requests (in seconds). Jitter is a random delay between 0 and the value of jitter.
# I recommend using these when making large volumes of requests to avoid being blocked.

delay = 2
jitter = 5

# Retry policy. Determines how many times to retry a request if it fails. Off by default.
# Some WAFs and security settings might block multiple attempts to enumerate users.
# If it fails the first time, it might be advisable not to rety, but turning this on will allow it if so desired.

retry_policy = False
retry_attempts = 3 # How many times to retry the request if it fails.
retry_delay = 1 # How long to wait between retries in seconds.

# Log file size in mb:

log_file_size = 100 
log_retention = 2 # How many days to keep the log file.

# API Settings

api_port = 3001
max_bulk_urls = 100
rate_limit_per_minute = 100
request_timeout = 30 # Timeout for WordPress API requests in seconds

# Database

database_path = "data/wpusers.db"

# Logging

log_dir = "logs"
log_level = "DEBUG"