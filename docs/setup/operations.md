# The Operations overview

Console → Operations → Overview shows whether each part of the server works, a week of uptime, what it costs, and
anything that needs you. It works on any host. These backend settings are optional and only add your own details:

| Setting | Example | What it does |
|---|---|---|
| `HOSTING_NAME` | `our VPS` | The status line says "Running on our VPS" |
| `HOSTING_REGION` | `Nairobi` | Added after the name |
| `RELEASE` | a commit id | Shows the version. `deploy/deploy.sh` sets it for you |
| `MONTHLY_COSTS` | `Server (Pro)=20+, Domain=1` | Your monthly bills, in US dollars. The plan's name goes in brackets. A `+` means at least that much: a plan with a monthly minimum that goes up with use |
| `LOCAL_CURRENCY_RATE` | `130` | Units of `HOME_CURRENCY` to one US dollar. Shows both |

FamilyAI's spending is counted by the server itself and needs no setting. Everything else is what you write in
`MONTHLY_COSTS`: FamilyOS doesn't ask your hosting company for figures, so it needs no access to your account there. For
bills that go by use, set a spending limit with the company as well.

A figure that can't be read or counted keeps its row and says why. The other figures still show, and the total says "from".

## Emergency shutdown

Console → Operations can pause the whole service: every app shows a pause screen, no background job runs, and no email or
push goes out. Nothing is deleted. If you can't reach the console, run these in the backend instead:

```
python manage.py pause_services --reason "why"
python manage.py resume_services
```

Add `--sign-out-everyone` to the first to sign everyone out too. Emails and pushes that waited longer than
`PAUSE_STALE_DELIVERY_HOURS` (6 if not set) are dropped when the service comes back, not sent late.
