Interactive reference: run the app and open `/docs`. Send `Authorization: Bearer <token>`. Money is in paise.

| Endpoint | Access |
|---|---|
| POST /api/register, /api/login | public |
| GET /api/products, /api/settings; POST /api/invoices, /api/products/{id}/count | owner, staff |
| POST/PUT/DELETE products; POST /api/import/products, /api/staff, /api/scan; PUT /api/settings | owner |
| GET/PATCH cases; GET /api/cases/{id}/explain, /api/export/cases | owner |
