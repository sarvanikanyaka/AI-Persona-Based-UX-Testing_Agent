"""Start Fieldtest:  python run.py   then open http://127.0.0.1:8000"""
import os
import sys

import uvicorn

if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    port = int(os.environ.get("PORT", "8000"))
    print(f"\n  Fieldtest is running at http://127.0.0.1:{port}\n  Demo shop: http://127.0.0.1:{port}/demo/v1/\n")
    uvicorn.run("fieldtest.server:app", host="127.0.0.1", port=port, log_level="warning")
