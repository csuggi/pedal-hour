"""Offline test of the Instagram publishing sequence with a fake Graph API."""
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ridecast import instagram  # noqa: E402


class Resp:
    def __init__(self, data, status=200, headers=None):
        self._d, self.status_code, self.headers, self.text = data, status, headers or {}, str(data)

    def json(self):
        return self._d


def test_carousel_sequence():
    calls = []

    def fake_post(url, data=None, timeout=None):
        calls.append(("POST", url.split("/", 4)[-1], dict(data)))
        if url.endswith("/media_publish"):
            return Resp({"id": "PUBLISHED_1"})
        if data.get("media_type") == "CAROUSEL":
            assert data["children"] == "c0,c1,c2"
            return Resp({"id": "carousel"})
        assert data["is_carousel_item"] == "true"
        return Resp({"id": f"c{sum(1 for c in calls if 'is_carousel_item' in c[2]) - 1}"})

    def fake_get(url, params=None, timeout=None):
        calls.append(("GET", url.split("/", 4)[-1], dict(params)))
        return Resp({"status_code": "FINISHED", "id": "x"})

    with mock.patch.object(instagram.requests, "post", fake_post), \
         mock.patch.object(instagram.requests, "get", fake_get), \
         mock.patch.object(instagram.time, "sleep", lambda s: None):
        mid = instagram.publish_carousel([f"https://x/{i}.jpg" for i in range(3)], "hi", "123", "TOKEN")
    assert mid == "PUBLISHED_1"
    assert [c[0] for c in calls].count("POST") == 5  # 3 items + carousel + publish
    assert calls[-1][1].endswith("123/media_publish") and calls[-1][2]["creation_id"] == "carousel"


def test_story_sequence():
    calls = []

    def fake_post(url, data=None, timeout=None):
        calls.append((url.split("/", 4)[-1], dict(data)))
        if url.endswith("/media_publish"):
            return Resp({"id": "STORY_1"})
        assert data["media_type"] == "STORIES" and data["image_url"] == "https://x/story.jpg"
        return Resp({"id": "s0"})

    with mock.patch.object(instagram.requests, "post", fake_post), \
         mock.patch.object(instagram.requests, "get", lambda *a, **k: Resp({"status_code": "FINISHED"})), \
         mock.patch.object(instagram.time, "sleep", lambda s: None):
        assert instagram.publish_story("https://x/story.jpg", "123", "TOKEN") == "STORY_1"
    assert calls[-1][1]["creation_id"] == "s0"


def test_reel_resumable_upload(tmp_path):
    video = tmp_path / "reel.mp4"
    video.write_bytes(b"0123456789")
    calls = []

    def fake_post(url, data=None, timeout=None, headers=None):
        calls.append((url, data, headers))
        if url.endswith("/media_publish"):
            return Resp({"id": "REEL_1"})
        if url.startswith("https://rupload.facebook.com/"):
            assert data == b"0123456789"
            assert headers["file_size"] == "10" and headers["offset"] == "0"
            assert headers["Authorization"] == "OAuth EAAtoken"
            return Resp({"success": True})
        assert data["media_type"] == "REELS" and data["upload_type"] == "resumable"
        assert data["location_id"] == "999"
        return Resp({"id": "r0", "uri": "https://rupload.facebook.com/ig-api-upload/v25.0/r0"})

    with mock.patch.object(instagram.requests, "post", fake_post), \
         mock.patch.object(instagram.requests, "get", lambda *a, **k: Resp({"status_code": "FINISHED"})), \
         mock.patch.object(instagram.time, "sleep", lambda s: None):
        assert instagram.publish_reel(str(video), "cap", "123", "EAAtoken", "999") == "REEL_1"
    assert [c[0].rsplit("/", 1)[-1] for c in calls] == ["media", "r0", "media_publish"]


def test_carousel_location_tag():
    seen = {}

    def fake_post(url, data=None, timeout=None):
        if data.get("media_type") == "CAROUSEL":
            seen.update(data)
        return Resp({"id": "x"})

    with mock.patch.object(instagram.requests, "post", fake_post), \
         mock.patch.object(instagram.requests, "get", lambda *a, **k: Resp({"status_code": "FINISHED"})), \
         mock.patch.object(instagram.time, "sleep", lambda s: None):
        instagram.publish_carousel(["https://x/a.jpg", "https://x/b.jpg"], "c", "1", "t", location_id="42")
    assert seen["location_id"] == "42"


