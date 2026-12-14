"""
Django LiveView
Real-time server-rendered interfaces for Django using WebSockets

This setup.py is maintained for backwards compatibility with older pip versions.
The canonical build configuration is in pyproject.toml.
"""

from pathlib import Path

from setuptools import setup

# Read the version from pyproject.toml or define it here
__version__ = "3.0.0"

setup(
    name="django-liveview",
    version=__version__,
    description="Real-time server-rendered interfaces for Django using WebSockets",
    long_description=Path("README.md").read_text(encoding="utf-8"),
    long_description_content_type="text/markdown",
    author="Andros Fenollosa",
    author_email="andros@fenollosa.email",
    url="https://github.com/Django-LiveView/liveview",
    license="MIT",
    packages=["liveview"],
    include_package_data=True,
    install_requires=[
        "django>=4.2",
    ],
    extras_require={
        "channels": [
            "channels>=4.0.0",
            "channels-redis>=4.0.0",
            # redis-py 8 sets a 5 s socket timeout that breaks channels-redis 4.3
            "redis<8",
        ],
        "realtime": [
            "django-asgi-realtime[server]>=0.9.0; python_version >= '3.12'",
        ],
        "dev": [
            "channels>=4.0.0",
            "channels-redis>=4.0.0",
            "redis<8",
            "pytest>=7.0.0",
            "pytest-django>=4.5.0",
            "pytest-asyncio>=0.21.0",
            "daphne>=4.0.0",
            "ruff>=0.16.0",
            "pre-commit>=4.0.0",
            "mypy>=1.0.0",
            "django-stubs>=5.0.0",
            "types-setuptools>=84.0.0",
            "types-channels>=4.3.0",
            # The realtime transport tests (skipped before Python 3.12)
            "django-asgi-realtime>=0.9.0; python_version >= '3.12'",
        ],
    },
    python_requires=">=3.10",
    classifiers=[
        "Development Status :: 5 - Production/Stable",
        "Environment :: Web Environment",
        "Framework :: Django",
        "Framework :: Django :: 4.2",
        "Framework :: Django :: 5.0",
        "Framework :: Django :: 5.1",
        "Framework :: Django :: 5.2",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Programming Language :: Python",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "Programming Language :: JavaScript",
        "Topic :: Internet :: WWW/HTTP",
        "Topic :: Internet :: WWW/HTTP :: Dynamic Content",
        "Topic :: Software Development :: Libraries :: Application Frameworks",
        "Topic :: Software Development :: Libraries :: Python Modules",
    ],
    keywords="django liveview websockets realtime stimulus channels",
    project_urls={
        "Homepage": "https://django-liveview.andros.dev/",
        "Documentation": "https://django-liveview.andros.dev/",
        "Repository": "https://github.com/Django-LiveView/liveview",
        "Issues": "https://github.com/Django-LiveView/liveview/issues",
    },
)
