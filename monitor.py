import os
import re
import json
import requests

from pathlib import Path
from datetime import datetime, date
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

# CONFIGURATION

UGC_URL = "https://www.ugc.be/cinema-ugc-de-brouckere.html"

FILM = "DUNE PART THREE"
CINEMA = "UGC De Brouckère"
TARGET_DATE = date(2027, 1, 29)

DATE_PATTERN = re.compile(
    r"^(?:ven\.?|vendredi)\s+29\s+janv(?:ier)?\.?(?:\s+2027)?$",
    re.IGNORECASE
)

STATE_FILE = Path("state.json")
NTFY_TOPIC = os.environ["ugc-dune3-f44dc43814c7a15d0bf5c7e22b454881"]
NTFY_TOKEN = os.getenv("NTFY_TOKEN", "")


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"notified": False}


def save_state(state):
    STATE_FILE.write_text(
        json.dumps(state, indent=2)
    )


def notify(screenings):
    message = (
        f"{FILM}\n"
        f"{CINEMA}\n"
        f"29 January 2027\n\n"
        + "\n\n".join(screenings)
    )

    headers = {
        "Title": "Dune 3 tickets available!",
        "Priority": "5",
        "Tags": "ticket,movie_camera",
        "Click": UGC_URL
    }

    if NTFY_TOKEN:
        headers["Authorization"] = f"Bearer {NTFY_TOKEN}"

    response = requests.post(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=message.encode("utf-8"),
        headers=headers,
        timeout=30
    )

    response.raise_for_status()


def check_ugc():

    with sync_playwright() as p:

        browser = p.chromium.launch(headless=True)

        page = browser.new_page(
            locale="fr-BE",
            timezone_id="Europe/Brussels"
        )

        try:
            page.goto(
                UGC_URL,
                wait_until="domcontentloaded",
                timeout=60000
            )

            page.wait_for_timeout(3000)

            # Accept cookies if prompted.
            for label in [
                "Tout accepter",
                "Accepter",
                "Accepter tous les cookies"
            ]:
                button = page.get_by_role(
                    "button", name=label, exact=True
                )

                if button.count() and button.first.is_visible():
                    button.first.click()
                    break

            # Find the exact requested date.
            date_element = page.get_by_text(
                DATE_PATTERN, exact=True
            )

            if not date_element.count():
                print("Target date not listed.")
                return []

            date_element.first.click()
            page.wait_for_timeout(3000)

            # Find the film on the selected date.
            film_element = page.get_by_text(
                FILM, exact=True
            )

            if not film_element.count():
                print("Film not listed for target date.")
                return []

            # Find the nearest film container
            # containing screening controls.
            screenings = film_element.first.evaluate("""
                element => {
                    let node = element;

                    for (let i = 0; i < 8 && node; i++) {
                        const headings = node.querySelectorAll(
                            'h2, h3, h4'
                        );

                        if (headings.length > 1) {
                            return [];
                        }

                        const links = Array.from(
                            node.querySelectorAll('a[href]')
                        );

                        const matches = links.filter(link => {
                            const text = link.innerText.trim();
                            const href = link.getAttribute('href');

                            const hasTime =
                                /\\b\\d{1,2}:\\d{2}\\b/.test(text);

                            const bookingLink =
                                /reservation|booking|seance/i.test(href);

                            const enabled =
                                !link.matches(
                                    '[disabled], [aria-disabled="true"], .disabled'
                                );

                            return hasTime && bookingLink &&
                                   enabled && link.getClientRects().length;
                        });

                        if (matches.length) {
                            return matches.map(link => ({
                                details: link.innerText.trim(),
                                url: link.href
                            }));
                        }

                        node = node.parentElement;
                    }

                    return [];
                }
            """)

            return [
                f"{item['details']}\n{item['url']}"
                for item in screenings
            ]

        finally:
            browser.close()


def main():

    today = datetime.now(
        ZoneInfo("Europe/Brussels")
    ).date()

    if today > TARGET_DATE:
        print("Target date has passed.")
        return

    state = load_state()

    if state.get("notified"):
        print("Notification already sent.")
        return

    screenings = check_ugc()

    if not screenings:
        print("No matching bookable screening detected.")
        return

    notify(screenings)

    save_state({
        "notified": True,
        "notified_at": datetime.now(
            ZoneInfo("Europe/Brussels")
        ).isoformat(),
        "screenings": screenings
    })

    print("Notification sent successfully.")


if __name__ == "__main__":
    main()
