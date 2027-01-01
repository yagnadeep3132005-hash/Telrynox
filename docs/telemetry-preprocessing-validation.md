# Step 4.3 — Telemetry Preprocessing and Data Quality Validation

## Objective

Validate telemetry preprocessing across Windows Server, Linux, Docker
and Kubernetes datasets. Ensure that resource identity, component
identity, network aggregation and rolling features are preserved.

## 1. Feature Engineering Improvements

### Tag parsing
- Supports JSON-formatted tags.
- Supports Python dictionary representations found in existing CSV files.
- Normalizes tags before duplicate detection.

### Resource identity
- Uses source_type and entity_id as the resource identity.
- Treats hostname as optional metadata.
- Prevents missing hostname values from splitting resource history.

### Disk component identity
- Preserves individual disk mountpoints as separate features.
- Examples:
  - disk_usage[C:\]
  - disk_usage[D:\]
  - disk_usage[/]

- Disk rolling mean, maximum, standard deviation and change
  are calculated independently for each mountpoint.
- Historical disk records without mountpoint metadata are retained
  under disk_usage[unknown].

### Network aggregation
- Interface-level network metrics are aggregated by timestamp,
  entity, source and metric.
- Existing network aggregation behaviour is preserved.

### Collection sessions
- Rolling features are calculated independently per resource
  and collection session.
- Collection gaps prevent calculations from crossing sessions.

## 2. Real Dataset Validation

The following local telemetry datasets were processed successfully.

| Dataset | Input records | Feature rows | Feature columns |
|---|---:|---:|---:|
| Windows Server | 604 | 132 | 40 |
| Linux | 110 | 9 | 45 |
| Docker | 30 | 3 | 15 |
| Kubernetes | 61 | 12 | 22 |

All four datasets completed feature generation without pivot errors.

## 3. Missing Data Findings

Missing values were observed in the generated feature tables.

- Server: 2,987 missing cells.
- Linux: 76 missing cells.
- Docker: 0 missing cells.
- Kubernetes: 145 missing cells.

Missing values are not automatically treated as zero.

Some are expected because:
- Rolling standard deviation requires multiple observations.
- Change features require a preceding observation.
- Different telemetry metrics may be collected at different times.
- Kubernetes nodes, pods and deployments expose different metric families.

These distinctions must be retained during downstream preprocessing.

## 4. Historical Windows Disk Metadata

The Windows server dataset contains 64 disk observations:

- 52 observations have empty tags.
- 6 observations identify the C: mountpoint.
- 6 observations identify the D: mountpoint.

The 52 untagged observations originate from historical data
dated December 26–27, 2026.

Tagged observations are present on December 29–30, 2026.

The exact historical cause of the missing mountpoint metadata
has not been established.

Policy:
- Preserve historical observations.
- Do not infer or fabricate their mountpoints.
- Represent them as disk_usage[unknown].
- Require mountpoint metadata for newly collected disk records.

## 5. Live Collector Verification

The current Windows server collector was executed directly.

Two disk records were collected:

- C: — 95.3%
- D: — 78.6%

Both records contained non-empty mountpoint tags.

The verification passed without writing the test snapshot
to the historical CSV or sending it to the API.

## 6. Automated Test Verification

Feature engineering test suite:

- 14 tests passed.

Complete project test suite:

- 317 tests passed.
- Execution time: 13.53 seconds.

Git whitespace validation:

- git diff --check completed without errors.

## 7. Scope and Limitations

This step validates telemetry preprocessing and local feature generation.

It does not establish:
- Production-scale telemetry quality.
- Live cloud collector compatibility.
- Model performance on the newly generated production telemetry.
- A final missing-value imputation policy for every resource type.

The SMD benchmark feature schema must remain separate from
the production telemetry feature schema unless an explicit
compatibility transformation is implemented and validated.

## Conclusion

Step 4.3 has passed unit tests, real dataset feature-generation
checks and live Windows disk collector verification.

The historical unknown-mountpoint limitation is documented
and preserved without fabricating component identity.

Documentation and GitHub commit are the remaining administrative
tasks for completing this step.
