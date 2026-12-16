import json
import os
import re
import sys

import gkeepapi
import requests

NOTE_TITLES = {
    "shopping": ["Shopping", "Shopping list", "Shopping List"],
    "todo": ["To-Do", "To do", "Todo", "To-do list", "To do list"],
}

CHECKED = re.compile(r"^\s*(\[x\]|☑|✓|✔)", re.IGNORECASE)
BULLET = re.compile(r"^\s*([-*•☐□]|\[ \])\s*")


def items_of(note):
    if isinstance(note, gkeepapi.node.List):
        return [i.text.strip() for i in note.unchecked if i.text and i.text.strip()]
    lines = []
    for line in (note.text or "").splitlines():
        if CHECKED.match(line):
            continue
        text = BULLET.sub("", line).strip()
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


def main():
    email = os.environ["KEEP_EMAIL"]
    master_token = os.environ["KEEP_MASTER_TOKEN"]
    url = os.environ["DASHBOARD_URL"]
    dash_token = os.environ["DASHBOARD_TOKEN"]

    keep = gkeepapi.Keep()
    try:
        keep.authenticate(email, master_token)
    except Exception as err:
        print("Could not sign in to Google Keep:", err)
        print("Fix: get a new token and update the KEEP_MASTER_TOKEN secret.")
        sys.exit(1)

    payload = {"token": dash_token}
    for key, titles in NOTE_TITLES.items():
        note = find_note(keep, titles)
        if note is None:
            print(f"Warning: no Keep note called any of {titles}")
            payload[key] = []
        else:
            payload[key] = items_of(note)
            print(f"{note.title}: {len(payload[key])} items")

    resp = requests.post(
        url,
        data=json.dumps(payload),
        headers={"Content-Type": "text/plain"},
        timeout=60,
    )
    if resp.status_code != 200 or "ok" not in resp.text:
        print("Dashboard did not accept the lists:", resp.status_code, resp.text[:200])
        sys.exit(1)
    print("Dashboard updated.")


if __name__ == "__main__":
    main()
