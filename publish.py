"""Post an already-rendered folder of slides to Instagram as a carousel.

    python publish.py build/today     # carousel: slide_*.jpg + caption.txt
    python publish.py build/story     # Story: story.jpg

Environment:
    IG_USER_ID        your Instagram professional account id
    IG_ACCESS_TOKEN   long-lived Instagram API token
    IMAGE_BASE_URL    public URL where this folder's slides can be downloaded, e.g.
                      https://raw.githubusercontent.com/<you>/<repo>/media/posts/2026-12-13
"""
import os
import sys
from pathlib import Path

from ridecast import instagram


def main() -> int:
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else "build/today")
    base = os.environ["IMAGE_BASE_URL"].rstrip("/")
    if (folder / "story.jpg").exists():
        url = f"{base}/story.jpg"
        instagram.check_image_urls([url])
        media_id = instagram.publish_story(url, os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"])
        print(f"Published Story, Instagram media id {media_id}")
        return 0
    slides = sorted(folder.glob("slide_*.jpg"))
    caption = (folder / "caption.txt").read_text()
    urls = [f"{base}/{p.name}" for p in slides]
    print(f"Checking {len(urls)} image URLs...")
    instagram.check_image_urls(urls)
    media_id = instagram.publish_carousel(urls, caption, os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"])
    print(f"Published carousel, Instagram media id {media_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