def test_update_replaces_morning_post(tmp_path, monkeypatch):
    import json
    import publish
    monkeypatch.setattr(publish, "POSTS", tmp_path / "posts.json")
    publish.POSTS.write_text(json.dumps({publish.today(): {"morning": "M1"}}))
    for k, v in dict(IG_USER_ID="1", IG_ACCESS_TOKEN="EAAx", IMAGE_BASE_URL="https://x").items():
        monkeypatch.setenv(k, v)
    folder = tmp_path / "update"
    folder.mkdir()
    (folder / "slide_01.jpg").write_bytes(b"x")
    (folder / "slide_02.jpg").write_bytes(b"x")
    (folder / "caption.txt").write_text("c")
    deleted = []
    monkeypatch.setattr(instagram, "check_image_urls", lambda u: None)
    monkeypatch.setattr(instagram, "publish_carousel", lambda *a, **k: "U1")
    monkeypatch.setattr(instagram, "delete_media", lambda i, t: deleted.append(i))
    monkeypatch.setattr(sys, "argv", ["publish.py", str(folder), "--replace-morning"])

    # story_only: the 1pm run posts no carousel and deletes nothing
    monkeypatch.setattr(publish, "config", lambda: {"replace_morning_post": "story_only"})
    monkeypatch.setattr(instagram, "publish_carousel", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    assert publish.main() == 0
    assert deleted == []

    monkeypatch.setattr(instagram, "publish_carousel", lambda *a, **k: "U1")
    monkeypatch.setattr(publish, "config", lambda: {"replace_morning_post": "always"})
    assert publish.main() == 0
    assert deleted == ["M1"]
    assert json.loads(publish.POSTS.read_text())[publish.today()] == {"morning": "M1", "update": "U1"}

    # if_changed: an unchanged forecast keeps the morning post and posts nothing
    monkeypatch.setattr(publish, "config", lambda: {"replace_morning_post": "if_changed"})
    (folder / "changed.json").write_text(json.dumps({"changed": False, "reason": "same"}))
    deleted.clear()
    monkeypatch.setattr(instagram, "publish_carousel", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    assert publish.main() == 0 and deleted == []
    (folder / "changed.json").write_text(json.dumps({"changed": True, "reason": "ride home now rain"}))
    monkeypatch.setattr(instagram, "publish_carousel", lambda *a, **k: "U2")
    assert publish.main() == 0 and deleted == ["M1"]

    # if Instagram refuses the delete, the run still succeeds (both posts stay up)
    def refuse(i, t):
        raise instagram.InstagramError("no permission")
    monkeypatch.setattr(instagram, "delete_media", refuse)
    assert publish.main() == 0


def test_token_picks_api_host():
    assert instagram.base_url("EAAGabc").startswith("https://graph.facebook.com/")
    assert instagram.base_url("IGAAabc").startswith("https://graph.instagram.com/")


def test_error_is_raised():
    with mock.patch.object(instagram.requests, "post",
                           lambda *a, **k: Resp({"error": {"message": "bad token"}}, 400)):
        try:
            instagram.publish_carousel(["https://x/a.jpg", "https://x/b.jpg"], "c", "1", "t")
        except instagram.InstagramError as e:
            assert "bad token" in str(e)
        else:
            raise AssertionError("expected InstagramError")


def test_rejects_non_image_url():
    with mock.patch.object(instagram.requests, "head",
                           lambda *a, **k: Resp({}, 200, {"content-type": "text/plain"})), \
         mock.patch.object(instagram.time, "sleep", lambda s: None):
        try:
            instagram.check_image_urls(["https://x/a.jpg"])
        except instagram.InstagramError as e:
            assert "not an image" in str(e)
        else:
            raise AssertionError("expected InstagramError")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)


def test_feed_posts_paused(tmp_path, monkeypatch):
    import publish
    monkeypatch.setattr(publish, "POSTS", tmp_path / "posts.json")
    monkeypatch.setattr(publish, "config", lambda: {"feed_posts": False})
    for k, v in dict(IG_USER_ID="1", IG_ACCESS_TOKEN="EAAx", IMAGE_BASE_URL="https://x").items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(instagram, "publish_carousel", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    monkeypatch.setattr(sys, "argv", ["publish.py", str(tmp_path), "--kind", "morning"])
    assert publish.main() == 0
    assert not publish.POSTS.exists()
