import asyncpg
from config import DATABASE_URL

pool = None

# One row per participant; the partial index below keeps score lookups efficient.
RANKING = """
    SELECT p.user_id, p.name, p.username, p.phone,
           COUNT(i.user_id) AS score
    FROM participants p
    LEFT JOIN participants i
      ON i.contest_id = p.contest_id
     AND i.invited_by = p.user_id
     AND i.counted = TRUE
    WHERE p.contest_id = $1
    GROUP BY p.contest_id, p.user_id
    ORDER BY score DESC, MAX(i.counted_at) ASC NULLS LAST, p.joined_at ASC
"""


async def init_db():
    global pool
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is missing. Add it to your .env file.")

    # Supabase transaction poolers commonly require statement_cache_size=0.
    # Keep the pool small so the bot does not consume too many DB connections.
    pool = await asyncpg.create_pool(
        DATABASE_URL,
        min_size=1,
        max_size=5,
        command_timeout=30,
        timeout=30,
        statement_cache_size=0,
    )
    try:
        async with pool.acquire() as conn:
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id BIGINT PRIMARY KEY,
                    first_name TEXT,
                    last_name TEXT,
                    referred_by BIGINT,
                    score INTEGER DEFAULT 0,
                    has_joined BOOLEAN DEFAULT FALSE
                );

                CREATE TABLE IF NOT EXISTS contests (
                    id SERIAL PRIMARY KEY,
                    status TEXT NOT NULL DEFAULT 'active',
                    started_at TIMESTAMPTZ DEFAULT now()
                );

                CREATE TABLE IF NOT EXISTS participants (
                    contest_id INTEGER NOT NULL REFERENCES contests(id),
                    user_id BIGINT NOT NULL,
                    name TEXT,
                    username TEXT,
                    phone TEXT,
                    invited_by BIGINT,
                    counted BOOLEAN NOT NULL DEFAULT FALSE,
                    counted_at TIMESTAMPTZ,
                    joined_at TIMESTAMPTZ DEFAULT now(),
                    PRIMARY KEY (contest_id, user_id)
                );

                CREATE INDEX IF NOT EXISTS participants_referral_score_idx
                    ON participants (contest_id, invited_by)
                    WHERE counted = TRUE AND invited_by IS NOT NULL;

                CREATE INDEX IF NOT EXISTS participants_counted_idx
                    ON participants (contest_id, user_id)
                    WHERE counted = TRUE;

                ALTER TABLE users ENABLE ROW LEVEL SECURITY;
                ALTER TABLE contests ENABLE ROW LEVEL SECURITY;
                ALTER TABLE participants ENABLE ROW LEVEL SECURITY;
            """)
    except Exception:
        await pool.close()
        pool = None
        raise


async def close_db():
    global pool
    if pool is not None:
        await pool.close()
        pool = None


async def save_user(user):
    await pool.execute(
        "INSERT INTO users (user_id, first_name, last_name) VALUES ($1, $2, $3) "
        "ON CONFLICT (user_id) DO NOTHING",
        user.id, user.first_name or "", user.last_name or "",
    )


async def all_user_ids():
    rows = await pool.fetch("SELECT user_id FROM users ORDER BY user_id")
    return [r["user_id"] for r in rows]


async def last_contest():
    """Latest contest, or None. Status: active / closing / stopped."""
    return await pool.fetchrow(
        "SELECT id, status FROM contests ORDER BY id DESC LIMIT 1"
    )


async def start_contest():
    # Admin-only action; the transaction prevents two simultaneous starts.
    async with pool.acquire() as conn:
        async with conn.transaction():
            last = await conn.fetchrow(
                "SELECT id, status FROM contests ORDER BY id DESC LIMIT 1 FOR UPDATE"
            )
            if last and last["status"] != "stopped":
                return False
            await conn.execute("INSERT INTO contests DEFAULT VALUES")
            return True


async def set_status(contest_id, status):
    await pool.execute(
        "UPDATE contests SET status = $2 WHERE id = $1", contest_id, status
    )


async def get_participant(contest_id, user_id):
    return await pool.fetchrow(
        "SELECT * FROM participants WHERE contest_id = $1 AND user_id = $2",
        contest_id, user_id,
    )


async def add_participant(contest_id, user, invited_by):
    """Save inviter only on first insert, and only if inviter is a participant."""
    await pool.execute("""
        INSERT INTO participants (contest_id, user_id, name, username, invited_by)
        VALUES ($1, $2, $3, $4,
            (SELECT user_id FROM participants
             WHERE contest_id = $1 AND user_id = $5 AND user_id <> $2))
        ON CONFLICT (contest_id, user_id)
        DO UPDATE SET name = EXCLUDED.name, username = EXCLUDED.username
    """, contest_id, user.id, user.full_name, user.username, invited_by)


async def set_phone(contest_id, user_id, phone):
    await pool.execute(
        "UPDATE participants SET phone = $3 WHERE contest_id = $1 AND user_id = $2",
        contest_id, user_id, phone,
    )


async def set_counted(contest_id, user_id, counted):
    """Change a referral score once; return inviter ID only when state changed."""
    allowed = ["active"] if counted else ["active", "closing"]
    return await pool.fetchval("""
        UPDATE participants p
        SET counted = $3,
            counted_at = CASE WHEN $3 THEN clock_timestamp() ELSE NULL END
        FROM contests c
        WHERE c.id = p.contest_id
          AND c.status = ANY($4::text[])
          AND p.contest_id = $1
          AND p.user_id = $2
          AND p.invited_by IS NOT NULL
          AND p.counted <> $3
        RETURNING p.invited_by
    """, contest_id, user_id, counted, allowed)


async def counted_ids(contest_id):
    rows = await pool.fetch(
        "SELECT user_id FROM participants WHERE contest_id = $1 AND counted = TRUE",
        contest_id,
    )
    return [r["user_id"] for r in rows]


async def ranking(contest_id):
    return await pool.fetch(RANKING, contest_id)


async def score_of(contest_id, user_id):
    return await pool.fetchval(
        "SELECT COUNT(*) FROM participants "
        "WHERE contest_id = $1 AND invited_by = $2 AND counted = TRUE",
        contest_id, user_id,
    )
