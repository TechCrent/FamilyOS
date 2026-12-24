# Where your family lives

FamilyOS has no home country of its own. These settings fill in the usual answer; every form still lets people choose
another country or currency.

| Setting | Where | Example | If not set |
|---|---|---|---|
| `HOME_CURRENCY` | backend | `KES` | `USD` |
| `HOME_DIAL_CODE` | backend | `254` | local phone numbers are used as written |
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
