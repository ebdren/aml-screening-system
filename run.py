"""Starts the demo on this computer only and opens the browser."""
import threading, webbrowser
import uvicorn
from app.main import create_app

if __name__ == "__main__":
    print("Loading the lists, about 20 seconds the first time ...")
    app = create_app()
    print("AML Screening Demo: http://127.0.0.1:8000   (Ctrl+C to stop)")
    threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:8000")).start()
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
