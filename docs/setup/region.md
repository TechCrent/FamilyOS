# Where your family lives

FamilyOS has no home country of its own. These settings fill in the usual answer; every form still lets people choose
another country or currency.

| Setting | Where | Example | If not set |
|---|---|---|---|
| `HOME_CURRENCY` | backend | `KES` | `USD` |
| `HOME_DIAL_CODE` | backend | `254` | local phone numbers are used as written |
| `HOME_TIME_ZONE` | backend, worker and beat | `Africa/Nairobi` | `UTC` |
| `NEXT_PUBLIC_HOME_COUNTRY` | console, when it is built | `Kenya` | no country is filled in |
| `NEXT_PUBLIC_HOME_CURRENCY` | console, when it is built | `KES` | `USD` |
| `EXPO_PUBLIC_HOME_COUNTRY` | family app, when it is built | `Kenya` | no country is filled in |
| `EXPO_PUBLIC_HOME_CURRENCY` | family app, when it is built | `KES` | `USD` |
| `EXPO_PUBLIC_HOME_DIAL_CODE` | FamilyAI, when it is built | `254` | local phone numbers are used as written |

- Currencies are the three-letter codes (ISO 4217). Countries are spelled as in the app's own list.
- Use the same currency in all three places.
- With `deploy/compose.prod.yml`, set `HOME_COUNTRY` and `HOME_CURRENCY` once in the server's settings file; the console
  gets them from there.
- The dialling code is only used to turn a local number (starting with 0) into an international one, for WhatsApp.
- `HOME_TIME_ZONE` decides when the daily jobs run: reminders at about 7 in the morning, tidying up at about 2 at night. Use a
  name from [the time zone list](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones). A name that doesn't exist
  stops the server from starting, and the message says so.
- **Each person has their own time zone too.** The phone apps tell the server which zone the phone is in, so a reminder, quiet
  hours and what someone says to FamilyAI ("at 5 tomorrow") follow the person, wherever they are.
