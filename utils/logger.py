"""
Logging system for WordPress User Enumerator
Provides comprehensive logging to both file and database
"""

import logging
import os
from datetime import datetime
from typing import Optional, Dict, Any
import asyncio
import config


class DatabaseHandler(logging.Handler):
    """Custom logging handler that writes to database"""
    
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.loop = None
    
    def emit(self, record):
        """Emit a log record to the database"""
        try:
            # Extract endpoint and details from extra fields
            endpoint = getattr(record, 'endpoint', None)
            details = getattr(record, 'details', None)
            
            # Get or create event loop
            try:
                loop = asyncio.get_event_loop()
            except RuntimeError:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
            
            # Schedule the async database write
            if loop.is_running():
                # If loop is running, create a task
                asyncio.create_task(
                    self.db.add_log(
                        level=record.levelname,
                        message=self.format(record),
                        endpoint=endpoint,
                        details=details
                    )
                )
            else:
                # If loop is not running, run it
                loop.run_until_complete(
                    self.db.add_log(
                        level=record.levelname,
                        message=self.format(record),
                        endpoint=endpoint,
                        details=details
                    )
                )
        except Exception as e:
            # Avoid infinite loop by using stderr
            print(f"Error writing log to database: {e}", flush=True)


class AppLogger:
    """Application logger with file and database output"""
    
    def __init__(self, name: str = "wpusers", log_dir: str = None):
        """Initialize logger"""
        self.log_dir = log_dir or config.log_dir
        self.log_level = getattr(logging, config.log_level.upper(), logging.INFO)
        
        # Create log directory
        if not os.path.exists(self.log_dir):
            os.makedirs(self.log_dir, exist_ok=True)
        
        # Create logger
        self.logger = logging.getLogger(name)
        self.logger.setLevel(self.log_level)
        
        # Remove any existing handlers
        self.logger.handlers.clear()
        
        # Create formatter
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        
        # File handler
        log_file = os.path.join(self.log_dir, 'app.log')
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setLevel(self.log_level)
        file_handler.setFormatter(formatter)
        self.logger.addHandler(file_handler)
        
        # Console handler
        console_handler = logging.StreamHandler()
        console_handler.setLevel(self.log_level)
        console_handler.setFormatter(formatter)
        self.logger.addHandler(console_handler)
        
        # Database handler will be added after database is initialized
        self.db_handler = None
    
    def add_database_handler(self, db):
        """Add database handler after database is initialized"""
        if self.db_handler is None:
            self.db_handler = DatabaseHandler(db)
            self.db_handler.setLevel(self.log_level)
            formatter = logging.Formatter('%(message)s')
            self.db_handler.setFormatter(formatter)
            self.logger.addHandler(self.db_handler)
    
    def debug(self, message: str, endpoint: Optional[str] = None, details: Optional[Dict] = None):
        """Log debug message"""
        extra = {'endpoint': endpoint, 'details': details}
        self.logger.debug(message, extra=extra)
    
    def info(self, message: str, endpoint: Optional[str] = None, details: Optional[Dict] = None):
        """Log info message"""
        extra = {'endpoint': endpoint, 'details': details}
        self.logger.info(message, extra=extra)
    
    def warning(self, message: str, endpoint: Optional[str] = None, details: Optional[Dict] = None):
        """Log warning message"""
        extra = {'endpoint': endpoint, 'details': details}
        self.logger.warning(message, extra=extra)
    
    def error(self, message: str, endpoint: Optional[str] = None, details: Optional[Dict] = None):
        """Log error message"""
        extra = {'endpoint': endpoint, 'details': details}
        self.logger.error(message, extra=extra)
    
    def critical(self, message: str, endpoint: Optional[str] = None, details: Optional[Dict] = None):
        """Log critical message"""
        extra = {'endpoint': endpoint, 'details': details}
        self.logger.critical(message, extra=extra)
    
    def get_log_file_size(self) -> float:
        """Get log file size in MB"""
        log_file = os.path.join(self.log_dir, 'app.log')
        if os.path.exists(log_file):
            size_bytes = os.path.getsize(log_file)
            return size_bytes / (1024 * 1024)  # Convert to MB
        return 0.0


# Global logger instance
app_logger = AppLogger()
