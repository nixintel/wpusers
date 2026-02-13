# Quick Start Guide

Get up and running with WordPress User Enumerator in 5 minutes.

## Quick Setup with Docker

1. **Start the application:**
```bash
docker-compose up -d
```

2. **Verify it's running:**
```bash
curl http://localhost:3001/status
```

That's it! The API is now running at `http://localhost:3001`

## Quick Test

### Test Single URL Enumeration

```bash
curl -X POST http://localhost:3001/enumerate \
  -H "Content-Type: application/json" \
  -d '{"url": "wordpress.org"}'
```

### Test Bulk Enumeration

```bash
# Using JSON array
curl -X POST http://localhost:3001/enumerate/bulk \
  -H "Content-Type: application/json" \
  -d '{"urls": ["wordpress.org", "developer.wordpress.org"]}'

# This returns a job_id like: "550e8400-e29b-41d4-a716-446655440000"
```

### Check Job Status

```bash
# Replace JOB_ID with the actual job ID from above
curl http://localhost:3001/enumerate/bulk/JOB_ID

# Get results too
curl "http://localhost:3001/enumerate/bulk/JOB_ID?include_results=true"
```

## Interactive API Documentation

Open your browser and visit:
- **Swagger UI**: http://localhost:3001/docs
- **ReDoc**: http://localhost:3001/redoc

You can test all endpoints directly from the Swagger UI.

## Common Configuration Changes

Edit `config.py` before running:

### Change Port
```python
api_port = 8080  # Default: 3001
```

### Increase Rate Limit
```python
rate_limit_per_minute = 200  # Default: 100
```

### Enable Retries
```python
retry_policy = True  # Default: False
retry_attempts = 3
retry_delay = 1
```

### Add Proxy
```python
proxy_url = "http://proxy.example.com:8080"
proxy_username = "user"
proxy_password = "pass"
```

## View Logs

```bash
# Docker logs
docker-compose logs -f wpusers

# Application logs (from file)
tail -f logs/app.log

# Query logs via API
curl "http://localhost:3001/logs?limit=50&level=ERROR"
```

## Stop the Application

```bash
docker-compose down
```

## Troubleshooting

### Port Already in Use
Change the port in `docker-compose.yml`:
```yaml
ports:
  - "8080:3001"  # Change 8080 to any available port
```

### Permission Errors
```bash
# Give Docker permission to write to directories
chmod 777 data logs
```

### Can't Connect to WordPress Site
- Check if the site has WordPress REST API enabled
- Try with HTTPS: `https://example.com`
- Check if a firewall is blocking requests
- Enable retry policy in `config.py`

## Next Steps

1. Read the full [README.md](README.md) for detailed documentation
2. Customize `config.py` for your needs
3. Check `/status` endpoint for system health
4. Use `/logs` endpoint to monitor activity

## Example Usage Script

Create a Python script to use the API:

```python
import requests
import time

# Enumerate a single site
response = requests.post('http://localhost:3001/enumerate', 
    json={'url': 'wordpress.org'})
result = response.json()
print(f"Found {len(result.get('users', []))} users")

# Bulk enumeration
urls = ['wordpress.org', 'developer.wordpress.org', 'make.wordpress.org']
response = requests.post('http://localhost:3001/enumerate/bulk',
    json={'urls': urls})
job = response.json()
job_id = job['job_id']
print(f"Job created: {job_id}")

# Poll for completion
while True:
    response = requests.get(f'http://localhost:3001/enumerate/bulk/{job_id}')
    status = response.json()
    print(f"Progress: {status['processed']}/{status['total_urls']}")
    
    if status['status'] in ['completed', 'failed']:
        break
    
    time.sleep(2)

# Get results
response = requests.get(
    f'http://localhost:3001/enumerate/bulk/{job_id}',
    params={'include_results': True}
)
results = response.json()
print(f"Completed: {results['successful']} successful, {results['failed']} failed")
```

Save as `test_api.py` and run:
```bash
python test_api.py
```
