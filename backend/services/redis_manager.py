from redis.asyncio import Redis
from backend.config import REDIS_URL

class RedisManager:
    def __init__(self):
        self.redis = Redis.from_url(REDIS_URL, decode_responses=True)

    async def add_or_update_score(self, leaderboard_name: str, user_id: str, score: float):
        """ZADD a user's score to a sorted set leaderboard."""
        await self.redis.zadd(leaderboard_name, {user_id: score})

    async def get_top_users(self, leaderboard_name: str, limit: int = 10):
        """ZREVRANGE to get top users from a sorted set."""
        return await self.redis.zrevrange(leaderboard_name, 0, limit - 1, withscores=True)

    async def publish_event(self, channel: str, message: str):
        """Pub/sub publish to a channel."""
        await self.redis.publish(channel, message)

    async def close(self):
        await self.redis.close()

# Singleton instance
redis_client = RedisManager()
