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
