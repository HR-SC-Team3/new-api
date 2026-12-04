# Router helpers

`src/routers/common.py` holds the code that every resource router shares.
Use it in each new resource router. Do not copy it.

## What it contains

| Helper | What it does | Error |
| --- | --- | --- |
| `require_json_content_type` | Router dependency. Checks the `Content-Type` of POST and PUT. | 415 |
| `parse_id(id, name)` | Turns the path id into an int from 1 to 2147483647. | 400 |
| `get_or_404(session, model, id, name)` | Loads one row by id. | 404 |
| `conflict_on_integrity_error(session, detail)` | Rolls back when the database rejects a write. | 409 |

`name` is the resource name in the message, for example `"item group"`.
It gives `Invalid item group ID` and `Item group not found`.

## How it fits into the project

```mermaid
flowchart TD
    client([Client]) --> main["src/main.py<br/>FastAPI app"]
    main --> auth["auth_middleware<br/>src/auth.py"]
    auth -. "API key lookup" .-> cache[("Redis cache")]
    auth -. "on a cache miss" .-> pg[("PostgreSQL")]
    auth --> api["api_router<br/>src/routers/api.py"]

    api --> items["routers/items.py"]
    api --> groups["routers/item_groups.py"]
    api --> next["Other resource routers<br/>(tickets 18 to 27)"]

    items --> common
    groups --> common
    next -. "use it too" .-> common

    subgraph common ["src/routers/common.py"]
        direction TB
        ct["require_json_content_type"]
        pid["parse_id"]
        g404["get_or_404"]
        c409["conflict_on_integrity_error"]
    end

    common --> sv["src/schema_validations.py<br/>MAX_INT32"]
    items --> db["src/db.py<br/>get_session_factory"]
    groups --> db
    db --> models["src/models.py"]
    models --> pg
```

- `ct` is a router dependency: `dependencies=[Depends(require_json_content_type)]`.
- The other three helpers are plain functions. A handler calls them.
- The auth middleware runs first. A request without a valid API key never
  reaches a router.

## What happens in one request

This is `DELETE /api/v1/item_groups/{id}`. Every route follows the same steps.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as auth_middleware
    participant D as require_json_content_type
    participant H as Handler (item_groups.py)
    participant K as common.py
    participant S as DB session

    C->>A: DELETE /api/v1/item_groups/5
    alt API key missing or not allowed
        A-->>C: 401 or 403
    end
    A->>D: pass
    Note over D: Only POST and PUT are checked.<br/>A wrong type gives 415.
    D->>H: pass
    H->>K: parse_id("5", "item group")
    alt not an int, or out of range
        K-->>C: 400 Invalid item group ID
    end
    H->>S: open a session
    H->>K: get_or_404(session, ItemGroup, 5, "item group")
    K->>S: session.get(ItemGroup, 5)
    alt no row
        K-->>C: 404 Item group not found
    end
    H->>K: conflict_on_integrity_error(session, ...)
    K->>S: delete and commit
    alt items still use this group
        S-->>K: IntegrityError
        K->>S: rollback
        K-->>C: 409 Cannot delete item group ...
    end
    H-->>C: 200 Item group deleted successfully
```

A bad JSON body fails earlier. FastAPI answers 422 through the handler in
`src/main.py`.

## Add a new resource router

1. Add the dependency: `dependencies=[Depends(require_json_content_type)]`.
2. Call `parse_id(id, "<name>")` first in every route with an `{id}`.
3. Load the row with `get_or_404(session, Model, id, "<name>")`.
4. Wrap writes that can break a foreign key in
   `with conflict_on_integrity_error(session, "<message>"):`.
