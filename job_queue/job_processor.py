"""
Job Queue Processor for bulk WordPress user enumeration
Handles background processing of bulk URL queries with SQLite-based persistence
"""

import asyncio
import uuid
from typing import List, Dict, Any, Optional
from datetime import datetime
from database import Database
from client.wp_client import WordPressClient
from utils.logger import app_logger


class JobProcessor:
    """Process bulk enumeration jobs in the background"""
    
    def __init__(self, db: Database):
        """Initialize job processor"""
        self.db = db
        self.wp_client = WordPressClient()
        self.processing_jobs = set()  # Track currently processing job IDs
    
    async def create_job(self, urls: List[str]) -> str:
        """
        Create a new job for bulk enumeration
        
        Args:
            urls: List of URLs to enumerate
        
        Returns:
            Job ID
        """
        job_id = str(uuid.uuid4())
        await self.db.create_job(job_id, len(urls))
        
        # Store the URL list for resume capability
        await self.db.add_job_urls(job_id, urls)
        
        app_logger.info(
            f"Created job {job_id} with {len(urls)} URLs (URLs persisted for resume)",
            endpoint="/enumerate/bulk",
            details={'job_id': job_id, 'url_count': len(urls)}
        )
        
        return job_id
    
    async def process_job(self, job_id: str, urls: List[str]):
        """
        Process a job in the background
        
        Args:
            job_id: Job ID to process
            urls: List of URLs to enumerate
        """
        # Mark job as processing
        await self.db.update_job_status(job_id, "processing")
        self.processing_jobs.add(job_id)
        
        app_logger.info(
            f"Started processing job {job_id}",
            endpoint="/enumerate/bulk",
            details={'job_id': job_id}
        )
        
        successful = 0
        failed = 0
        
        try:
            for idx, url in enumerate(urls):
                try:
                    # Enumerate users (with delay/jitter for all but first request)
                    apply_delay = idx > 0
                    result = await asyncio.to_thread(
                        self.wp_client.enumerate_users,
                        url,
                        apply_delay
                    )
                    
                    # Update counters
                    if result['success']:
                        successful += 1
                    else:
                        failed += 1
                    
                    # Store result in database
                    users = result.get('users', [])
                    app_logger.info(
                        f"Job {job_id}: Storing result for {url}",
                        endpoint="/enumerate/bulk",
                        details={
                            'job_id': job_id,
                            'url': url,
                            'status_code': result['status_code'],
                            'user_count': len(users) if users else 0,
                            'has_users': bool(users)
                        }
                    )
                    await self.db.add_result(
                        job_id=job_id,
                        original_url=result['original_url'],
                        attempted_url=result['attempted_url'],
                        status_code=result['status_code'],
                        timestamp=result['timestamp'],
                        user_data=users if users else None
                    )
                    
                    # Update job progress
                    processed = idx + 1
                    await self.db.update_job_progress(job_id, processed, successful, failed)
                    
                    # Mark this URL as processed for resume capability
                    await self.db.mark_url_processed(job_id, url)
                    
                    app_logger.debug(
                        f"Job {job_id}: Processed {processed}/{len(urls)} - {url}",
                        endpoint="/enumerate/bulk",
                        details={
                            'job_id': job_id,
                            'url': url,
                            'success': result['success'],
                            'status_code': result['status_code']
                        }
                    )
                    
                except Exception as e:
                    failed += 1
                    app_logger.error(
                        f"Job {job_id}: Error processing URL {url}: {str(e)}",
                        endpoint="/enumerate/bulk",
                        details={'job_id': job_id, 'url': url, 'error': str(e)}
                    )
                    
                    # Store error result
                    await self.db.add_result(
                        job_id=job_id,
                        original_url=url,
                        attempted_url='',
                        status_code=0,
                        timestamp=datetime.utcnow().isoformat() + 'Z',
                        user_data=None
                    )
                    
                    # Update progress
                    processed = idx + 1
                    await self.db.update_job_progress(job_id, processed, successful, failed)
                    
                    # Mark this URL as processed (even if failed) for resume capability
                    await self.db.mark_url_processed(job_id, url)
            
            # Mark job as completed
            await self.db.update_job_status(job_id, "completed")
            
            # Delete the URL list to save database space
            deleted_count = await self.db.delete_job_urls(job_id)
            
            app_logger.info(
                f"Completed job {job_id}: {successful} successful, {failed} failed (cleaned up {deleted_count} URLs)",
                endpoint="/enumerate/bulk",
                details={'job_id': job_id, 'successful': successful, 'failed': failed, 'urls_deleted': deleted_count}
            )
            
        except Exception as e:
            # Mark job as failed
            await self.db.update_job_status(job_id, "failed")
            
            app_logger.error(
                f"Job {job_id} failed: {str(e)}",
                endpoint="/enumerate/bulk",
                details={'job_id': job_id, 'error': str(e)}
            )
        
        finally:
            self.processing_jobs.discard(job_id)
    
    async def get_job_status(self, job_id: str) -> Optional[Dict[str, Any]]:
        """
        Get status of a job
        
        Args:
            job_id: Job ID
        
        Returns:
            Job status dictionary or None if not found
        """
        job = await self.db.get_job(job_id)
        
        if not job:
            return None
        
        return {
            'job_id': job['id'],
            'status': job['status'],
            'created_at': job['created_at'],
            'updated_at': job['updated_at'],
            'total_urls': job['total_urls'],
            'processed': job['processed_urls'],
            'successful': job['successful'],
            'failed': job['failed'],
            'results_available': job['processed_urls'] > 0
        }
    
    async def get_job_results(self, job_id: str, limit: Optional[int] = None) -> Optional[List[Dict[str, Any]]]:
        """
        Get results for a job
        
        Args:
            job_id: Job ID
            limit: Maximum number of results to return
        
        Returns:
            List of results or None if job not found
        """
        app_logger.debug(
            f"get_job_results called for job {job_id}",
            endpoint="/enumerate/bulk",
            details={'job_id': job_id, 'limit': limit}
        )
        
        job = await self.db.get_job(job_id)
        if not job:
            app_logger.warning(
                f"Job {job_id} not found in database",
                endpoint="/enumerate/bulk",
                details={'job_id': job_id}
            )
            return None
        
        app_logger.debug(
            f"Job {job_id} found, fetching results from database",
            endpoint="/enumerate/bulk",
            details={'job_id': job_id}
        )
        
        results = await self.db.get_job_results(job_id, limit)
        
        app_logger.info(
            f"Database returned {len(results) if results else 0} results for job {job_id}",
            endpoint="/enumerate/bulk",
            details={'job_id': job_id, 'result_count': len(results) if results else 0, 'results_sample': results[0] if results else None}
        )
        
        return results
    
    async def resume_incomplete_jobs(self):
        """
        Resume processing of incomplete jobs on startup
        This allows recovery from crashes or restarts
        """
        incomplete_jobs = await self.db.get_incomplete_jobs()
        
        if incomplete_jobs:
            app_logger.info(
                f"Found {len(incomplete_jobs)} incomplete jobs to resume",
                details={'count': len(incomplete_jobs)}
            )
        
        for job in incomplete_jobs:
            job_id = job['id']
            
            # Check if this job has URLs stored (for backward compatibility)
            has_urls = await self.db.has_job_urls(job_id)
            
            if not has_urls:
                # Old job without URL list - mark as failed
                app_logger.warning(
                    f"Job {job_id} was incomplete but has no URL list (old format) - marking as failed",
                    details={'job_id': job_id, 'status': job['status']}
                )
                await self.db.update_job_status(job_id, "failed")
                continue
            
            # Get unprocessed URLs
            remaining_urls = await self.db.get_job_urls(job_id, unprocessed_only=True)
            
            if not remaining_urls:
                # All URLs were processed, just mark as completed and cleanup
                app_logger.info(
                    f"Job {job_id} had all URLs processed - marking as completed",
                    details={'job_id': job_id}
                )
                await self.db.update_job_status(job_id, "completed")
                await self.db.delete_job_urls(job_id)
            else:
                # Resume processing remaining URLs
                app_logger.info(
                    f"Resuming job {job_id} with {len(remaining_urls)} remaining URLs",
                    details={'job_id': job_id, 'remaining': len(remaining_urls), 'total': job['total_urls']}
                )
                # Process in background (don't block startup)
                asyncio.create_task(self.process_job(job_id, remaining_urls))
    
    async def get_queue_stats(self) -> Dict[str, int]:
        """Get statistics about the job queue"""
        return await self.db.get_job_stats()


# Global job processor instance (will be initialized with database)
job_processor = None


def init_job_processor(db: Database):
    """Initialize the global job processor"""
    global job_processor
    job_processor = JobProcessor(db)
    return job_processor
