"""ReLoop entry point.

    .\.venv\Scripts\python.exe app.py          ->  http://127.0.0.1:5000
"""
import os

from reloop import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG") == "1")
