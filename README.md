# WordPress User Enumerator API

A FastAPI-based application for enumerating WordPress users via the REST API for recon/OSINT purposes. The app supports single and bulk queries with SQLite-based job management, rate limiting, and comprehensive logging.

Users can query WordPress user information from a single site or in bulk. Bulk queries can be made by passing a list of domains or URLs either in JSON format or by uploading a file with a list of domains/URLs, one per line.

Bulk queries are limited to a max of 100 sites by default, but this can be overridden in `config.py`. For bulk queries a local db manages the queue and has the option to resume from failure.

The Swagger UI can be accessed at http://localhost:3001/docs to interact with the API directly. More details on usage are below.

## Features

- **Single URL Enumeration**: Query individual WordPress sites for user information
- **Bulk Enumeration**: Process multiple URLs with background job management
- **SQLite-based Persistence**: Automatic progress saving and resume capability
- **Rate Limiting**: Global rate limiting to prevent abuse
- **Comprehensive Logging**: File and database logging with automatic cleanup
- **Proxy Support**: Optional proxy configuration with authentication
- **Retry Logic**: Configurable retry policy for failed requests
- **Request Delays**: Configurable delays and jitter between requests
- **Docker Support**: Easy deployment via Docker Compose
- **Health Monitoring**: Status endpoint for container health checks

## Architecture

The application consists of several modular components:

- **FastAPI Application** (`wpusers.py`): Main API with all endpoints
- **Database Layer** (`database.py`): SQLite operations for jobs, results, and logs
- **WordPress Client** (`client/wp_client.py`): HTTP client with retry and proxy support
- **URL Parser** (`utils/parser.py`): Domain extraction from various URL formats
- **Job Processor** (`queue/job_processor.py`): Background processing for bulk queries
- **Rate Limiter** (`middleware/rate_limiter.py`): Global rate limiting middleware
- **Logger** (`utils/logger.py`): Dual logging to file and database
- **Scheduler** (`scheduler.py`): Automated log cleanup tasks

## Installation

### Using Docker (Recommended)

1. Clone the repository:
```bash
git clone https://github.com/nixintel/wpusers
cd wpusers
```

2. Build and run with Docker Compose:
```bash
docker-compose up -d
```

The API will be available at `http://localhost:3001`

### Manual Installation

I **strongly** recommend deploying this via Docker as above, but for local dev/testing you can run it manually.

1. Clone the repository and navigate to the directory:
```bash
git clone https://github.com/nixintel/wpusers
cd wpusers
```

2. Create a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Run the application:
```bash
python wpusers.py
```

Or with uvicorn:
```bash
uvicorn wpusers:app --host 0.0.0.0 --port 3001
```

## Configuration

Edit `config.py` to customize the application:

### WordPress API Settings
```python
user_path = "wp-json/wp/v2/users"  # WordPress REST API path
```

### HTTP Client Settings
```python
useragent = "Mozilla/5.0 ..."      # User agent for requests
request_timeout = 30               # Request timeout in seconds
```

### Proxy Settings (Optional)
```python
proxy_url = "http://proxy.example.com:8080"
proxy_username = "username"
proxy_password = "password"
```

### Request Delays
```python
delay = 2      # Base delay between requests (seconds)
jitter = 5     # Random jitter (0 to jitter seconds)
```

### Retry Policy: One Pass, Haul Ass

**IMPORTANT** I recommend leaving this disabled, which is the default setting. Some WP sites restrict access to the user JSON and/or block connections from IPs that try to enumerate it. Many sites are also just not powered by WordPress and there will be no user JSON. In all these cases no amount of retries will get you the data you want, but they might cause your IP to get banned if you keep hammering the same endpoint.

The retry option is there to handle rare cases where timeouts are likely to occur with the target website.

```python
retry_policy = False    # Enable/disable retries
retry_attempts = 3      # Number of retry attempts
retry_delay = 1         # Delay between retries (seconds)
```

### API Settings
```python
api_port = 3001               # API port
max_bulk_urls = 100           # Maximum URLs per bulk request
rate_limit_per_minute = 100   # Global rate limit
```

