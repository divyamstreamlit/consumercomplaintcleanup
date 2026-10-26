# Prompt: record the demo video with Codex computer use

Paste everything below the line into a Codex session with computer use on this Mac.

---

Record a short, natural screen-capture walkthrough of a Streamlit web app on this Mac. It's for a portfolio. There is no script and no voiceover: explore the app the way a curious first-time user would, and capture the moments that show what it does well. Work at a calm, watchable pace.

## The app

The "Consumer Complaint Entity Cleaner" takes the messy business names and addresses people type into consumer complaints and matches them to DC's public business registry. It is confident when the evidence is strong. When the evidence is weak, it holds the match for a person and explains why in plain English. Housing complaints go to a separate lane that lists property owners, managers and agents.

Repository: `/Users/divyams/Documents/Projects/Client-Work-Projects/OAG-Project/OAG-EntryCleanUp-Project`

## Hard rules

1. Run the app only in demo mode. The sidebar must show "Demo on synthetic complaints and public DC registry data." If it doesn't, stop and report.
2. Never open, read or `source` any `.env` file. Never open anything under `data/raw/` or `output/`.
3. Don't edit, commit or push anything in the repository. Write only to `~/Movies/oag-demo/`.
4. Don't install software. If a tool you want (for example ffmpeg) is missing, skip that step and say so.
5. Keep notifications, other apps, the Dock, and personal browser bookmarks, tabs and profile pictures off screen. Turn on Do Not Disturb first.
6. If a person's name (not a company's) appears on screen, cut that part of the recording.

## Setup

```bash
mkdir -p ~/Movies/oag-demo
cd /Users/divyams/Documents/Projects/Client-Work-Projects/OAG-Project/OAG-EntryCleanUp-Project
OAG_DEMO_MODE=1 PYTHONPATH=. .venv/bin/python -m streamlit run app.py --server.headless true --server.port 8599 --server.address 127.0.0.1
```

Hide that terminal once it prints a URL. Open `http://127.0.0.1:8599` in a fresh guest or private browser window, sized to about 1440×900. The first load takes about 20 seconds. Do one unrecorded lookup to warm it up, because the first housing lookup takes about 10 extra seconds. Type any name into "Reviewer name"; the decision buttons stay disabled until it's filled in.

## What to capture

Explore freely, and try to show these:

- **A messy input matched confidently.** Try typos, abbreviations or casual phrasing of well-known DC businesses in "Look up one business." Known good examples: "Wallgreens" at "1325 14th St NW"; "Le Dip" at "1601 14th St NW".
- **A chain told apart by address.** One brand at two addresses resolving to two different stores, for example "CVS on 14th street" at "3100 14th NW" and "CVS near Eastern Market" at "661 Pennsylvania Ave SE".
- **The tool admitting doubt.** A lookup it holds for review, with its plain-English reason and suggestions. "the CVS by Eastern Market" at "Pennsylvania Ave SE near 7th" works well.
- **Batch review.** Switch to "Review a batch" with `sample_complaints.csv`, and show the counters (complaints, matched automatically, need a person). Step through a few rows of the queue, and accept or reject one.
- **A refusal to guess.** Something that matches nothing, such as "XYZ Consulting Nonexistent" at "123 Fake St NW".
- **Housing.** A landlord-style complaint, such as "Franklin Group, the apartment management company" at "2317 Marion Barry Ave SE".

You can try your own inputs too. Keep what looks good and drop what doesn't. Skip any column-mapping screen, and any view that shows `expected_*` columns or raw JSON.

## Recording

Use QuickTime (File → New Screen Recording, browser window only). If that isn't available, use `screencapture -v`. Recording one long take or several short clips are both fine. Pause about two seconds on each result so a viewer can read it. Save the recordings and a handful of good stills in `~/Movies/oag-demo/`. If ffmpeg is installed, also trim and join the good parts into `~/Movies/oag-demo/oag-demo.mp4`, aiming for 2–3 minutes. When you're done, stop the server and close the browser window.

## Report back

- The files you produced, and roughly what each shows.
- The inputs you tried, and what the app returned for each.
- Anything that looked broken, slow (more than 5 seconds) or confusing, with a still if you have one.
- Confirmation that you didn't touch `.env`, `data/raw/` or `output/`, and changed nothing in the repository.
