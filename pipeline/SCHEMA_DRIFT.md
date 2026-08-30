# Schema drift

MongoDB collections are schemaless. Discovery stores a versioned registry (`version: 1`).

On each run:

* new collection
* new field
* removed field
* type change (e.g. number → string)

are recorded in `schema_drift_report.json`.

Rules for the future ETL (not built yet):

* Do not silently `CAST` everything to string
* Additive fields can flow to a `json` overflow column until reviewed
* Breaking type changes fail the collection (dead-letter) while other collections continue
