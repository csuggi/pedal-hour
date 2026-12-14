# Pedal Hour (@pedalhour.yvr)

Daily ride conditions for Vancouver cyclists, posted to Instagram.

Every morning this repo:

1. pulls the last two days of weather plus today's forecast for 8 popular routes: the busiest Vancouver commuter corridors, the North Shore and the classic road loops (Open-Meteo, free)
2. estimates how much water is on each route, hour by hour (rain in; sun, wind, dry air and traffic out; shade slows it down)
3. scores each hour for riding (wetness, rain chance, wind, cold, heat, UV) and finds the best window
4. renders an Instagram carousel: cover, one slide per route and "how it works" (10 slides). When every route tells the same story (most dry summer days, steady rain), it posts 3 slides instead, with one slide for all routes; `python tools/backtest.py` (or the Route backtest workflow) measures how often that happens
5. posts it to Instagram around 5am

Plus, for people who check Instagram when they wake up and bike to work:

- **6:37am Story:** ride in (7-9am) and ride home (4-6pm) at a glance, route by route. Weekends show a morning and an afternoon ride instead. The weekday cover headline answers the same question ("Dry ride in, wet ride home").
- **1pm update:** a fresh forecast for the rest of the day, posted as a Story and as a new carousel. The new carousel replaces the morning post (Instagram can't edit a post's images, so the morning one is deleted). `replace_morning_post` in routes.yaml chooses `always`, `if_changed` (only when the afternoon forecast differs meaningfully, so the morning post keeps its likes, comments and saves) or `never` (keep both).
- **Sunday 6pm Reel:** the week ahead in ~12 seconds. Reels are what Instagram shows to people who don't follow you yet.

It runs on GitHub Actions (times are Vancouver time, winter and summer): carousel 5:07am, commute Story 6:37am, 1pm update (Story + post) 1:07pm, Reel Sundays 6:07pm. Running it costs nothing.

To tag a location on posts and Reels, set `location_id` in routes.yaml to the place's Facebook Page id.

Hours far ahead (from 3pm in the morning post, set by `uncertain_from_hour`) are hatched on the slides and worded "likely" in the text, because afternoon showers are the hardest thing to time.

```
routes.yaml              routes, sample points, shade/shelter/traffic per point  <- edit this
main.py                  forecast + render slides + caption
publish.py               post a rendered folder to Instagram
ridecast/model.py        drying model, ride score, best window
ridecast/slides.py       slide design
ridecast/caption.py      caption + hashtags
.github/workflows/       daily-post.yml, morning-story.yml, midday-story.yml, weekly-reel.yml
ridecast/reel.py         weekly Reel (video)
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

1. Switch the Instagram account to a **professional account** (Creator or Business).
2. At [developers.facebook.com](https://developers.facebook.com), create an app with the **Manage messaging & content on Instagram** use case and connect a **business portfolio** (new Facebook accounts may have to wait an hour before they can create one).
3. App roles > Roles > Add People > **Instagram Tester**: add the account, then accept the invite in Instagram (Settings > Apps and websites > Tester invites).
4. Use cases > Instagram API > **API setup with Unified login**: create the configuration from the template, then **Generate token** next to the account. This is a system-user token that never expires. The account's id is shown under its name.

### 2. GitHub repo

1. Create a new **public** repository (Instagram downloads the slides from `raw.githubusercontent.com`, which only works for public repos) and push this folder to it.
2. Settings > Secrets and variables > Actions > **New repository secret**:

   | Secret | Value |
   |---|---|
   | `IG_USER_ID` | the account id from step 1.4 |
   | `IG_ACCESS_TOKEN` | the token from step 1.4 |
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
- **Token:** the Unified login token never expires. If you ever revoke it, generate a new one and update the `IG_ACCESS_TOKEN` secret. (An Instagram Login token, starting `IG`, also works but lasts 60 days.)
- **Schedules pause after 60 days without repo activity.** The daily forecast-log commit counts as activity, so this shouldn't happen.
- **Fonts:** Inter (SIL Open Font License), installed from Ubuntu's `fonts-inter` package by the workflow. Locally: `sudo apt-get install fonts-inter`, or put the Inter .otf files in a `fonts/` folder.

## Tests

```bash
python tests/test_publish.py    # Instagram posting sequence against a fake API
python tests/test_weather.py    # Open-Meteo response parsing
```
