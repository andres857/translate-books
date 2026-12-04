"""Create local PostgreSQL credentials once without printing or overwriting them."""

import os
import secrets
from pathlib import Path


def create_credentials(path: Path) -> None:
    password = secrets.token_urlsafe(32)
    content = ("POSTGRES_USER=translate\nPOSTGRES_DB=translate\n"
               f"POSTGRES_PASSWORD={password}\nPGPASSWORD={password}\n")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(content)


if __name__ == "__main__":
    create_credentials(Path("/data/postgres.env"))
    print("PostgreSQL credentials created in /data/postgres.env")
