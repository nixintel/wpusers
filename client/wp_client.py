"""
WordPress API Client for user enumeration
Handles requests with retry, proxy, delay, and jitter support
"""

import requests
from datetime import datetime
import time
import random
from typing import Dict, List, Optional, Any
import config
from utils.parser import parse_domain, build_wp_api_url


class WordPressAPIError(Exception):
    """Custom exception for WordPress API errors"""
    pass


class WordPressClient:
    """Client for interacting with WordPress REST API"""
    
    def __init__(self):
        """Initialize WordPress client with config settings"""
        self.user_agent = config.useragent
        self.user_path = config.user_path
        self.timeout = config.request_timeout
        
        # Retry settings
        self.retry_policy = config.retry_policy
        self.retry_attempts = config.retry_attempts
        self.retry_delay = config.retry_delay
        
        # Proxy settings
        self.proxy_url = config.proxy_url
        self.proxy_username = config.proxy_username
        self.proxy_password = config.proxy_password
        
        # Delay settings
        self.delay = config.delay
        self.jitter = config.jitter
        
        # Session setup
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': self.user_agent
        })
    
    def _get_proxies(self) -> Optional[Dict[str, str]]:
        """Build proxy dictionary for requests"""
        if not self.proxy_url:
            return None
        
        if self.proxy_username and self.proxy_password:
            # Insert authentication into proxy URL
            if '://' in self.proxy_url:
                protocol, rest = self.proxy_url.split('://', 1)
                proxy = f"{protocol}://{self.proxy_username}:{self.proxy_password}@{rest}"
            else:
                proxy = f"http://{self.proxy_username}:{self.proxy_password}@{self.proxy_url}"
        else:
            proxy = self.proxy_url
        
        return {
            'http': proxy,
            'https': proxy
        }
    
    def _apply_delay(self):
        """Apply delay with jitter between requests"""
        if self.delay > 0:
            jitter_amount = random.uniform(0, self.jitter) if self.jitter > 0 else 0
            total_delay = self.delay + jitter_amount
            time.sleep(total_delay)
    
    def _make_request(self, url: str) -> requests.Response:
        """
        Make HTTP request with retry logic
        
        Args:
            url: URL to request
        
        Returns:
            Response object
        
        Raises:
            WordPressAPIError: If request fails after all retries
        """
        proxies = self._get_proxies()
        last_exception = None
        
        attempts = self.retry_attempts if self.retry_policy else 1
        
        for attempt in range(attempts):
            try:
                response = self.session.get(
                    url,
                    proxies=proxies,
                    timeout=self.timeout,
                    verify=True
                )
                return response
                
            except requests.exceptions.Timeout as e:
                last_exception = e
                if attempt < attempts - 1 and self.retry_policy:
                    time.sleep(self.retry_delay * (2 ** attempt))  # Exponential backoff
                    continue
                    
            except requests.exceptions.ConnectionError as e:
                last_exception = e
                if attempt < attempts - 1 and self.retry_policy:
                    time.sleep(self.retry_delay * (2 ** attempt))
                    continue
                    
            except requests.exceptions.RequestException as e:
                last_exception = e
                if attempt < attempts - 1 and self.retry_policy:
                    time.sleep(self.retry_delay * (2 ** attempt))
                    continue
        
        # If we get here, all attempts failed
        raise WordPressAPIError(f"Request failed after {attempts} attempts: {last_exception}")
    
    def _parse_users(self, data: List[Dict]) -> List[Dict[str, Any]]:
        """
        Parse user data from WordPress API response
        
        Args:
            data: Raw JSON data from API
        
        Returns:
            List of parsed user dictionaries
        """
        parsed_users = []
        
        for user in data:
            # Extract title from yoast_head_json if available
            title = ""
            if user.get('yoast_head_json') and isinstance(user['yoast_head_json'], dict):
                title = user['yoast_head_json'].get('title', '')
            
            parsed_user = {
                'id': user.get('id'),
                'name': user.get('name', ''),
                'url': user.get('url', ''),
                'description': user.get('description', ''),
                'link': user.get('link', ''),
                'slug': user.get('slug', ''),
                'avatar_urls': user.get('avatar_urls', {}),
                'title': title
            }
            
            parsed_users.append(parsed_user)
        
        return parsed_users
    
    def enumerate_users(self, url: str, apply_delay: bool = False) -> Dict[str, Any]:
        """
        Enumerate WordPress users from a given URL or domain
        
        Args:
            url: URL or domain to enumerate
            apply_delay: Whether to apply delay/jitter (for bulk operations)
        
        Returns:
            Dictionary containing:
                - original_url: Input URL
                - attempted_url: Full API URL that was requested
                - status_code: HTTP status code
                - timestamp: UTC timestamp of request
                - success: Boolean indicating if request was successful
                - users: List of parsed user data (if successful)
                - error: Error message (if failed)
        """
        # Apply delay if requested (for bulk operations)
        if apply_delay:
            self._apply_delay()
        
        timestamp = datetime.utcnow().isoformat() + 'Z'
        
        try:
            # Parse the domain from the URL
            domain = parse_domain(url)
            
            # Build the WordPress API URL
            api_url = build_wp_api_url(domain, self.user_path)
            
            # Make the request
            response = self._make_request(api_url)
            
            result = {
                'original_url': url,
                'attempted_url': api_url,
                'status_code': response.status_code,
                'timestamp': timestamp,
                'success': response.status_code == 200
            }
            
            # Parse successful response
            if response.status_code == 200:
                try:
                    users_data = response.json()
                    if isinstance(users_data, list):
                        result['users'] = self._parse_users(users_data)
                    else:
                        result['users'] = []
                        result['error'] = "Unexpected response format - expected list of users"
                except Exception as e:
                    result['users'] = []
                    result['error'] = f"Failed to parse JSON response: {str(e)}"
            else:
                result['error'] = f"HTTP {response.status_code}: {response.reason}"
            
            return result
            
        except ValueError as e:
            # URL parsing error
            return {
                'original_url': url,
                'attempted_url': '',
                'status_code': 0,
                'timestamp': timestamp,
                'success': False,
                'error': f"Invalid URL: {str(e)}"
            }
            
        except WordPressAPIError as e:
            # Request failed
            return {
                'original_url': url,
                'attempted_url': api_url if 'api_url' in locals() else '',
                'status_code': 0,
                'timestamp': timestamp,
                'success': False,
                'error': str(e)
            }
            
        except Exception as e:
            # Unexpected error
            return {
                'original_url': url,
                'attempted_url': api_url if 'api_url' in locals() else '',
                'status_code': 0,
                'timestamp': timestamp,
                'success': False,
                'error': f"Unexpected error: {str(e)}"
            }
    
    def close(self):
        """Close the session"""
        self.session.close()


# Global client instance
wp_client = WordPressClient()
