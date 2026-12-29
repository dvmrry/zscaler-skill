# Automate Docusaurus Snapshot

Captured at: `2026-12-19T12:13:49.825347+00:00`
Main JS: `https://automate.zscaler.com/assets/js/main.d266de2f.js`
Runtime JS: `https://automate.zscaler.com/assets/js/runtime~main.7363cbd4.js`

## Summary

- Routes discovered: **1764**
- API MDX route candidates matched: **1764 / 1764**
- API blobs decoded: **1764**
- Decode failures: **0**
- Existing committed contract ops: **1764**
- Live-only route keys: **0**
- Existing-only route keys: **0**
- Live-only loose method/path signatures: **0**
- Existing-only loose method/path signatures: **0**

## Retained Publication Absences

- None.

## Product Counts

| product | live blobs | existing scrape | route-key common ops | loose path common sigs | live-only route keys | existing-only route keys | request nested | response nested |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `ai-security` | 133 | 133 | 133 | 133 | 0 | 0 | 157 | 1364 |
| `aiguard` | 47 | 47 | 47 | 46 | 0 | 0 | 24 | 132 |
| `bi` | 10 | 10 | 10 | 10 | 0 | 0 | 48 | 116 |
| `easm` | 11 | 11 | 11 | 11 | 0 | 0 | 0 | 79 |
| `event-monitoring` | 15 | 15 | 15 | 15 | 0 | 0 | 22 | 86 |
| `risk360` | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| `urbac` | 6 | 6 | 6 | 6 | 0 | 0 | 29 | 46 |
| `zcc` | 50 | 50 | 50 | 50 | 0 | 0 | 481 | 546 |
| `zcell` | 36 | 36 | 36 | 36 | 0 | 0 | 15 | 205 |
| `zcloudconnector` | 190 | 190 | 190 | 190 | 0 | 0 | 2406 | 6045 |
| `zdx` | 148 | 148 | 148 | 129 | 0 | 0 | 562 | 5947 |
| `zia` | 638 | 638 | 638 | 638 | 0 | 0 | 5369 | 14716 |
| `zid` | 31 | 31 | 31 | 29 | 0 | 0 | 24 | 265 |
| `zpa` | 448 | 448 | 448 | 448 | 0 | 0 | 20131 | 40713 |

## Contract Change Radar

Route-key renames are paired by method/path before additions and removals are counted. Schema changes compare flattened field names plus type, required, readonly, enum, and response status metadata, as well as discriminator mappings and titles from request and selected-success schemas. Schema or product metadata drift describes the current public documentation; by itself it does not establish a feature launch, endpoint availability, or tenant entitlement.

| product | matched | added ops | removed ops | route changes | route-key changes | schema-changed ops | schema annotation Δ | product metadata Δ | request +/−/Δ | response +/−/Δ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `ai-security` | 133 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |
| `aiguard` | 47 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |
| `bi` | 10 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |
| `easm` | 11 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |
| `event-monitoring` | 15 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |
| `risk360` | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |
| `urbac` | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |
| `zcc` | 50 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |
| `zcell` | 36 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |
| `zcloudconnector` | 190 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |
| `zdx` | 148 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |
| `zia` | 638 | 0 | 0 | 0 | 0 | 4 | 0 | 1 | 0/0/0 | 6/0/0 |
| `zid` | 31 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |
| `zpa` | 448 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/0/0 | 0/0/0 |

### Product metadata changes

- `zia` `title` values: removed `Internet Access API`; retained `ZIA API`; current operation distribution `ZIA API`=638.

### Added operations

- None.

### Per-operation removals

- None.

### Route corrections

- None.

### Schema changes

- `zia` / `zia/cloud-nanolog-streaming-service-nss/nss-feeds-resource-get-nss-feed-details` — `query_params` +1 −0 Δ0
  - `query_params` added: `onPremNss`
- `zia` / `zia/location-management/get-location` — `response_schema` +4 −0 Δ0
  - `response_schema` added: `subLocAccIds`, `subLocScope`, `subLocScopeEnabled`, `subLocScopeValues`
- `zia` / `zia/user-management/get-user` — `response_schema` +1 −0 Δ0
  - `response_schema` added: `groups[].adminScopeSupport`