### Database & Logging
```python
database_path = "data/wpusers.db"  # SQLite database path
log_dir = "logs"                   # Log directory
log_level = "INFO"                 # Log level
log_file_size = 100                # Max log file size (MB)
log_retention = 2                  # Log retention period (days)
```

## API Documentation

### Base URL
```
http://localhost:3001
```

### Interactive Documentation
- Swagger UI: `http://localhost:3001/docs`

Allows you to interact with the API via GUI.

- ReDoc: `http://localhost:3001/redoc`

### Endpoints

#### 1. Single URL Enumeration

**POST** `/enumerate`

Enumerate WordPress users from a single URL or domain.

**Request Body:**
```json
{
  "url": "example.com"
}
```

**Response:**
```json
{
  "original_url": "example.com",
  "attempted_url": "https://example.com/wp-json/wp/v2/users",
  "status_code": 200,
  "timestamp": "2026-02-12T10:30:00.000Z",
  "success": true,
  "users": [
    {
      "id": 1,
      "name": "admin",
      "url": "http://example.com",
      "description": "Site Administrator",
      "link": "https://example.com/author/admin/",
      "slug": "admin",
      "avatar_urls": {
        "24": "https://...",
        "48": "https://...",
        "96": "https://..."
      },
      "title": "Admin - Example Site"
    }
  ]
}
```

**cURL Example:**
```bash
curl -X POST http://localhost:3001/enumerate \
  -H "Content-Type: application/json" \
  -d '{"url": "example.com"}'
```

#### 2. Bulk Enumeration (JSON)

For bulk enumeration requests for multiple websites the list of sites is cached in a local db and queued from there. Requests to the `/enumerate/bulk` endpoint do not immediately generate results, they return a job number. 

The status of the job can be queried at `enumerate/bulk/{job_id}`.

To see the enumeration results from a bulk query use `enumerate/bulk/{job_id}/?include_results=true`


**POST** `/enumerate/bulk`

Enumerate users from multiple URLs. Returns a job ID for tracking progress.

**Request Body:**
```json
{
  "urls": [
    "example1.com",
    "example2.com",
    "blog.example3.com"
  ]
}
```

**Response:**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "queued",
  "total_urls": 3,
  "invalid_urls": 0,
  "message": "Job created with 3 valid URLs"
}
```

**cURL Example:**
```bash
curl -X POST http://localhost:3001/enumerate/bulk \
  -H "Content-Type: application/json" \
  -d '{"urls": ["example1.com", "example2.com"]}'
```

#### 3. Bulk Enumeration (File Upload)

**POST** `/enumerate/bulk`

Upload a text file with one URL per line.

**cURL Example:**
```bash
curl -X POST http://localhost:3001/enumerate/bulk \
  -F "file=@urls.txt"
```

**File Format (urls.txt):**
```
example1.com
https://example2.com
blog.example3.com
```

#### 4. Get Job Status

**GET** `/enumerate/bulk/{job_id}`

Get the status and results of a bulk enumeration job.

**Query Parameters:**
- `include_results` (boolean, optional): Include full results in response

**Response:**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "created_at": "2026-02-12T10:30:00.000Z",
  "updated_at": "2026-02-12T10:35:00.000Z",
  "total_urls": 3,
  "processed": 3,
  "successful": 2,
  "failed": 1,
  "results_available": true
}
```

**cURL Example:**
```bash
# Get status only
curl http://localhost:3001/enumerate/bulk/550e8400-e29b-41d4-a716-446655440000

# Get status with results
curl "http://localhost:3001/enumerate/bulk/550e8400-e29b-41d4-a716-446655440000?include_results=true"
```

#### 5. Get Logs

**GET** `/logs`

Retrieve application logs with optional filtering.

**Query Parameters:**
- `limit` (integer, 1-1000, default: 100): Maximum number of logs
- `level` (string, optional): Filter by level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
- `endpoint` (string, optional): Filter by endpoint

**Response:**
```json
{
  "count": 50,
  "limit": 100,
  "filters": {
    "level": "ERROR",
    "endpoint": "/enumerate"
  },
  "logs": [
    {
      "id": 1,
      "timestamp": "2026-02-12T10:30:00.000Z",
      "level": "ERROR",
      "endpoint": "/enumerate",
      "message": "Request failed",
      "details": {"url": "example.com", "error": "Connection timeout"}
    }
  ]
}
```

