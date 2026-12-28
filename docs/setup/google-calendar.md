# Google Calendar sync: setting it up

Optional two-way sync between a person's family calendar and a calendar called "Family" in their own Google account.
It is off for everyone, and invisible in the family app and the console, until the server has a Google client. Each person
then chooses for themselves in Calendar, Calendar on other apps, Google Calendar.

The existing read-only calendar links are separate and keep working whether or not this is set up.

## What it can and cannot see

The only permission asked for is `https://www.googleapis.com/auth/calendar.app.created`, which Google describes as
"Make secondary Google calendars, and see, create, change, and delete events on them." Nothing else in the person's Google
account is ever readable: not their main calendar, email or profile. Google's page for this scope does not state a
sensitivity class, so none is claimed here; check the scope's entry on the consent screen's scopes page when you add it.

## 1. Google Cloud project

1. Open the Google Cloud console and make a new project (for example "Our family calendar").
2. APIs and services, Library: search for **Google Calendar API** and press Enable.
3. APIs and services, OAuth consent screen (Google may call it Google Auth platform):
   - User type: External.
   - Fill in the app name, a support email and a contact email.
   - Scopes: add only `.../auth/calendar.app.created`.
   - Test users: add each family member's Google address while the app is in Testing.
4. APIs and services, Credentials, Create credentials, **OAuth client ID**:
   - Application type: **Web application**.
   - Authorised redirect URI: exactly `<public address of this server>/api/v1/calendar/google/callback/`
     for example `https://api.example.com/api/v1/calendar/google/callback/`.
   - No JavaScript origins are needed.
5. Copy the client ID and client secret. Never paste them into a chat or commit them.

The redirect address must be **https on a real domain**. For testing on your own computer, `http://localhost:8000/...`
is also accepted by Google. A phone-only address such as `http://192.168.x.x` is not accepted.

## 2. Server settings

Put these in the server's private settings file (the same place as the other keys). The names are listed, without values,
in the example settings file:

| Name | What |
| --- | --- |
| `GOOGLE_CALENDAR_CLIENT_ID` | The client ID from step 4. |
| `GOOGLE_CALENDAR_CLIENT_SECRET` | The client secret from step 4. |
| `GOOGLE_CALENDAR_REDIRECT_BASE_URL` | Only if the public address differs from `CIRCLE_INVITE_BASE_URL`, which is used otherwise. The page registers `<base>/api/v1/calendar/google/callback/`. |

Restart the server and the worker. The sync runs from the worker's scheduler (`sync-google-calendars`, every 3 minutes), so
the worker and `celery beat` must be running. With either name blank everything stays off and hidden.

## 3. Testing versus published

While the project's publishing status is **Testing**:

- Only the test users you added can connect.
- Google ends each person's permission after **7 days**, so everyone has to connect again once a week. The app shows
  "Needs connecting again" when this happens.

To avoid the weekly reconnect, set the publishing status to In production. Google may then ask for verification of the
app and its use of the scope before it will show the consent screen without a warning; follow whatever the consent screen
page asks for.

## What happens in use

- The person's events they may see in full are copied to the Family calendar in Google: from 30 days ago to 12 months ahead.
  Events they may only see as busy (or whose organisers keep details private) are copied as "Busy". Birthdays, tasks and
  assistant reminders are not copied.
- In Google they may edit a copied event's title, notes, place, start, end or all-day. That changes the family event only
  where they could already edit it in the app; otherwise the Google copy is put back. A "Busy" copy never writes back.
  Repeating events are copied but edits to them are put back.
- A new event they add in that Google calendar becomes a family event in the calendar they chose, else their personal
  calendar, else it is ignored. New repeating events made in Google are not brought in.
- Deleting in Google never deletes the family event. If both sides change an event, the family side wins.
- Disconnecting withdraws the permission at Google, deletes the stored token and the copying records, and can also delete
  the Family calendar in Google.
