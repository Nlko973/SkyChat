import uvicorn

from .config import get_settings


if __name__ == "__main__":
    settings = get_settings()
    uvicorn.run("skychat.app:app", host=settings.host, port=settings.port, log_level=settings.log_level.lower())

