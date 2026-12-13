# Pedal Hour (@pedalhour.yvr)

Daily ride conditions for Vancouver cyclists, posted to Instagram.

Every morning this repo:

1. pulls the last two days of weather plus today's forecast for 8 popular routes: the busiest Vancouver commuter corridors, the North Shore and the classic road loops (Open-Meteo, free)
2. estimates how much water is on each route, hour by hour (rain in; sun, wind, dry air and traffic out; shade slows it down)
3. scores each hour for riding (wetness, rain chance, wind, cold, heat, UV) and finds the best window
4. renders a 10-slide Instagram carousel (the most Instagram allows) (cover, one slide per route, "how it works")
5. posts it to Instagram

It runs on GitHub Actions at about 5:40am (winter) / 6:40am (summer) Vancouver time. Running it costs nothing.

```
routes.yaml              routes, sample points, shade/shelter/traffic per point  <- edit this
main.py                  forecast + render slides + caption
publish.py               post a rendered folder to Instagram
ridecast/model.py        drying model, ride score, best window
ridecast/slides.py       slide design
ridecast/caption.py      caption + hashtags
.github/workflows/       daily-post.yml, refresh-token.yml
data/forecast_log.csv    every forecast, appended daily (for checking accuracy)
```

## Try it locally

```bash
pip install -r requirements.txt
python sample/make_sample.py winter && python sample/make_sample.py summer
python main.py --sample winter --out build/winter   # offline, synthetic rainy day
python main.py --sample summer --out build/summer   # offline, hot dry day
python main.py                                      # live forecast -> build/<date>/
```

## Setup (about 30 minutes, once)

### 1. Instagram account and API token

1. In the Instagram app, switch the account you'll post from to a **professional account** (Creator or Business): Settings > Account type and tools.
2. Go to [developers.facebook.com](https://developers.facebook.com), create an app, and choose the use case for managing content on Instagram. Add the **Instagram API with Instagram Login** product.
3. Under App roles, add your Instagram account as an **Instagram tester** and accept the invite in Instagram (Settings > Website permissions > Apps and websites). In development mode, an app can post to accounts listed under its roles, which is all you need here.
4. In the app's Instagram API setup page, **generate an access token** for your account with the `instagram_business_basic` and `instagram_business_content_publish` permissions. This is a long-lived token (60 days; the refresh workflow keeps it alive).
5. Get your Instagram user id:
   ```bash
   curl "https://graph.instagram.com/v25.0/me?fields=user_id,username&access_token=YOUR_TOKEN"
   ```

### 2. GitHub repo

1. Create a new **public** repository (Instagram downloads the slides from `raw.githubusercontent.com`, which only works for public repos) and push this folder to it.
2. Settings > Secrets and variables > Actions > **New repository secret**:

   | Secret | Value |
   |---|---|
   | `IG_USER_ID` | the `user_id` from step 1.5 |
   | `IG_ACCESS_TOKEN` | the token from step 1.4 |
   | `GH_PAT` | fine-grained personal access token for this repo with **Secrets: Read and write**. Lets the weekly job save the refreshed Instagram token. |
   | `OPEN_METEO_API_KEY` | optional, only if you buy an Open-Meteo plan (see below) |

3. Settings > Actions > General > Workflow permissions: **Read and write permissions**.
4. Actions tab > **Daily Pedal Hour post** > Run workflow, with "Post to Instagram" **unticked**. Download the `slides` artifact from the run and check them.
5. Run it again with the box ticked to make the first real post. After that it runs on its own every morning.

GitHub emails you if a run fails.

## How images get to Instagram

Instagram's API doesn't take uploads; it downloads each image from a public URL. The workflow force-pushes the day's slides to a `media` branch (one commit, replaced daily, so the repo stays small) and gives Instagram the `raw.githubusercontent.com` links. `publish.py` checks every URL returns an image before posting.

## Tuning the model

The model is a reasonable starting point but hasn't been checked against real roads yet. To improve it:

- **Route points** (`routes.yaml`): `shade`, `shelter` and `traffic` per point are educated guesses. Adjust them as you ride.
- **Coefficients** (`ridecast/model.py`, top of file): how fast sun and wind dry the surface, and the Damp/Wet thresholds.
- **Accuracy log** (`data/forecast_log.csv`): every forecast is saved. Fill in `actual_status_reported` from your own rides and from comments, then compare. This log is also your evidence if you later pitch the data to an app or a city.

## Things to know

- **Open-Meteo's free API is for non-commercial use.** If the account starts making money (sponsors, a paid tier), switch to a paid plan and add `OPEN_METEO_API_KEY`. Keep the "Weather data by Open-Meteo.com" credit, which their CC BY 4.0 licence requires.
- **Carousel shape.** Slides are 4:5 portrait (1080x1350). Instagram crops every slide to the first one's shape, so all slides share one size. Check the first post looks right.
- **Instagram limits:** 1 post a day is far below the API limit (50 per 24 hours).
- **Token expiry:** if `GH_PAT` isn't set, the token expires after 60 days and posting stops. Generate a new one and update the secret.
- **Schedules pause after 60 days without repo activity.** The daily forecast-log commit counts as activity, so this shouldn't happen.
- **Fonts:** Inter (SIL Open Font License), installed from Ubuntu's `fonts-inter` package by the workflow. Locally: `sudo apt-get install fonts-inter`, or put the Inter .otf files in a `fonts/` folder.

## Tests

```bash
python tests/test_publish.py    # Instagram posting sequence against a fake API
python tests/test_weather.py    # Open-Meteo response parsing
```
