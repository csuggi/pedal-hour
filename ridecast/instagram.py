"""Publish a carousel or a Story with the Instagram API.

Works with both token types Meta issues:
  - Facebook-style tokens (start with "EAA"; the Unified login / system-user token,
    which never expires) go to graph.facebook.com
  - Instagram Login tokens (start with "IG") go to graph.instagram.com

Flow (Meta's content publishing API):
  1. one container per image:   POST /{ig_user_id}/media  image_url=..., is_carousel_item=true
  2. a carousel container:      POST /{ig_user_id}/media  media_type=CAROUSEL, children=..., caption=...
  3. publish it:                POST /{ig_user_id}/media_publish  creation_id=...
Images must be public JPEG URLs that Meta's servers can download.
"""
from __future__ import annotations

import os
import time

import requests

GRAPH_VERSION = os.environ.get("IG_GRAPH_VERSION", "v25.0")


def base_url(token: str) -> str:
    host = "graph.instagram.com" if token.startswith("IG") else "graph.facebook.com"
    return f"https://{host}/{GRAPH_VERSION}"


class InstagramError(RuntimeError):
    pass


def _check(r: requests.Response) -> dict:
    try:
        data = r.json()
    except ValueError:
        raise InstagramError(f"HTTP {r.status_code}: {r.text[:300]}")
    if r.status_code >= 400 or "error" in data:
        err = data.get("error", data)
        raise InstagramError(f"HTTP {r.status_code}: {err}")
    return data


def _post(path: str, token: str, **params) -> dict:
    return _check(requests.post(f"{base_url(token)}/{path}", data={**params, "access_token": token}, timeout=60))


def _get(path: str, token: str, **params) -> dict:
    return _check(requests.get(f"{base_url(token)}/{path}", params={**params, "access_token": token}, timeout=60))


def _wait_ready(container_id: str, token: str, timeout_s: int = 600) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        status = _get(container_id, token, fields="status_code,status").get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            detail = _get(container_id, token, fields="status")
            raise InstagramError(f"Container {container_id} {status}: {detail}")
        time.sleep(15)
    raise InstagramError(f"Container {container_id} not ready after {timeout_s}s")


def check_image_urls(urls: list[str], attempts: int = 12) -> None:
    """Make sure every image is publicly reachable as a JPEG before asking Meta to fetch it."""
    for url in urls:
        for i in range(attempts):
            try:
                r = requests.head(url, timeout=20, allow_redirects=True)
                ctype = r.headers.get("content-type", "")
                if r.status_code == 200 and "image" in ctype:
                    break
                if r.status_code == 200:
                    raise InstagramError(f"{url} is served as '{ctype}', not an image. Use GitHub Pages or another host.")
            except requests.RequestException:
                pass
            time.sleep(10)
        else:
            raise InstagramError(f"Image not reachable: {url}")


def publish_carousel(image_urls: list[str], caption: str, ig_user_id: str, token: str,
                     location_id: str | None = None) -> str:
    if not 2 <= len(image_urls) <= 10:
        raise InstagramError("A carousel needs 2 to 10 images.")
    children = []
    for url in image_urls:
        c = _post(f"{ig_user_id}/media", token, image_url=url, is_carousel_item="true")
        children.append(c["id"])
    for cid in children:
        _wait_ready(cid, token)
    extra = {"location_id": location_id} if location_id else {}
    carousel = _post(f"{ig_user_id}/media", token, media_type="CAROUSEL",
                     children=",".join(children), caption=caption, **extra)
    _wait_ready(carousel["id"], token)
    published = _post(f"{ig_user_id}/media_publish", token, creation_id=carousel["id"])
    return published["id"]


def publish_story(image_url: str, ig_user_id: str, token: str) -> str:
    c = _post(f"{ig_user_id}/media", token, image_url=image_url, media_type="STORIES")
    _wait_ready(c["id"], token)
    published = _post(f"{ig_user_id}/media_publish", token, creation_id=c["id"])
    return published["id"]


def publish_reel(video_path: str, caption: str, ig_user_id: str, token: str,
                 location_id: str | None = None) -> str:
    """Upload a local MP4 as a Reel (resumable upload: no public video URL needed)."""
    extra = {"location_id": location_id} if location_id else {}
    c = _post(f"{ig_user_id}/media", token, media_type="REELS", upload_type="resumable",
              caption=caption, share_to_feed="true", **extra)
    data = open(video_path, "rb").read()
    upload = c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{GRAPH_VERSION}/{c['id']}"
    r = requests.post(upload, data=data, timeout=300, headers={
        "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(data))})
    _check(r)
    _wait_ready(c["id"], token)
    published = _post(f"{ig_user_id}/media_publish", token, creation_id=c["id"])
    return published["id"]


def delete_media(media_id: str, token: str) -> None:
    """Delete one of the account's posts (used to swap the morning post for the 1pm update)."""
    _check(requests.delete(f"{base_url(token)}/{media_id}", params={"access_token": token}, timeout=60))
