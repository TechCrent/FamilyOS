# The family calendar in other apps

Each person can show their FamilyOS calendar in Google Calendar, Apple Calendar, Outlook or any other app that follows a
calendar address. Nothing needs setting up on the server, and no account with another company is needed.

## Make a link

- Family app: **Calendar → Calendars → Calendar on other apps**.
- Console: **Calendar → Calendar on other apps**.

Give it a name, choose what it shows, and confirm with your password. The address is shown once, so add it to the other app or
copy it before you close the page. You can have up to ten links.

| Choice | What leaves FamilyOS |
|---|---|
| Full details | The events you may see. Those whose details are private show only as "Busy" |
| Busy only | Times only. No titles, places, tasks or birthdays |
| Birthdays, my tasks, my reminders | Added to a full link when you switch them on |

## What to know

- **Anyone with the address can see what the link shows.** Don't share it. **Make a new link** stops the old address at once.
- **The other company sees it too.** Google, Apple or Microsoft fetches the calendar and keeps a copy on its side.
- Other apps check when they like. Google can take several hours. Google also ignores the reminders in a linked calendar.
- A link shows what you may see now. An event taken away from you is gone at the next check, and a link stops when you leave the family.
- Changes made in the other app don't come back to FamilyOS.

## For the person running the server

- The server has to be reachable from the internet, or the other company can't fetch the calendar. An app on the phone itself can,
  on your home network.
- `CIRCLE_INVITE_BASE_URL` is used as the start of the address when it is set. Otherwise it is the address the person is using.
- Only a hash of each secret is stored. The server's own log, and Caddy's in `deploy/`, leave it out. If you use your own web
  server, make its log leave out `/api/v1/calendar/feed/...`.
- Wrong addresses are slowed down after 30 in 15 minutes. One link can be fetched 60 times an hour.

## Guests

People invited by email who have no account now get a calendar file with the invitation. When the event changes or is cancelled
they get a new file, which replaces the first. It never contains the event's notes.
