"""
WordPress User Enumerator - FastAPI Application
Main application file with all API endpoints
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks, Request, UploadFile, File, Query
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, validator
from typing import List, Optional
from datetime import datetime
import asyncio
import io
import json
import config

# Import application modules
from database import db as database
from utils.logger import app_logger
from utils.parser import validate_url_list
from client.wp_client import wp_client
from job_queue.job_processor import init_job_processor
from middleware.rate_limiter import setup_rate_limiting, limiter
from scheduler import init_scheduler

# Application metadata
app = FastAPI(
    title="WordPress User Enumerator API",
    description="Enumerate WordPress users via REST API",
    version="1.0.0",
    redoc_url=None  # Disabled - using custom route below
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Setup rate limiting
setup_rate_limiting(app)

# Global variables for tracking
startup_time = None
job_processor = None
scheduler = None


# Pydantic models for request/response validation

class EnumerateRequest(BaseModel):
    """Request model for single URL enumeration"""
    url: str = Field(..., description="URL or domain to enumerate")
    
    @validator('url')
    def validate_url(cls, v):
        if not v or not v.strip():
            raise ValueError("URL cannot be empty")
        return v.strip()


class BulkEnumerateRequest(BaseModel):
    """Request model for bulk URL enumeration"""
    urls: List[str] = Field(..., description="List of URLs to enumerate")
    
    @validator('urls')
    def validate_urls(cls, v):
        if not v:
            raise ValueError("URLs list cannot be empty")
        if len(v) > config.max_bulk_urls:
            raise ValueError(f"Maximum {config.max_bulk_urls} URLs allowed per request")
        return [url.strip() for url in v if url.strip()]


class EnumerateResponse(BaseModel):
    """Response model for single enumeration"""
    original_url: str
    attempted_url: str
    status_code: int
    timestamp: str
    success: bool
    users: Optional[List[dict]] = None
    error: Optional[str] = None


class JobStatusResponse(BaseModel):
    """Response model for job status"""
    job_id: str
    status: str
    created_at: str
    updated_at: str
    total_urls: int
    processed: int
    successful: int
    failed: int
    results_available: bool
    results: Optional[List[dict]] = None


class StatusResponse(BaseModel):
    """Response model for system status"""
    status: str
    uptime_seconds: int
    last_restart: str
    queue: dict


# Startup and shutdown events

@app.on_event("startup")
async def startup_event():
    """Initialize application on startup"""
    global startup_time, job_processor, scheduler
    
    startup_time = datetime.utcnow()
    
    app_logger.info("Starting WordPress User Enumerator API")
    
    # Initialize database
    await database.init_db()
    app_logger.info("Database initialized")
    
    # Add database handler to logger
    app_logger.add_database_handler(database)
    
    # Initialize job processor
    job_processor = init_job_processor(database)
    app_logger.info("Job processor initialized")
    
    # Resume incomplete jobs
    await job_processor.resume_incomplete_jobs()
    
    # Initialize and start scheduler
    scheduler = init_scheduler(database, app_logger)
    scheduler.start()
    
    app_logger.info(
        f"Application started on port {config.api_port}",
        details={'port': config.api_port}
    )


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown"""
    app_logger.info("Shutting down WordPress User Enumerator API")
    
    # Shutdown scheduler
    if scheduler:
        scheduler.shutdown()
    
    # Close WordPress client
    wp_client.close()
    
    app_logger.info("Application shutdown complete")


# API Endpoints

@app.get("/", tags=["Root"])
async def root():
    """Root endpoint with API information"""
    return {
        "name": "WordPress User Enumerator API",
        "version": "1.0.0",
        "endpoints": {
            "enumerate": "/enumerate",
            "bulk_enumerate_json": "/enumerate/bulk",
            "bulk_enumerate_file": "/enumerate/bulk/file",
            "job_status": "/enumerate/bulk/{job_id}",
            "logs": "/logs",
            "status": "/status"
        }
    }


@app.get("/redoc", include_in_schema=False)

# I hate this workaround but had issues with JSdelivr CDN during development. Will fix one day.

async def custom_redoc():
    """Custom ReDoc endpoint with correct CDN"""
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>{app.title} - ReDoc</title>
        <meta charset="utf-8"/>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link href="https://fonts.googleapis.com/css?family=Montserrat:300,400,700|Roboto:300,400,700" rel="stylesheet">
        <style>
            body {{
                margin: 0;
                padding: 0;
            }}
        </style>
    </head>
    <body>
        <redoc spec-url="/openapi.json"></redoc>
        <script src="https://cdn.redoc.ly/redoc/latest/bundles/redoc.standalone.js"></script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)


