# RECEIPTS PLEASE

**Category:** Web Exploitation  
**Difficulty:** Insane  
**Points:** 1900  
**Service:** InvoiceHub

## Brief

InvoiceHub helps small businesses manage invoices and automatically import vendor receipts. A customer has reported that an old shared invoice link exposed more information than expected. The vendor import workflow was recently added and is available to Business workspaces.

Your objective is to retrieve the protected archive receipt from the service environment. The flag format is `OXCODE{...}`.

## Player access

- Target: `REPLACE_WITH_RENDER_URL`
- Demo account: `demo@invoicehub.test` / `receipt123`

## Local preview

```bash
docker compose up --build
```

Then visit `http://localhost:5000`. The local preview contains the InvoiceHub application only; the protected archive service is deployed separately for the event.

## Notes

The application has a standard invoice API and a separate document-export feature. Vendor receipt imports are processed server-side. Treat the service as an authorized CTF target only.
