"""
URL Parser utility for extracting base domains from various URL formats
"""

from urllib.parse import urlparse
import re


def parse_domain(url: str) -> str:
    """
    Extract the base domain from a URL or domain string.
    
    Handles:
    - URLs with protocols (http://, https://)
    - URLs without protocols
    - Subdomains (e.g., blog.example.com)
    - Strips paths, query parameters, and fragments
    
    Args:
        url: URL or domain string to parse
    
    Returns:
        Sanitized domain name (e.g., "example.com" or "blog.example.com")
    
    Raises:
        ValueError: If the URL is invalid or cannot be parsed
    
    Examples:
        >>> parse_domain("https://example.com/path")
        'example.com'
        >>> parse_domain("blog.example.com")
        'blog.example.com'
        >>> parse_domain("https://blog.example.com/path?query=1#fragment")
        'blog.example.com'
    """
    if not url or not isinstance(url, str):
        raise ValueError("URL must be a non-empty string")
    
    # Remove leading/trailing whitespace
    url = url.strip()
    
    # If the URL doesn't have a protocol, add one for parsing
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url
    
    # Parse the URL
    try:
        parsed = urlparse(url)
    except Exception as e:
        raise ValueError(f"Invalid URL format: {e}")
    
    # Extract the domain (netloc)
    domain = parsed.netloc
    
    if not domain:
        raise ValueError("Could not extract domain from URL")
    
    # Remove port number if present
    if ':' in domain:
        domain = domain.split(':')[0]
    
    # Remove username/password if present (e.g., user:pass@domain.com)
    if '@' in domain:
        domain = domain.split('@')[1]
    
    # Basic validation - domain should have at least one dot and valid characters
    if '.' not in domain:
        raise ValueError("Invalid domain format - must contain at least one dot")
    
    # Check for valid domain characters
    domain_pattern = r'^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*$'
    if not re.match(domain_pattern, domain):
        raise ValueError("Invalid domain format - contains invalid characters")
    
    return domain.lower()


def build_wp_api_url(domain: str, user_path: str) -> str:
    """
    Build the complete WordPress API URL from domain and user path.
    
    Args:
        domain: Base domain (e.g., "example.com")
        user_path: WordPress API path (e.g., "wp-json/wp/v2/users")
    
    Returns:
        Complete URL (e.g., "https://example.com/wp-json/wp/v2/users")
    """
    # Ensure domain doesn't have protocol
    domain = domain.replace('http://', '').replace('https://', '')
    
    # Ensure user_path doesn't start with slash
    user_path = user_path.lstrip('/')
    
    # Build URL
    return f"https://{domain}/{user_path}"


def validate_url_list(urls: list) -> tuple[list, list]:
    """
    Validate a list of URLs and separate valid from invalid.
    
    Args:
        urls: List of URL strings to validate
    
    Returns:
        Tuple of (valid_urls, invalid_urls_with_errors)
        invalid_urls_with_errors is a list of dicts with 'url' and 'error' keys
    """
    valid = []
    invalid = []
    
    for url in urls:
        try:
            domain = parse_domain(url)
            valid.append(url)
        except Exception as e:
            invalid.append({
                'url': url,
                'error': str(e)
            })
    
    return valid, invalid
