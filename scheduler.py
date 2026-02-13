"""
Scheduled tasks for WordPress User Enumerator
Handles log cleanup and maintenance tasks
"""

import os
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from datetime import datetime
import config
from database import Database
from utils.logger import app_logger


class TaskScheduler:
    """Scheduler for maintenance tasks"""
    
    def __init__(self, db: Database, logger):
        """Initialize task scheduler"""
        self.db = db
        self.logger = logger
        self.scheduler = AsyncIOScheduler()
    
    async def cleanup_logs(self):
        """
        Clean up old logs based on file size and retention policy
        Runs every hour
        """
        try:
            app_logger.info("Starting log cleanup task")
            
            # Check file size
            log_file_size_mb = self.logger.get_log_file_size()
            app_logger.debug(f"Log file size: {log_file_size_mb:.2f} MB")
            
            # Check if file size exceeds limit
            if log_file_size_mb >= config.log_file_size:
                app_logger.warning(
                    f"Log file size ({log_file_size_mb:.2f} MB) exceeds limit ({config.log_file_size} MB)",
                    details={'file_size': log_file_size_mb, 'limit': config.log_file_size}
                )
                
                # Delete oldest logs from database, keep only recent ones
                log_count = await self.db.get_log_count()
                if log_count > 1000:
                    deleted = await self.db.delete_logs_by_count(1000)
                    app_logger.info(
                        f"Deleted {deleted} old log entries from database due to file size limit",
                        details={'deleted_count': deleted}
                    )
                
                # Rotate log file
                log_file = os.path.join(self.logger.log_dir, 'app.log')
                if os.path.exists(log_file):
                    # Rename old log file with timestamp
                    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                    backup_file = os.path.join(
                        self.logger.log_dir,
                        f'app.log.{timestamp}'
                    )
                    os.rename(log_file, backup_file)
                    app_logger.info(
                        f"Rotated log file to {backup_file}",
                        details={'backup_file': backup_file}
                    )
            
            # Check retention policy
            deleted = await self.db.delete_old_logs(config.log_retention)
            if deleted > 0:
                app_logger.info(
                    f"Deleted {deleted} log entries older than {config.log_retention} days",
                    details={'deleted_count': deleted, 'retention_days': config.log_retention}
                )
            
            app_logger.info("Log cleanup task completed")
            
        except Exception as e:
            app_logger.error(
                f"Error in log cleanup task: {str(e)}",
                details={'error': str(e)}
            )
    
    def start(self):
        """Start the scheduler"""
        # Schedule log cleanup every hour
        self.scheduler.add_job(
            self.cleanup_logs,
            CronTrigger(minute=0),  # Run at the start of every hour
            id='cleanup_logs',
            name='Clean up old logs',
            replace_existing=True
        )
        
        self.scheduler.start()
        app_logger.info("Task scheduler started")
    
    def shutdown(self):
        """Shutdown the scheduler"""
        self.scheduler.shutdown()
        app_logger.info("Task scheduler stopped")


# Global scheduler instance
task_scheduler = None


def init_scheduler(db: Database, logger):
    """Initialize the global task scheduler"""
    global task_scheduler
    task_scheduler = TaskScheduler(db, logger)
    return task_scheduler
