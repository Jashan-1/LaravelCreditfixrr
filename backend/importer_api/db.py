# import os
# from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
# from dotenv import load_dotenv

# # Load environment variables from .env file
# load_dotenv()

# # --- Database Connection Details ---
# # From your 'weathered_forge db .png' image and .env file
# DB_USER = "weathered_rome_v2"
# DB_PASSWORD = os.getenv("FORGE_V2_DB_PASSWORD")
# DB_HOST = "127.0.0.1"  # The app connects to localhost (running on the same server)
# DB_PORT = "5432"
# DB_NAME = "forge_v2"

# if not DB_PASSWORD:
#     raise ValueError("FORGE_V2_DB_PASSWORD not set in .env file. Please set it.")

# # The connection string for asyncpg
# DATABASE_URL = f"postgresql+asyncpg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

# # --- SQLAlchemy Engine and Session ---

# # Create one engine for the entire application
# # echo=True will log all SQL queries, which is useful for debugging
# async_engine = create_async_engine(DATABASE_URL, echo=True)

# # Create a single sessionmaker factory
# AsyncSessionFactory = async_sessionmaker(
#     bind=async_engine,
#     expire_on_commit=False,  # Important for async
#     class_=AsyncSession
# )

# async def get_session() -> AsyncSession:
#     """
#     FastAPI dependency to get an async session.
#     Ensures the session is always closed, even if errors occur.
#     """
#     async with AsyncSessionFactory() as session:
#         try:
#             yield session
#         except Exception:
#             await session.rollback()
#             raise
#         finally:
#             await session.close()


import os
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# --- Database Connection Details ---
DB_USER = "weathered_rome_v2"
DB_PASSWORD = os.getenv("FORGE_V2_DB_PASSWORD")
DB_HOST = "127.0.0.1"
DB_PORT = "5432"
DB_NAME = "forge_v2"

if not DB_PASSWORD:
    raise ValueError("FORGE_V2_DB_PASSWORD not set in .env file. Please set it.")

# The connection string for asyncpg with increased timeout
DATABASE_URL = f"postgresql+asyncpg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

# --- SQLAlchemy Engine and Session ---

# Create engine with increased timeouts
async_engine = create_async_engine(
    DATABASE_URL,
    echo=True,
    pool_pre_ping=True,          # detect stale conns
    pool_recycle=1800,           # recycle every 30 min
    pool_size=20,                # more parallel LLM calls
    max_overflow=30,
    connect_args={
        "timeout": 60,           # ← 5 min to open socket
        "command_timeout": 120,   # ← 5 min for any single query
        "server_settings": {
            "jit": "off",   
            "statement_timeout": "120000"  # ← Add PostgreSQL-level timeout (60 sec)       # small speed-up for big inserts
        }
    }
)

# Create a single sessionmaker factory
AsyncSessionFactory = async_sessionmaker(
    bind=async_engine,
    expire_on_commit=False,
    class_=AsyncSession
)

async def get_session() -> AsyncSession:
    """
    FastAPI dependency to get an async session.
    Ensures the session is always closed, even if errors occur.
    """
    async with AsyncSessionFactory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()