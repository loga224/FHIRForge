import os

import uvicorn
from dotenv import load_dotenv

if __name__ == "__main__":
    load_dotenv()
    uvicorn.run("forge.main:app", host="127.0.0.1",
                port=int(os.getenv("FORGE_HTTP_PORT", "8000")), access_log=False)
