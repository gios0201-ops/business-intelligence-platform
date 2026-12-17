"""Generate secrets once, without printing them or replacing an existing environment."""

import os
import secrets
from pathlib import Path


def main() -> None:
    env = Path(__file__).with_name(".env")
    try:
        fd = os.open(env, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        print("Файл .env уже существует. Значения сохранены.")
        return
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(f"DB_PASSWORD={secrets.token_hex(24)}\nOTP_SECRET={secrets.token_hex(32)}\n")
    print("Готово. Запустите docker compose up --build -d --wait")


if __name__ == "__main__":
    main()