@app.post("/enumerate", response_model=EnumerateResponse, tags=["Enumeration"])
@limiter.limit(f"{config.rate_limit_per_minute}/minute")
async def enumerate_single(request: Request, body: EnumerateRequest):
    """
    Enumerate WordPress users from a single URL or domain
    
    - **url**: URL or domain to enumerate (e.g., "example.com" or "https://example.com")
    """
    app_logger.info(
        f"Received enumeration request for: {body.url}",
        endpoint="/enumerate",
        details={'url': body.url, 'ip': request.client.host}
    )
    
    try:
        # Enumerate users (synchronous call wrapped for async)
        result = await asyncio.to_thread(wp_client.enumerate_users, body.url, False)
        
        app_logger.info(
            f"Enumeration completed for {body.url}: {result['status_code']}",
            endpoint="/enumerate",
            details={
                'url': body.url,
                'status_code': result['status_code'],
                'success': result['success'],
                'user_count': len(result.get('users', []))
            }
        )
        
        return result
        
    except Exception as e:
        app_logger.error(
            f"Error during enumeration of {body.url}: {str(e)}",
            endpoint="/enumerate",
            details={'url': body.url, 'error': str(e)}
        )
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@app.post("/enumerate/bulk", tags=["Enumeration"])
@limiter.limit(f"{config.rate_limit_per_minute}/minute")
async def enumerate_bulk(
    request: Request,
    background_tasks: BackgroundTasks,
    body: BulkEnumerateRequest
):
    """
    Enumerate WordPress users from multiple URLs
    
    Accepts JSON body with "urls" array.
    
    For file uploads, use POST /enumerate/bulk/file instead.
    
    Returns a job ID for tracking progress.
    """
    # Get URLs from validated Pydantic model (already validated by Pydantic)
    urls = body.urls
    
    app_logger.info(
        f"Received bulk enumeration request with {len(urls)} URLs",
        endpoint="/enumerate/bulk",
        details={'url_count': len(urls), 'ip': request.client.host}
    )
    
    # Validate URLs
    valid_urls, invalid_urls = validate_url_list(urls)
    
    if invalid_urls:
        app_logger.warning(
            f"Bulk request contains {len(invalid_urls)} invalid URLs",
            endpoint="/enumerate/bulk",
            details={'invalid_count': len(invalid_urls), 'invalid_urls': invalid_urls[:10]}
        )
    
    if not valid_urls:
        raise HTTPException(status_code=400, detail="No valid URLs provided")
    
    try:
        # Create job
        job_id = await job_processor.create_job(valid_urls)
        
        # Start processing in background
        background_tasks.add_task(job_processor.process_job, job_id, valid_urls)
        
        return {
            "job_id": job_id,
            "status": "queued",
            "total_urls": len(valid_urls),
            "invalid_urls": len(invalid_urls),
            "message": f"Job created with {len(valid_urls)} valid URLs"
        }
        
    except Exception as e:
        app_logger.error(
            f"Error creating bulk job: {str(e)}",
            endpoint="/enumerate/bulk",
            details={'error': str(e)}
        )
        raise HTTPException(status_code=500, detail=f"Failed to create job: {str(e)}")


@app.post("/enumerate/bulk/file", tags=["Enumeration"])
@limiter.limit(f"{config.rate_limit_per_minute}/minute")
async def enumerate_bulk_file(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...)
):
    """
    Enumerate WordPress users from multiple URLs via file upload
    
    Upload a text file with one URL per line.
    
    Returns a job ID for tracking progress.
    """
    app_logger.info(
        f"Received bulk file upload request",
        endpoint="/enumerate/bulk/file",
        details={'filename': file.filename, 'ip': request.client.host}
    )
    
    urls = []
    
    # Read and parse file
    try:
        contents = await file.read()
        text = contents.decode('utf-8')
        urls = [line.strip() for line in text.split('\n') if line.strip() and not line.strip().startswith('#')]
    except Exception as e:
        app_logger.error(
            f"Error reading uploaded file: {str(e)}",
            endpoint="/enumerate/bulk/file",
            details={'error': str(e), 'filename': file.filename}
        )
        raise HTTPException(status_code=400, detail=f"Invalid file format: {str(e)}")
    
    # Validate URL count
    if not urls:
        raise HTTPException(status_code=400, detail="No URLs found in file")
    
    if len(urls) > config.max_bulk_urls:
        raise HTTPException(
            status_code=400,
            detail=f"Maximum {config.max_bulk_urls} URLs allowed per request. File contains {len(urls)}"
        )
    
    app_logger.info(
        f"Received bulk file enumeration request with {len(urls)} URLs from file {file.filename}",
        endpoint="/enumerate/bulk/file",
        details={'url_count': len(urls), 'filename': file.filename, 'ip': request.client.host}
    )
    
    # Validate URLs
    valid_urls, invalid_urls = validate_url_list(urls)
    
    if invalid_urls:
        app_logger.warning(
            f"Bulk file request contains {len(invalid_urls)} invalid URLs",
            endpoint="/enumerate/bulk/file",
            details={'invalid_count': len(invalid_urls), 'invalid_urls': invalid_urls[:10]}
        )
    
    if not valid_urls:
        raise HTTPException(status_code=400, detail="No valid URLs found in file")
    
    try:
        # Create job
        job_id = await job_processor.create_job(valid_urls)
        
        # Start processing in background
        background_tasks.add_task(job_processor.process_job, job_id, valid_urls)
        
        return {
            "job_id": job_id,
            "status": "queued",
            "total_urls": len(valid_urls),
            "invalid_urls": len(invalid_urls),
            "filename": file.filename,
            "message": f"Job created with {len(valid_urls)} valid URLs from {file.filename}"
        }
        
    except Exception as e:
        app_logger.error(
            f"Error creating bulk job from file: {str(e)}",
            endpoint="/enumerate/bulk/file",
            details={'error': str(e)}
        )
        raise HTTPException(status_code=500, detail=f"Failed to create job: {str(e)}")


