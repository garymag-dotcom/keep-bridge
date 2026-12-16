"""
Keep bridge: copies the household account's Google Keep lists to the wall dashboard.

Runs on a timer in GitHub Actions. Reads the "Shopping" and "To-Do" notes from
Google Keep and posts their open items to the dashboard's Apps Script.

Needs these GitHub secrets:
  KEEP_EMAIL         the household Google account, e.g. maguire.home.hub@gmail.com
  KEEP_MASTER_TOKEN  from get_token.py (starts with aas_et/)
  DASHBOARD_URL      the Apps Script web app URL (ends in /exec)
  DASHBOARD_TOKEN    the TOKEN from Code.gs
"""
import json
import os
import re
import sys

import gkeepapi
import requests

# Note titles to look for (not case-sensitive). The first match that exists is used;
# if several notes share a matching title, the most recently edited wins.
NOTE_TITLES = {
    "shopping": ["Shopping", "Shopping list", "Shopping List"],
    "todo": ["To-Do", "To do", "Todo", "To-do list", "To do list"],
}

CHECKED = re.compile(r"^\s*(\[x\]|☑|✓|✔)", re.IGNORECASE)
BULLET = re.compile(r"^\s*([-*•☐□]|\[ \])\s*")


def items_of(note):
    """Open (unticked) items of a Keep list, or the lines of a plain text note."""
    if isinstance(note, gkeepapi.node.List):
        return [i.text.strip() for i in note.unchecked if i.text and i.text.strip()]
    lines = []
    for line in (note.text or "").splitlines():
        if CHECKED.match(line):
            continue
        text = clean_line(line)
        if text:
            lines.append(text)
    return lines


def find_note(keep, titles):
    wanted = [t.strip().lower() for t in titles]
    best = None
    for note in keep.all():
        if note.trashed or note.deleted or note.archived:
            continue
        if (note.title or "").strip().lower() not in wanted:
            continue
        if best is None or note.timestamps.updated > best.timestamps.updated:
            best = note
    return best


def clean_line(line):
    return BULLET.sub("", line).strip()


def tick_in_keep(note, item):
    """Tick (or for a plain note, remove) the first open line matching item. True if changed."""
    if note is None:
        return False
    if isinstance(note, gkeepapi.node.List):
        for i in note.unchecked:
            if (i.text or "").strip() == item:
                i.checked = True
                return True
        return False
    lines = (note.text or "").splitlines()
    for n, line in enumerate(lines):
        if not CHECKED.match(line) and clean_line(line) == item:
            del lines[n]
            note.text = "\n".join(lines)
            return True
    return False


def post(url, payload):
    return requests.post(
        url,
        data=json.dumps(payload),
        headers={"Content-Type": "text/plain"},
        timeout=60,
    )


def main():
    email = os.environ["KEEP_EMAIL"]
    master_token = os.environ["KEEP_MASTER_TOKEN"]
    url = os.environ["DASHBOARD_URL"]
    dash_token = os.environ["DASHBOARD_TOKEN"]

    keep = gkeepapi.Keep()
    try:
        keep.authenticate(email, master_token)
    except Exception as err:  # token revoked or Google blocked the sign-in
        print("Could not sign in to Google Keep:", err)
        print("Fix: run get_token.py again and update the KEEP_MASTER_TOKEN secret.")
        sys.exit(1)

    # 1. Ticks made on the screen since the last run.
    pending = []
    try:
        r = post(url, {"token": dash_token, "action": "pending"})
        pending = r.json().get("pending", [])
    except Exception as err:
        print("Couldn't fetch ticks from the dashboard:", err)

    applied = []
    if pending:
        changed = False
        for p in pending:
            note = find_note(keep, NOTE_TITLES.get(p.get("list"), []))
            if tick_in_keep(note, p.get("item", "")):
                changed = True
                print(f"Ticked off in Keep: {p.get('item')}")
            applied.append({"list": p.get("list"), "item": p.get("item")})
        if changed:
            keep.sync()

    # 2. Send the current lists.
    payload = {"token": dash_token, "applied": applied}
    for key, titles in NOTE_TITLES.items():
        note = find_note(keep, titles)
        if note is None:
            print(f"Warning: no Keep note called any of {titles}")
            payload[key] = []
        else:
            payload[key] = items_of(note)
            print(f"{note.title}: {len(payload[key])} items")

    resp = post(url, payload)
    if resp.status_code != 200 or "ok" not in resp.text:
        print("Dashboard did not accept the lists:", resp.status_code, resp.text[:200])
        sys.exit(1)
    print("Dashboard updated.")


if __name__ == "__main__":
    main()
