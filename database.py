"""
Database module for WordPress User Enumerator
Handles SQLite database connection and operations
"""

import aiosqlite
import os
from datetime import datetime
from typing import Optional, List, Dict, Any
import json
import config


class Database:
    """SQLite database manager for jobs, results, and logs"""
    
    def __init__(self, db_path: str = None):
        """Initialize database connection"""
        self.db_path = db_path or config.database_path
        self._ensure_db_directory()
    
    def _ensure_db_directory(self):
        """Ensure the database directory exists"""
        db_dir = os.path.dirname(self.db_path)
        if db_dir and not os.path.exists(db_dir):
            os.makedirs(db_dir, exist_ok=True)
    
    async def init_db(self):
        """Initialize database tables"""
        async with aiosqlite.connect(self.db_path) as db:
            # Jobs table
            await db.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    created_at TIMESTAMP NOT NULL,
                    updated_at TIMESTAMP NOT NULL,
                    status TEXT NOT NULL,
                    total_urls INTEGER NOT NULL,
                    processed_urls INTEGER DEFAULT 0,
                    successful INTEGER DEFAULT 0,
                    failed INTEGER DEFAULT 0
                )
            """)
            
            # Results table
            await db.execute("""
                CREATE TABLE IF NOT EXISTS results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    original_url TEXT NOT NULL,
                    attempted_url TEXT NOT NULL,
                    status_code INTEGER NOT NULL,
                    timestamp TIMESTAMP NOT NULL,
                    user_data TEXT,
                    FOREIGN KEY (job_id) REFERENCES jobs(id)
                )
            """)
            
            # Create index on job_id for faster lookups
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_results_job_id 
                ON results(job_id)
            """)
            
            # Logs table
            await db.execute("""
                CREATE TABLE IF NOT EXISTS logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TIMESTAMP NOT NULL,
                    level TEXT NOT NULL,
                    endpoint TEXT,
                    message TEXT NOT NULL,
                    details TEXT
                )
            """)
            
            # Create index on timestamp for faster log queries
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_logs_timestamp 
                ON logs(timestamp DESC)
            """)
            
            # Job URLs table (for resume capability)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS job_urls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    processed BOOLEAN DEFAULT 0,
                    FOREIGN KEY (job_id) REFERENCES jobs(id)
                )
            """)
            
            # Create index on job_id for faster lookups
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_job_urls_job_id 
                ON job_urls(job_id)
            """)
            
            # Create unique constraint on job_id and position
            await db.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS idx_job_urls_unique 
                ON job_urls(job_id, position)
            """)
            
            await db.commit()
    
    # Job operations
    
    async def create_job(self, job_id: str, total_urls: int) -> None:
        """Create a new job"""
        now = datetime.utcnow().isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO jobs (id, created_at, updated_at, status, total_urls, processed_urls, successful, failed)
                VALUES (?, ?, ?, ?, ?, 0, 0, 0)
            """, (job_id, now, now, "queued", total_urls))
            await db.commit()
    
    async def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Get job by ID"""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM jobs WHERE id = ?", (job_id,)
            ) as cursor:
                row = await cursor.fetchone()
                if row:
                    return dict(row)
                return None
    
    async def update_job_status(self, job_id: str, status: str) -> None:
        """Update job status"""
        now = datetime.utcnow().isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?",
                (status, now, job_id)
            )
            await db.commit()
    
    async def update_job_progress(self, job_id: str, processed: int, successful: int, failed: int) -> None:
        """Update job progress"""
        now = datetime.utcnow().isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                UPDATE jobs 
                SET processed_urls = ?, successful = ?, failed = ?, updated_at = ?
                WHERE id = ?
            """, (processed, successful, failed, now, job_id))
            await db.commit()
    
    async def get_incomplete_jobs(self) -> List[Dict[str, Any]]:
        """Get all jobs that are queued or processing"""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM jobs WHERE status IN ('queued', 'processing') ORDER BY created_at ASC"
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]
    
    async def get_job_stats(self) -> Dict[str, int]:
        """Get statistics about jobs"""
        async with aiosqlite.connect(self.db_path) as db:
            stats = {}
            
            # Total jobs
            async with db.execute("SELECT COUNT(*) FROM jobs") as cursor:
                row = await cursor.fetchone()
                stats["total_jobs"] = row[0]
            
            # Queued jobs
            async with db.execute("SELECT COUNT(*) FROM jobs WHERE status = 'queued'") as cursor:
                row = await cursor.fetchone()
                stats["queued"] = row[0]
            
            # Processing jobs
            async with db.execute("SELECT COUNT(*) FROM jobs WHERE status = 'processing'") as cursor:
                row = await cursor.fetchone()
                stats["processing"] = row[0]
            
            # Completed jobs
            async with db.execute("SELECT COUNT(*) FROM jobs WHERE status = 'completed'") as cursor:
                row = await cursor.fetchone()
                stats["completed"] = row[0]
            
            return stats
    
    # Job URLs operations (for resume capability)
    
    async def add_job_urls(self, job_id: str, urls: List[str]) -> None:
        """Store the URL list for a job"""
        async with aiosqlite.connect(self.db_path) as db:
            for position, url in enumerate(urls):
                await db.execute("""
                    INSERT INTO job_urls (job_id, url, position, processed)
                    VALUES (?, ?, ?, 0)
                """, (job_id, url, position))
            await db.commit()
            print(f"[DATABASE] Stored {len(urls)} URLs for job {job_id}", flush=True)
    
    async def get_job_urls(self, job_id: str, unprocessed_only: bool = False) -> List[str]:
        """Get URLs for a job, optionally only unprocessed ones"""
        query = "SELECT url FROM job_urls WHERE job_id = ?"
        params = [job_id]
        
        if unprocessed_only:
            query += " AND processed = 0"
        
        query += " ORDER BY position ASC"
        
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(query, params) as cursor:
                rows = await cursor.fetchall()
                urls = [row[0] for row in rows]
                print(f"[DATABASE] Retrieved {len(urls)} URLs for job {job_id} (unprocessed_only={unprocessed_only})", flush=True)
                return urls
    
    async def mark_url_processed(self, job_id: str, url: str) -> None:
        """Mark a URL as processed"""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                UPDATE job_urls 
                SET processed = 1 
                WHERE job_id = ? AND url = ?
            """, (job_id, url))
            await db.commit()
    
    async def delete_job_urls(self, job_id: str) -> int:
        """Delete URL list when job is complete (cleanup)"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "DELETE FROM job_urls WHERE job_id = ?", (job_id,)
            )
            await db.commit()
            deleted = cursor.rowcount
            print(f"[DATABASE] Deleted {deleted} URLs for completed job {job_id}", flush=True)
            return deleted
    
    async def has_job_urls(self, job_id: str) -> bool:
        """Check if a job has URLs stored (for migration compatibility)"""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT COUNT(*) FROM job_urls WHERE job_id = ?", (job_id,)
            ) as cursor:
                row = await cursor.fetchone()
                return row[0] > 0
    
    # Results operations
    
    async def add_result(self, job_id: str, original_url: str, attempted_url: str, 
                        status_code: int, timestamp: str, user_data: Optional[List[Dict]] = None) -> None:
        """Add a result for a job"""
        user_data_json = json.dumps(user_data) if user_data else None
        print(f"[DATABASE] Adding result: job_id={job_id}, url={original_url}, status={status_code}, has_user_data={bool(user_data)}, user_count={len(user_data) if user_data else 0}", flush=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO results (job_id, original_url, attempted_url, status_code, timestamp, user_data)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (job_id, original_url, attempted_url, status_code, timestamp, user_data_json))
            await db.commit()
            print(f"[DATABASE] Result committed for {original_url}", flush=True)
    
    async def get_job_results(self, job_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Get all results for a job"""
        query = "SELECT * FROM results WHERE job_id = ? ORDER BY timestamp ASC"
        if limit:
            query += f" LIMIT {limit}"
        
        print(f"[DATABASE] Querying results for job_id={job_id}, query={query}", flush=True)
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query, (job_id,)) as cursor:
                rows = await cursor.fetchall()
                print(f"[DATABASE] Found {len(rows)} rows for job {job_id}", flush=True)
                results = []
                for row in rows:
                    result = dict(row)
                    if result['user_data']:
                        result['user_data'] = json.loads(result['user_data'])
                    results.append(result)
                    print(f"[DATABASE] Result {len(results)}: original_url={result['original_url']}, status_code={result['status_code']}, has_user_data={bool(result['user_data'])}", flush=True)
                print(f"[DATABASE] Returning {len(results)} results for job {job_id}", flush=True)
                return results
    
    # Logging operations
    
    async def add_log(self, level: str, message: str, endpoint: Optional[str] = None, 
                     details: Optional[Dict] = None) -> None:
        """Add a log entry"""
        timestamp = datetime.utcnow().isoformat()
        details_json = json.dumps(details) if details else None
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO logs (timestamp, level, endpoint, message, details)
                VALUES (?, ?, ?, ?, ?)
            """, (timestamp, level, endpoint, message, details_json))
            await db.commit()
    
    async def get_logs(self, limit: int = 100, level: Optional[str] = None, 
                      endpoint: Optional[str] = None) -> List[Dict[str, Any]]:
        """Get logs with optional filtering"""
        query = "SELECT * FROM logs WHERE 1=1"
        params = []
        
        if level:
            query += " AND level = ?"
            params.append(level)
        
        if endpoint:
            query += " AND endpoint = ?"
            params.append(endpoint)
        
        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query, params) as cursor:
                rows = await cursor.fetchall()
                logs = []
                for row in rows:
                    log = dict(row)
                    if log['details']:
                        log['details'] = json.loads(log['details'])
                    logs.append(log)
                return logs
    
    async def delete_old_logs(self, days: int) -> int:
        """Delete logs older than specified days"""
        cutoff = datetime.utcnow().timestamp() - (days * 86400)
        cutoff_iso = datetime.utcfromtimestamp(cutoff).isoformat()
        
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "DELETE FROM logs WHERE timestamp < ?", (cutoff_iso,)
            )
            await db.commit()
            return cursor.rowcount
    
    async def get_log_count(self) -> int:
        """Get total number of logs"""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT COUNT(*) FROM logs") as cursor:
                row = await cursor.fetchone()
                return row[0]
    
    async def delete_logs_by_count(self, keep_count: int) -> int:
        """Delete oldest logs, keeping only the specified count"""
        async with aiosqlite.connect(self.db_path) as db:
            # Get the timestamp of the log at the keep_count position
            async with db.execute("""
                SELECT timestamp FROM logs 
                ORDER BY timestamp DESC 
                LIMIT 1 OFFSET ?
            """, (keep_count,)) as cursor:
                row = await cursor.fetchone()
                if row:
                    cutoff_timestamp = row[0]
                    cursor = await db.execute(
                        "DELETE FROM logs WHERE timestamp < ?", (cutoff_timestamp,)
                    )
                    await db.commit()
                    return cursor.rowcount
        return 0


# Global database instance
db = Database()
