# Architecture

From the outside to the inside, in the levels of the [C4 model](https://c4model.com). A change that makes one of these
diagrams wrong also changes the diagram, in the same pull request.

Any project can use it. [EdgeSimPy.WEB](https://github.com/ArielMAJ/EdgeSimPy.WEB.Sys/blob/main/docs/architecture.md) and
[ARTA Gestão de Serviços](https://github.com/ArielMAJ/ARTA.Gestao.Sys) are two of them.

## 1. Context

```mermaid
flowchart LR
    one["Server of a project"] -->|"its key: pay, give back, rules"| credits["ARTA.Credits<br/><i>FastAPI, this repository</i>"]
    other["Server of another project"] -->|"another key"| credits
    backoffice["ARTA.Backoffice"] -->|"the key of who takes care of all"| credits
    credits --> database[("PostgreSQL")]
```

## 2. Components

```mermaid
flowchart TD
    request(["Request of a project"]) --> dependencies["dependencies, projects<br/><i>which project the key is of</i>"]
    dependencies --> uses["entrypoints/uses<br/><i>pay, give back, cost</i>"]
    dependencies --> owners["entrypoints/owners<br/><i>what each one has, gifts, grants</i>"]
    dependencies --> rules["entrypoints/rules<br/><i>of the project</i>"]
    dependencies --> projects["entrypoints/projects<br/><i>register, change keys</i>"] --> projectservice["ProjectService"] --> database
    dependencies --> first["entrypoints/first_version<br/><i>EdgeSimPy.Orch, for now</i>"]
    uses --> credit["CreditService"]
    owners --> credit
    first --> credit
    owners --> service["RulesService"]
    rules --> service
    credit --> service
    credit --> database[("PostgreSQL")]
    service --> database
```

## 3. How something is charged

```mermaid
sequenceDiagram
    participant Project
    participant Credits
    participant Database as PostgreSQL
    Project->>Credits: pay for this action
    Credits->>Database: lock of this owner
    Note over Credits,Database: Other changes of the same owner wait
    Credits->>Database: was it paid? The rules, and what the owner has
    alt a limit of the day was reached, or there isn't enough
        Credits-->>Project: refused, why, and until when
    else
        Credits->>Database: a line, first with the allowance and then with credits
        Credits-->>Project: what is left
        Project->>Project: does it
    end
    Note over Project,Credits: If it doesn't work, the project asks to give it back,<br/>and repeating that does nothing
```

What pays for a use, in this order:

```mermaid
flowchart LR
    session["Session of the person<br/><i>5 hours</i>"] -->|"inside of"| allowance["Allowance of the owner<br/><i>day, week or month</i>"]
    allowance -->|"one of them ended"| wants{"The owner uses credits,<br/>and is below its limit?"}
    wants -->|yes| ends["Credits that end,<br/>the first to end first"] --> never["Credits that never end"]
    wants -->|no| refused["Refused, until when"]
```

With `metered`, the use that ends a session can go over it, as its price is only known afterwards. It then takes only from the allowance of the owner.

## 4. Data

What an owner has is the sum of its lines in `entries`. No line is changed, except to write what a use cost and, with `metered` in the rules, the price that comes from it. An owner never ends owing: when it has less than that, it pays what it has.

| Reason | Credits | When |
| --- | --- | --- |
| `welcome` | + | The first time that the owner appears. Zero if the person already had them |
| `gift` | + or - | An admin gave or took them |
| `use` | - | Something is going to be done. `allowance` has the part that was free |
| `grant` | + | Credits that end on a date, from a plan or bought |
| `refund` | + | It didn't work |

- The allowance and the limits of the day aren't written anywhere: they are the sum of the lines since they began. So nothing has to run at midnight.
- A session is the 5 hours after the first use of a person. Each use has when its session began (`session_at`) and who used it (`used_by`), and what is left is again a sum.
- `grants` has the credits that end on a date, and `grant_uses` what each line of the entries took from them. What nobody took of a grant that ended is subtracted from the sum of the entries when someone asks, so nothing runs when it ends either. Revoking one only brings its date to now.
- `spending` has what each owner chose about its own credits. The last line is in use.
- `rules` and `owner_rules` have each change, with who made it. The last one is in use.
- `projects` and `project_keys` have what was registered without the settings. Of a key there is only the hash.
- `credits` and `settings` are from when this was only for EdgeSimPy. They were copied, and aren't used.

## 5. From a change to production

```mermaid
flowchart LR
    branch["Branch"] -->|"pull request, tests"| dev
    dev -->|"release pull request, tests with the whole system"| main
    main --> vercel["Vercel"]
    main --> tag["Tag and GitHub release"]
```
