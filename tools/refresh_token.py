"""Refresh the long-lived Instagram token (valid 60 days) and write it to a file.

The refresh_token workflow runs this weekly and stores the result back in the
IG_ACCESS_TOKEN repository secret.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ridecast.instagram import refresh_token  # noqa: E402

token, expires_in = refresh_token(os.environ["IG_ACCESS_TOKEN"])
Path(sys.argv[1]).write_text(token)
print(f"Token refreshed, valid for {expires_in // 86400} more days")
