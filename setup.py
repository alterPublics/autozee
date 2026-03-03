from setuptools import setup, find_packages

setup(
    name="autozee",
    version="0.1.0",
    description="Automated Zeeschuimer-style social media data collection",
    python_requires=">=3.11",
    packages=find_packages(),
    install_requires=[
        "fastapi>=0.115,<1",
        "uvicorn[standard]>=0.34,<1",
        "celery[redis]>=5.4,<6",
        "redis>=5,<6",
        "sqlalchemy>=2.0,<3",
        "aiosqlite>=0.20,<1",
        "pydantic>=2.0,<3",
        "pydantic-settings>=2.0,<3",
        "playwright>=1.49,<2",
        "cryptography>=44,<45",
        "httpx>=0.28,<1",
    ],
    extras_require={
        "dev": [
            "pytest>=8,<9",
            "pytest-asyncio>=0.24,<1",
            "httpx>=0.28,<1",
        ],
    },
)