**cURL Examples:**
```bash
# Get last 100 logs
curl http://localhost:3001/logs

# Get last 50 error logs
curl "http://localhost:3001/logs?limit=50&level=ERROR"

# Get logs for specific endpoint
curl "http://localhost:3001/logs?endpoint=/enumerate/bulk"
```

#### 6. System Status

**GET** `/status`

Get system health and queue statistics.

**Response:**
```json
{
  "status": "healthy",
  "uptime_seconds": 3600,
  "last_restart": "2026-02-12T09:00:00.000Z",
  "queue": {
    "total_jobs": 5,
    "queued": 1,
    "processing": 1,
    "completed": 3
  }
}
```

**cURL Example:**
```bash
curl http://localhost:3001/status
```

## Rate Limiting

The API enforces a global rate limit (default: 100 requests per minute). When exceeded, you'll receive:

```json
{
  "error": "Rate limit exceeded: 100 per 1 minute"
}
```

**HTTP Status:** 429 Too Many Requests

The `/status` endpoint is excluded from rate limiting for health checks.

## Job Management

### Job States

- `queued`: Job created and waiting to be processed
- `processing`: Job is currently being processed
- `completed`: Job finished successfully
- `failed`: Job encountered an error

### Resume Capability

The application automatically saves progress after each URL in a bulk job. The original URL list is persisted in the database, so that large bulk queries can resume in the event of a container crash or failure. Once a job completes, the URL list is purged from the database. The results are **not** saved to the database, they are simply returned as JSON output.

## Logging

### Log Levels

- **DEBUG**: Detailed diagnostic information
- **INFO**: General informational messages
- **WARNING**: Warning messages (non-critical issues)
- **ERROR**: Error messages (request failures, etc.)
- **CRITICAL**: Critical errors

### Log Storage

Logs are stored in two places:
1. **File**: `logs/app.log` (human-readable format)
2. **Database**: SQLite database (structured, queryable)

### Automatic Cleanup

The application runs an hourly cleanup task that:
- Removes logs older than `log_retention` days
- Rotates log files when they exceed `log_file_size` MB
- Maintains database performance by limiting log entries

## Docker Commands

### Build and Start
```bash
docker-compose up -d
```

### View Logs
```bash
docker-compose logs -f wpusers
```

### Stop Container
```bash
docker-compose down
```

### Restart Container
```bash
docker-compose restart
```

### Rebuild After Code Changes
```bash
docker-compose up -d --build
```

## Data Persistence

The following directories are mounted as volumes for persistence:

- `./data`: SQLite database (jobs, results, logs)
- `./logs`: Application log files

These directories persist between container restarts.

## Troubleshooting

It works on my machine...but some possible errors you may encounter:

### Container Won't Start
Check logs:
```bash
docker-compose logs wpusers
```

### Database Locked Errors
Ensure only one instance is running. SQLite doesn't support multiple concurrent writers.

### Connection Timeouts
Adjust `request_timeout` in `config.py` for slower networks.

### Rate Limit Issues
Increase `rate_limit_per_minute` in `config.py` if needed.

### Memory Issues
Limit `max_bulk_urls` in `config.py` for containers with limited memory.

### Code Structure
```
wpusers/
├── wpusers.py              # Main FastAPI application
├── config.py               # Configuration settings
├── database.py             # SQLite database operations
├── scheduler.py            # Scheduled tasks
├── client/
│   └── wp_client.py        # WordPress API client
├── utils/
│   ├── parser.py           # URL parsing utilities
│   └── logger.py           # Logging system
├── queue/
│   └── job_processor.py    # Background job processor
├── middleware/
│   └── rate_limiter.py     # Rate limiting middleware
├── requirements.txt        # Python dependencies
├── Dockerfile              # Docker image definition
└── docker-compose.yml      # Docker Compose configuration
```

## License

MIT License - See LICENSE file for details

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

## Support

For issues and questions:
- Open an issue on GitHub
- Check existing issues for solutions

## Changelog

### Version 1.0.0 (2026-02-12)
- Initial release
- Single and bulk enumeration
- SQLite-based job management
- Rate limiting
- Comprehensive logging
- Docker support
- Proxy and retry support
