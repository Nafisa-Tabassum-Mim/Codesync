import argparse
import asyncio

from app import models
from app.core.database import SessionLocal, engine
from app.services.room_expiration import cleanup_inactive_rooms


async def run(args):
    async with SessionLocal() as db:
        rooms = await cleanup_inactive_rooms(
            db,
            inactive_days=args.days,
            apply=args.apply,
            only_slug=args.slug,
        )
    if not rooms:
        print("No matching inactive rooms.")
    else:
        for room_id, slug, last_active in rooms:
            print(f"{room_id} | {slug} | last active: {last_active}")
        print(f"{'Deleted' if args.apply else 'Preview'}: {len(rooms)} room(s)")
    await engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--slug")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm")
    args = parser.parse_args()

    if args.apply and (not args.slug or args.confirm != "DELETE"):
        parser.error("To delete, specify --slug ROOM_SLUG --apply --confirm DELETE")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
