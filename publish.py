"""Post an already-rendered folder to Instagram.

    python publish.py build/today                     # morning carousel: slide_*.jpg + caption.txt
    python publish.py build/story                     # Story: story.jpg
    python publish.py build/update --replace-morning  # 1pm carousel replacing the morning post
                                                      # (see replace_morning_post in routes.yaml)
    python publish.py build/reel                      # Reel: reel.mp4 + caption.txt (uploaded directly)

Environment:
    IG_USER_ID        your Instagram professional account id
    IG_ACCESS_TOKEN   Instagram API token
    IMAGE_BASE_URL    public URL where this folder's images can be downloaded, e.g.
                      https://raw.githubusercontent.com/<you>/<repo>/media/posts/2026-12-13

Carousel ids are kept in data/posts.json (committed by the workflow), so the
1pm run knows which morning post to replace.
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from ridecast import instagram, model

ROOT = Path(__file__).resolve().parent
POSTS = ROOT / "data" / "posts.json"


def config() -> dict:
    return yaml.safe_load((ROOT / "routes.yaml").read_text())


def location_id() -> str | None:
    return str(config().get("location_id") or "") or None


def today() -> str:
    return datetime.now(ZoneInfo(config().get("timezone", "America/Vancouver"))).date().isoformat()


def record(kind: str, media_id: str) -> None:
    posts = json.loads(POSTS.read_text()) if POSTS.exists() else {}
    posts.setdefault(today(), {})[kind] = media_id
    POSTS.parent.mkdir(parents=True, exist_ok=True)
    POSTS.write_text(json.dumps(dict(sorted(posts.items())[-60:]), indent=1) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?", default="build/today")
    ap.add_argument("--kind", help="what this post is (morning, commute, midday-story, update, reel): "
                    "skip it if that kind already went out today, so a late or doubled trigger can't post twice")
    ap.add_argument("--replace-morning", action="store_true",
                    help="after posting, delete today's morning carousel (if replace_morning_post is on)")
    args = ap.parse_args()
    folder = Path(args.folder)
    user, token = os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"]
    if args.kind in ("morning", "update", "reel") and config().get("feed_posts", True) is False:
        print(f"feed_posts is off in routes.yaml: not posting the {args.kind} to the feed (Stories still go out).")
        return 0
    if args.kind and not os.environ.get("FORCE_POST"):
        done = (json.loads(POSTS.read_text()) if POSTS.exists() else {}).get(today(), {})
        if args.kind in done:
            print(f"Already posted today's {args.kind} (media id {done[args.kind]}); skipping.")
            return 0

    if (folder / "reel.mp4").exists():
        media_id = instagram.publish_reel(str(folder / "reel.mp4"), (folder / "caption.txt").read_text(),
                                          user, token, location_id())
        print(f"Published Reel, Instagram media id {media_id}")
        if args.kind:
            record(args.kind, media_id)
        return 0

    base = os.environ["IMAGE_BASE_URL"].rstrip("/")
    if (folder / "story.jpg").exists():
        url = f"{base}/story.jpg"
        instagram.check_image_urls([url])
        media_id = instagram.publish_story(url, user, token)
        print(f"Published Story, Instagram media id {media_id}")
        if args.kind:
            record(args.kind, media_id)
        return 0

    mode = model.replace_mode(config())
    if args.replace_morning and mode == "story_only":
        print("replace_morning_post is story_only: the 1pm Story is the update; no second feed post today.")
        return 0
    if args.replace_morning and mode == "if_changed" and (folder / "changed.json").exists():
        info = json.loads((folder / "changed.json").read_text())
        if not info["changed"]:
            print(f"Forecast hasn't changed much since the morning ({info['reason']}); keeping the morning post.")
            return 0
        print(f"Forecast changed since the morning: {info['reason']}")

    slides = sorted(folder.glob("slide_*.jpg"))
    caption = (folder / "caption.txt").read_text()
    urls = [f"{base}/{p.name}" for p in slides]
    print(f"Checking {len(urls)} image URLs...")
    instagram.check_image_urls(urls)
    media_id = instagram.publish_carousel(urls, caption, user, token, location_id())
    print(f"Published carousel, Instagram media id {media_id}")
    record(args.kind or ("update" if args.replace_morning else "morning"), media_id)

    if args.replace_morning and mode != "never":
        old = json.loads(POSTS.read_text()).get(today(), {}).get("morning")
        if not old:
            print("No morning post recorded for today; nothing to replace.")
            return 0
        try:
            instagram.delete_media(old, token)
            print(f"Deleted the morning post {old}")
        except instagram.InstagramError as e:
            # The update is already up; keeping both posts is better than failing the run.
            print(f"::warning::Couldn't delete the morning post {old}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
