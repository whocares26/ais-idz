import argparse
import os

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.db import accounts, engine, sources
from app.security import digest, hasher


def required(name):
    value = os.environ.get(name, "")
    if not 12 <= len(value) <= 128:
        raise SystemExit(f"Настройте {name} (12–128 символов)")
    return value


def demo_password(role):
    value = os.environ.get(f"{role}_PASSWORD", "")
    if not 1 <= len(value) <= 128:
        raise SystemExit(f"Настройте {role}_PASSWORD")
    return value


def seed_accounts(conn):
    for login, role in (("admin", "ADMIN"), ("analyst", "ANALYST")):
        conn.execute(insert(accounts).values(
            login=login, role=role, password_hash=hasher.hash(demo_password(role)),
        ).on_conflict_do_nothing(index_elements=[accounts.c.login]))


def configure_portable():
    with engine.begin() as conn:
        pending = conn.execute(select(sources).where(
            sources.c.key_hash.startswith("portable-unconfigured-"),
        ).with_for_update()).mappings().all()
        if not pending:
            return
        keys = {
            "Тендерный имитатор · история": required("SOURCE_KEY"),
            "Тендерный сервис · браузер": required("LIVE_SOURCE_KEY"),
        }
        for source in pending:
            key = keys.get(source["name"])
            if key is not None:
                conn.execute(update(sources).where(sources.c.id == source["id"]).values(key_hash=digest(key)))
        seed_accounts(conn)
    print("Учебные учётные записи и источники настроены локальными секретами.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["seed", "source", "portable"])
    parser.add_argument("--name", default="Тендерный имитатор · история")
    parser.add_argument("--historical", action="store_true")
    args = parser.parse_args()
    if args.command == "portable":
        configure_portable()
        return
    key = required("SOURCE_KEY" if args.command == "seed" or args.historical else "LIVE_SOURCE_KEY")
    with engine.begin() as conn:
        if args.command == "seed":
            seed_accounts(conn)
        conn.execute(insert(sources).values(
            name=args.name, key_hash=digest(key), historical=args.command == "seed" or args.historical,
        ).on_conflict_do_nothing(index_elements=[sources.c.name]))
    print("Учётные записи и/или источник готовы.")


if __name__ == "__main__":
    main()