@app.get("/enumerate/bulk/{job_id}", response_model=JobStatusResponse, tags=["Enumeration"])
async def get_job_status(job_id: str, include_results: bool = Query(False)):
    """
    Get status of a bulk enumeration job
    
    - **job_id**: Job ID returned from bulk enumeration
    - **include_results**: Include full results in response (default: false)
    """
    app_logger.debug(
        f"Job status request for {job_id}",
        endpoint="/enumerate/bulk",
        details={'job_id': job_id, 'include_results': include_results}
    )
    
    try:
        status = await job_processor.get_job_status(job_id)
        
        if not status:
            raise HTTPException(status_code=404, detail="Job not found")
        
        app_logger.debug(
            f"Job {job_id} status retrieved",
            endpoint="/enumerate/bulk",
            details={'status': status, 'include_results': include_results}
        )
        
        response = status
        
        # Include results if requested
        if include_results:
            app_logger.debug(
                f"Fetching results for job {job_id}",
                endpoint="/enumerate/bulk",
                details={'job_id': job_id}
            )
            results = await job_processor.get_job_results(job_id)
            app_logger.info(
                f"Retrieved {len(results) if results else 0} results for job {job_id}",
                endpoint="/enumerate/bulk",
                details={'job_id': job_id, 'result_count': len(results) if results else 0, 'results_is_none': results is None}
            )
            response['results'] = results
        
        return response
        
    except HTTPException:
        raise
    except Exception as e:
        app_logger.error(
            f"Error getting job status for {job_id}: {str(e)}",
            endpoint="/enumerate/bulk",
            details={'job_id': job_id, 'error': str(e)}
        )
        raise HTTPException(status_code=500, detail=f"Failed to get job status: {str(e)}")


@app.get("/logs", tags=["System"])
async def get_logs(
    limit: int = Query(100, ge=1, le=1000),
    level: Optional[str] = Query(None, regex="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$"),
    endpoint: Optional[str] = None
):
    """
    Retrieve application logs
    
    - **limit**: Maximum number of logs to return (1-1000, default: 100)
    - **level**: Filter by log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
    - **endpoint**: Filter by endpoint
    """
    app_logger.debug(
        f"Logs request: limit={limit}, level={level}, endpoint={endpoint}",
        endpoint="/logs"
    )
    
    try:
        logs = await database.get_logs(limit=limit, level=level, endpoint=endpoint)
        
        return {
            "count": len(logs),
            "limit": limit,
            "filters": {
                "level": level,
                "endpoint": endpoint
            },
            "logs": logs
        }
        
    except Exception as e:
        app_logger.error(
            f"Error retrieving logs: {str(e)}",
            endpoint="/logs",
            details={'error': str(e)}
        )
        raise HTTPException(status_code=500, detail=f"Failed to retrieve logs: {str(e)}")


@app.get("/status", response_model=StatusResponse, tags=["System"])
async def get_status():
    """
    Get system status and health information
    
    Excluded from rate limiting
    """
    try:
        uptime = (datetime.utcnow() - startup_time).total_seconds()
        queue_stats = await job_processor.get_queue_stats()
        
        return {
            "status": "healthy",
            "uptime_seconds": int(uptime),
            "last_restart": startup_time.isoformat() + 'Z',
            "queue": queue_stats
        }
        
    except Exception as e:
        app_logger.error(
            f"Error getting status: {str(e)}",
            endpoint="/status",
            details={'error': str(e)}
        )
        return {
            "status": "unhealthy",
            "uptime_seconds": 0,
            "last_restart": startup_time.isoformat() + 'Z' if startup_time else '',
            "queue": {},
            "error": str(e)
        }


# Exception handlers

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Handle HTTP exceptions"""
    app_logger.warning(
        f"HTTP {exc.status_code}: {exc.detail}",
        endpoint=request.url.path,
        details={'status_code': exc.status_code, 'detail': exc.detail}
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.detail}
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    """Handle unexpected exceptions"""
    app_logger.error(
        f"Unhandled exception: {str(exc)}",
        endpoint=request.url.path,
        details={'error': str(exc), 'type': type(exc).__name__}
    )
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error"}
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "wpusers:app",
        host="0.0.0.0",
        port=config.api_port,
        reload=False,
        log_level=config.log_level.lower()
    )