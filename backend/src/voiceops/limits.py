"""Request limits, counted in Redis so that every copy of the API shares the same count."""
import logging

import redis
from fastapi import HTTPException, Request

from voiceops.auth import Customer
from voiceops.settings import settings

PREFIX = "limit"
log = logging.getLogger("voiceops")
counter = redis.Redis.from_url(settings.redis_url, socket_timeout=1, socket_connect_timeout=2)


def check_limit(name, limit, seconds):
    """Count this request. Refuse it if there were more than `limit` in the current time window."""
    key = f"{PREFIX}:{name}"
    try:
        # Both commands run as one step. The key deletes itself when the window ends.
        with counter.pipeline(transaction=True) as steps:
            steps.set(key, 0, ex=seconds, nx=True)
            steps.incr(key)
            steps.ttl(key)
            _, used, seconds_left = steps.execute()
    except redis.RedisError as error:
        # If Redis is down, customers can still use the store. We lose the limits, not the service.
        log.warning("Redis is not available, so limits are off: %s", type(error).__name__)
        return
    if used > limit:
        wait = max(seconds_left, 1)
        raise HTTPException(429, f"Too many requests. Please try again in {wait} seconds.", headers={"Retry-After": str(wait)})


def limit_chat(customer: Customer):
    check_limit(f"chat:{customer['id']}", settings.chats_per_minute, 60)


def limit_login(request: Request, username):
    """Slow down password guessing: few tries for one username, more for one address."""
    address = request.client.host if request.client else "unknown"
    check_limit(f"login:{address}", settings.logins_per_minute * 5, 60)
    check_limit(f"login:{address}:{username.lower()}", settings.logins_per_minute, 60)