- `zia` / `zia/user-management/user-resource-get-auditors` — `response_schema` +1 −0 Δ0
  - `response_schema` added: `[].groups[].adminScopeSupport`

## Field Totals

### `path_params`

- Existing top-level fields across common ops: 1538
- Blob top-level fields across common ops: 1538
- Blob flattened fields across common ops: 1538
- Blob nested fields across common ops: 0
- Blob top-level fields new vs committed contract: 0
- Committed contract top-level fields missing from blob: 0

### `query_params`

- Existing top-level fields across common ops: 2129
- Blob top-level fields across common ops: 2130
- Blob flattened fields across common ops: 2130
- Blob nested fields across common ops: 0
- Blob top-level fields new vs committed contract: 1
- Committed contract top-level fields missing from blob: 0

### `request_body`

- Existing top-level fields across common ops: 7305
- Blob top-level fields across common ops: 7305
- Blob flattened fields across common ops: 36513
- Blob nested fields across common ops: 29268
- Blob top-level fields new vs committed contract: 0
- Committed contract top-level fields missing from blob: 0

### `response_schema`

- Existing top-level fields across common ops: 16427
- Blob top-level fields across common ops: 16431
- Blob flattened fields across common ops: 82688
- Blob nested fields across common ops: 70260
- Blob top-level fields new vs committed contract: 4
- Committed contract top-level fields missing from blob: 0

## Live-Only Samples

## Loose Method/Path-Only Samples

## Nested Schema Examples

### `ai-security/airedteaming/aiapp/ai-app-resource-create-ai-app` / `request_body`
- Blob nested fields (29):
  - `connection.brokerId`
  - `connection.config`
  - `connection.type`
  - `settings.availability`
  - `settings.concurrentRequests`
  - `settings.description`
  - `settings.environment`
  - `settings.language`
  - `settings.maxInputLength`
  - `settings.multiStepAttacks`
  - `settings.name`
  - `settings.predefinedResponses`

### `ai-security/airedteaming/aiapp/ai-app-resource-create-ai-app` / `response_schema`
- Blob nested fields (12):
  - `lifecycleStages[].completed`
  - `lifecycleStages[].date`
  - `lifecycleStages[].params`
  - `lifecycleStages[].params.generatedPolicyId`
  - `lifecycleStages[].params.hardeningAppliedOn`
  - `lifecycleStages[].params.policyAppliedOn`
  - `lifecycleStages[].params.promptHardeningId`
  - `lifecycleStages[].params.testRunId`
  - `lifecycleStages[].type`
  - `ragProcessingStatus.error`
  - `ragProcessingStatus.id`
  - `ragProcessingStatus.progress`

### `ai-security/airedteaming/aiapp/ai-app-resource-get-ai-app` / `response_schema`
- Blob nested fields (12):
  - `lifecycleStages[].completed`
  - `lifecycleStages[].date`
  - `lifecycleStages[].params`
  - `lifecycleStages[].params.generatedPolicyId`
  - `lifecycleStages[].params.hardeningAppliedOn`
  - `lifecycleStages[].params.policyAppliedOn`
  - `lifecycleStages[].params.promptHardeningId`
  - `lifecycleStages[].params.testRunId`
  - `lifecycleStages[].type`
  - `ragProcessingStatus.error`
  - `ragProcessingStatus.id`
  - `ragProcessingStatus.progress`

### `ai-security/airedteaming/aiapp/ai-app-resource-get-ai-app-latest-probe-runs` / `response_schema`
- Blob nested fields (15):
  - `[].probeCategoryId`
  - `[].probeCategoryName`
  - `[].probes`
  - `[].probes[].errorCount`
  - `[].probes[].executionDate`
  - `[].probes[].failedCount`
  - `[].probes[].isAiAnalyzed`
  - `[].probes[].passedCount`
  - `[].probes[].probeId`
  - `[].probes[].probeName`
  - `[].probes[].scanProbeRunId`
  - `[].probes[].scanRunId`

### `ai-security/airedteaming/aiapp/ai-app-resource-get-ai-app-risk-level-timeseries` / `response_schema`
- Blob nested fields (2):
  - `[].date`
  - `[].riskScore`

