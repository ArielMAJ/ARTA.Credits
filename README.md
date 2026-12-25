# EdgeSimPy.Credits

Keeps the credits of each EdgeSimPy account. **One credit starts one simulation.**

Only [EdgeSimPy.Orch](https://github.com/ArielMAJ/EdgeSimPy.Orch) calls it, with an `API-KEY`. The whole system starts with [EdgeSimPy.WEB.Sys](https://github.com/ArielMAJ/EdgeSimPy.WEB.Sys).

How the parts fit together: [docs/architecture.md](docs/architecture.md).

## How it works

- Every change is a line in `credits`: what an account got when it arrived, what an admin gave or took, what a simulation used and what was given back. What an account has is the sum of its lines.
- Changes to the same account are made one at a time, so many requests at once can't use the same credit twice or go below zero.
- A simulation is paid before it starts. If it can't start, Orch gives the credit back. Both can be repeated without counting twice.
- Admins don't use credits.

| Endpoint | Who | What |
| --- | --- | --- |
| `GET /me`, `GET /me/history` | Account | What it has, and where it came from and went to |
| `POST /runs/{uuid}/charge` | Account | Pays for a simulation. 402 without credits, 409 if already paid |
| `POST /runs/{uuid}/refund` | Account | Gives it back |
| `POST /accounts/{id}/gifts` | Admin | Gives credits, or takes them with a negative amount |
| `GET /accounts/{id}/history`, `POST /balances` | Admin | The credits of others |
| `GET /settings`, `PUT /settings` | Admin | What new accounts begin with |

The account comes in `X-OWNER-ID`, and `X-OWNER-UNLIMITED: true` says it is an admin.

## Run it

Needs Python 3.12, Poetry and Docker. Copy `.env.example` to `.env`, then:

```sh
make install
make up-database migrate
make run
make test
```

`STARTING_CREDITS` is what new accounts begin with until an admin changes it in the app.

On Vercel, each new version updates the database by itself before its first request.
