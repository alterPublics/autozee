import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from autozee.config import settings
from autozee.database import Base, get_db
from autozee.main import app

TEST_DB_URL = "sqlite+aiosqlite://"  # in-memory
TEST_API_KEY = settings.api_key  # use whatever key was generated at import time

# Ensure a valid Fernet key is set for tests
settings.credential_encryption_key = Fernet.generate_key().decode()
# Reset cached fernet so it uses the test key
import autozee.crypto as _crypto
_crypto._fernet = None

engine = create_async_engine(TEST_DB_URL, echo=False)
test_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _override_get_db():
    async with test_session() as session:
        yield session


app.dependency_overrides[get_db] = _override_get_db


@pytest.fixture(autouse=True)
async def setup_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
def api_key():
    """The API key used for test requests."""
    return TEST_API_KEY


@pytest.fixture
def auth_headers(api_key):
    """Headers dict with valid API key."""
    return {"X-API-Key": api_key}


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
