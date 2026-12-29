"""Starts the server with the address from PULSE_HOST and PULSE_PORT (default 127.0.0.1:8000). On a laptop, start.bat does the same."""
import settings

if __name__ == "__main__":
    settings.check(settings.HOST)
    import uvicorn
    uvicorn.run("app:app", host=settings.HOST, port=settings.PORT, workers=1)