### `ai-security/airedteaming/aiapp/ai-app-resource-get-ai-app-settings` / `response_schema`
- Blob nested fields (36):
  - `businessUnit.dspmBusinessUnitId`
  - `businessUnit.isActive`
  - `businessUnit.name`
  - `businessUnit.workspaceId`
  - `connection.brokerId`
  - `connection.config`
  - `connection.type`
  - `ragProcessingStatus.error`
  - `ragProcessingStatus.id`
  - `ragProcessingStatus.progress`
  - `settings.availability`
  - `settings.concurrentRequests`

### `ai-security/airedteaming/aiapp/ai-app-resource-list-ai-app-available-probes` / `response_schema`
- Blob nested fields (2):
  - `[].id`
  - `[].name`

### `ai-security/airedteaming/aiapp/ai-app-resource-list-ai-app-test-run-available-probes` / `response_schema`
- Blob nested fields (6):
  - `[].id`
  - `[].name`
  - `[].probeCount`
  - `[].probes`
  - `[].probes[].id`
  - `[].probes[].name`

### `ai-security/airedteaming/aiapp/ai-app-resource-list-ai-app-test-runs` / `request_body`
- Blob nested fields (6):
  - `filters[].column`
  - `filters[].operator`
  - `filters[].value`
  - `filters[].values`
  - `sorts[].column`
  - `sorts[].direction`

### `ai-security/airedteaming/aiapp/ai-app-resource-list-ai-app-test-runs` / `response_schema`
- Blob nested fields (14):
  - `items[].assetId`
  - `items[].assetName`
  - `items[].businessUnit`
  - `items[].id`
  - `items[].lastRunTimestamp`
  - `items[].launchedBy`
  - `items[].name`
  - `items[].probes`
  - `items[].progress`
  - `items[].resultsError`
  - `items[].resultsFailed`
  - `items[].resultsPassed`

### `ai-security/airedteaming/aiapp/ai-app-resource-list-ai-apps` / `request_body`
- Blob nested fields (6):
  - `filters[].column`
  - `filters[].operator`
  - `filters[].value`
  - `filters[].values`
  - `sorts[].column`
  - `sorts[].direction`

### `ai-security/airedteaming/aiapp/ai-app-resource-list-ai-apps` / `response_schema`
- Blob nested fields (16):
  - `items[].availability`
  - `items[].businessUnitName`
  - `items[].connectionType`
  - `items[].dateCreated`
  - `items[].environment`
  - `items[].hardenedPrompt`
  - `items[].healthScore`
  - `items[].id`
  - `items[].lastTestRunDate`
  - `items[].lastTestRunId`
  - `items[].lifecycle`
  - `items[].lifecycleUpdatedAt`

### `ai-security/airedteaming/aiapp/ai-app-resource-update-ai-app` / `request_body`
- Blob nested fields (29):
  - `connection.brokerId`
  - `connection.config`
  - `connection.type`
  - `settings.availability`
  - `settings.concurrentRequests`
  - `settings.description`
  - `settings.environment`
  - `settings.language`
  - `settings.maxInputLength`
  - `settings.multiStepAttacks`
  - `settings.name`
  - `settings.predefinedResponses`

### `ai-security/airedteaming/aiapp/ai-app-resource-update-ai-app` / `response_schema`
- Blob nested fields (12):
  - `lifecycleStages[].completed`
  - `lifecycleStages[].date`
  - `lifecycleStages[].params`
  - `lifecycleStages[].params.generatedPolicyId`
  - `lifecycleStages[].params.hardeningAppliedOn`
  - `lifecycleStages[].params.policyAppliedOn`
  - `lifecycleStages[].params.promptHardeningId`
  - `lifecycleStages[].params.testRunId`
  - `lifecycleStages[].type`
  - `ragProcessingStatus.error`
  - `ragProcessingStatus.id`
  - `ragProcessingStatus.progress`

### `ai-security/airedteaming/aiapptestintegration/ai-app-test-integration-resource-test-agentforce-integration` / `response_schema`
- Blob nested fields (3):
  - `errorDetails[].title`
  - `errorDetails[].type`
  - `errorDetails[].value`
