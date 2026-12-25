# Architecture

From the outside to the inside, in the levels of the [C4 model](https://c4model.com). A change that makes one of these
diagrams wrong also changes the diagram, in the same pull request.

This is one part of EdgeSimPy.WEB. The whole system is in [EdgeSimPy.WEB.Sys](https://github.com/ArielMAJ/EdgeSimPy.WEB.Sys/blob/main/docs/architecture.md).

## 1. Context

```mermaid
flowchart LR
    orch["Orch"] -->|"charge, give back, balance, gifts"| credits["Credits<br/><i>FastAPI, this repository</i>"]
    credits --> database[("PostgreSQL")]
```

## 2. Components

```mermaid
flowchart TD
    request(["Request of Orch"]) --> dependencies["dependencies, rate_limits<br/><i>key, account, requests per minute</i>"]
    dependencies --> run["entrypoints/run<br/><i>charge, refund</i>"]
    dependencies --> account["entrypoints/account<br/><i>balance, history</i>"]
    dependencies --> admin["entrypoints/admin<br/><i>gifts, settings</i>"]
    run --> service["CreditService"]
    account --> service
    admin --> service
    admin --> settings["SettingsService<br/><i>how many a new account gets</i>"]
    service --> settings
    service --> database[("PostgreSQL")]
    settings --> database
```

## 3. How a run is charged

```mermaid
sequenceDiagram
    participant Orch
    participant Credits
    participant Database as PostgreSQL
    Orch->>Credits: charge this run
    Credits->>Database: lock of this account
    Note over Credits,Database: Other changes of the same account wait
    Credits->>Database: was it charged? Is there enough?
    alt yes, there is enough
        Credits->>Database: a line with -1
        Credits-->>Orch: done
    else
        Credits-->>Orch: refused, and why
    end
    Note over Orch,Credits: If the run can't start, Orch asks to give it back,<br/>and repeating that does nothing
```

## 4. Data

What an account has is the sum of its lines in `credits`. No line is changed.

| Reason | Amount | When |
| --- | --- | --- |
| `welcome` | + | The first time that the account appears |
| `gift` | + or - | An admin gave or took them |
| `run` | - | A simulation is going to start |
| `refund` | + | It couldn't start |

`settings` has each change of how many credits a new account gets.

## 5. From a change to production

```mermaid
flowchart LR
    branch["Branch"] -->|"pull request, tests"| dev
    dev -->|"release pull request, tests with the whole system"| main
    main --> vercel["Vercel"]
    main --> tag["Tag and GitHub release"]
```
