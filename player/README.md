# InvoiceHub — Player Application

This package contains the main InvoiceHub application source and a local Docker preview. The event instance also communicates with a separate internal archive service that is not included in this package.

Run locally with `docker compose up --build`, then open `http://localhost:5000`. The demo account is documented in `CHALLENGE.md`.

The local preview does not include the protected internal archive endpoint; solve the hosted event instance to retrieve the flag.
