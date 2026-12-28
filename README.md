# ARTA.Credits

Keeps the credits and the limits of use of any ARTA project, and remembers where each credit came from and went to.

Only the servers of a project call it, each project with its own key. What an action is, who is an admin, and what people read when something is refused stay in the project.

How the parts fit together: [docs/architecture.md](docs/architecture.md).

## What can be chosen

For the whole project, with `PUT /rules`:

| Rule | What it does |
| --- | --- |
| `starting_credits` | To try it. Once for each person, also when the person has many owners |
| `allowance`, `allowance_period` | What everyone can use for free each `day`, `week` (from Monday) or `month`. It comes back by itself, doesn't add up, and is used before the credits |
| `session_allowance` | Optional. The most of the allowance that one person of an owner uses in 5 hours, counted from the first use, so that nobody spends alone what is of all. After it, credits pay |
| `owner_daily_limit` | The most that one owner uses in a day, whatever it has. Not for who has a `session_allowance`, where the session and the allowance are already the limits, and the credits are of who bought them |
| `project_daily_limit` | The same for everyone together, to protect what the project pays |
| `prices` | How many credits each action costs, as `{"photo": 2}`. One when it isn't there |
| `metered` | Optional. A credit becomes a cent of `currency`, and the price of a use follows what it cost: `minimum` plus `times` its cost, with a dollar at `rate`, rounded up to a multiple of `step` and never above `most`. The price of the action is then only what is taken before |

For one owner, with `PUT /owners/{owner}/rules`: another `allowance`, `session_allowance` or `daily_limit`, or `unlimited`, which is only counted. This is how a plan works.

Without `session_allowance` or `metered` in the request, the ones that are there stay, so that who doesn't know them can't turn them off.

Credits can end on a date (`POST /owners/{owner}/grants`), such as the ones of a plan. What ends first is used first, and the credits that never end are the last. What nobody used until then is gone, with nothing to run at that moment.

An owner chooses, with `PUT /owners/{owner}/spending`, if its credits are used when the allowance ends, and how many in a month. A use that already began is never charged above that.

Changes apply to the next request, without a new deploy. The day begins at midnight in `TIME_ZONE`.

An **owner** is who has the credits, such as an account or a company, and a **person** is who gets the first ones. Both are ids that don't change, and never names or emails.

## Requests

All but the last need the header `API-KEY`.

| Request | What it does |
| --- | --- |
| `POST /uses/{reference}` | Pays, before doing it: `{"owner": {"id": "7", "person": "3"}, "action": "photo", "by": "9"}`. `by` is who is using it, for the session. Answers what is left |
| `POST /uses/{reference}/refund` | Gives it back when it didn't work: `{"owner": "7"}`. Repeating it does nothing |
| `PUT /uses/{reference}/cost` | What the project really paid: `{"cost_usd": 0.0012}`. To choose good prices or, with `metered`, to charge the right one. Answers with the `price` in the end |
| `GET /owners/{owner}?person=&by=` | What it has, its limits, and when they begin again. The `session` is the one of `by` |
| `GET /owners/{owner}/people` | How much of the allowance that is running each person used |
| `GET /owners/{owner}/history` | Where the credits came from and went to |
| `POST /owners/search` | Many owners at once |
| `POST /owners/{owner}/gifts` | Gives credits, or takes them with a negative `amount` |
| `POST /owners/{owner}/grants` | Gives credits that end: `{"reference": "payment-1", "kind": "bonus", "amount": 50, "expires_at": "2027-01-30T00:00:00Z", "given_by": "billing"}`. Repeating the reference gives nothing more |
| `POST /owners/{owner}/grants/{reference}/revoke` | Ends them now: `{"revoked_by": "billing"}`. Can be repeated |
| `PUT /owners/{owner}/spending` | `{"enabled": true, "monthly_limit": 2000, "changed_by": "3"}` |
| `PUT /owners/{owner}/rules` | What is different for this owner |
| `GET /owners?search=&days=&people=` | The owners that used the most, and whose each one is. `people` finds the ones of some people, as here nobody has a name or an email |
| `GET /owners/{id}/usage?month=2026-12` | What an owner used each day of a month, by action |
| `GET /usage?days=` | What was used each day, and what it cost |
| `GET /rules`, `PUT /rules` | The rules of the project |
| `GET /health` | Answers when the service is running |

The project chooses the `reference`, different for each use, so that nothing is charged twice. A refusal has a code in `detail.code`:

| Status | Code | |
| --- | --- | --- |
| 402 | `NO_CREDITS` | `limit` says what ended, the `session` of the person or the `allowance` of all, and `resets_at` when it comes back, if waiting is enough |
| 429 | `OWNER_DAILY_LIMIT`, `PROJECT_DAILY_LIMIT` | `resets_at` says when the day ends |
| 409 | `ALREADY_CHARGED` | This reference was already paid |

When there is no answer to a charge, ask for the refund: it may have been charged.

EdgeSimPy.Orch still uses the requests of the first version, in `src/entrypoints/first_version.py`. They go away after it changes.

## Projects and security

A project only exists here when someone registered it. Only who takes care of all of them can register one with a request, as said below. In the settings:

1. `make key` makes a random key and its hash.
2. Add `{"id": "my-app", "keys_sha256": ["the hash"], "rules": {"starting_credits": 30}}` to `PROJECTS`, and deploy. The rules are optional, and are used until someone changes them.
3. Give the key to the server of the project, and to nobody else. It **can't go to a browser or a phone**, as who has it can give credits.

To change a key, add the hash of the new one next to the old, change it in the project, and remove the old hash.

- The key says which project it is, and there is no other way to say it. So a project can't see or change the credits of another.
- Only the hashes are here. Who reads the settings can't use them as keys.
- Changes to the same owner are made one at a time, so many requests at once can't use the same credit twice or go below zero.
- Who tries wrong keys waits after 20 in a minute.
- `API_KEY` is the key that EdgeSimPy had when it was alone here, and `STARTING_CREDITS` its first credits. New projects don't use them.

## One place for all the projects

`ADMIN_KEYS_SHA256` has the hashes of the keys of who takes care of all the projects, such as ARTA.Backoffice. `make key` makes one too. With one of these keys:

| Request | What it does |
| --- | --- |
| `GET /projects` | All of them, with their keys, how many owners they have and what they used today |
| `POST /projects` | Registers one, without a deploy: `{"id": "my-app", "by": "7"}`. Answers its key, which can't be seen again |
| `POST /projects/{id}/keys` | Another key, to change it without stopping the project |
| `POST /projects/{id}/keys/{key}/revoke` | The next request with it is refused |
| Any of the requests above, with `X-PROJECT: my-app` | The same that the project itself could do |

A project that sends `X-PROJECT` is still itself. The projects in `PROJECTS` work without the database, and their keys there can only be taken away in the settings.

## Run it

Needs Python 3.12, Poetry and Docker. Copy `.env.example` to `.env`, then:

```sh
make install
make up-database migrate
make run
make test
```

On Vercel, each new version updates the database by itself before its first request. Use `DATABASE_ENABLE_CONNECTION_POOLING=false`, and turn on Vercel Authentication for all deployments: the projects send a Protection Bypass for Automation secret in `x-vercel-protection-bypass`.
