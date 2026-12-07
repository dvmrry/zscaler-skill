# How the Python SDK audit log report calls returned results and failed, and what v1.11.6 fixed (zia.sdk-python.audit-logs-client)
Also called: audit log cancel python; auditlogEntryReport cancel; audit_logs.cancel attributeerror; python sdk audit log returns none; auditlogEntryReport%22; audit log create stray quote; audit_logs 1.11.6

Before v1.11.6 the audit log report calls in the Python SDK followed their own return convention and carried defects in `create` and `cancel`; v1.11.6 fixed them. The report itself is described in [Exporting the ZIA admin audit log through the report API](kb:zia.audit-logs.report-api).

**Return values.** Before v1.11.6 the Python `AuditLogsAPI` methods did not return the usual (result, response, error) tuple: `create` returned the HTTP status from `get_status()` and `cancel` returned `response.status_code`. From v1.11.6 every method returns the tuple; `create` returns the response body, which carries the `statusId`, and `cancel` returns None with the response. [zia.sdk-python.audit-logs-client:raw-return-values] Before v1.11.6 each `AuditLogsAPI` method (`get_status`, `create`, `cancel`, `get_report`) returned a bare None, not the error, when the request could not be built or failed. From v1.11.6 they return `(None, None, error)` when the request cannot be built and `(None, response, error)` when the API returns an error. [zia.sdk-python.audit-logs-client:errors-return-none]

**Stray quote in the path.** Before v1.11.6 the Python audit log client built the `create` and `cancel` URLs from a multi-line string whose path line is `/auditlogEntryReport"`, with a stray closing double quote, and `format_url` only strips whitespace from each line. The integration cassette recorded then shows the POST and the DELETE sent to `/auditlogEntryReport%22`, while the status GET and the download GET use the clean path. v1.11.6 removed the quote. [zia.sdk-python.audit-logs-client:create-cancel-url-stray-quote] The vendor's v1.11.6 changelog says the POST and the DELETE that the Python SDK sent to `/zia/api/v1/auditlogEntryReport%22` were answered by the gateway with a 404. The v1.11.6 cassette, edited to the clean path, still records 404 for both, and its test says it was recorded on a tenant where the audit log export is unavailable. [zia.sdk-python.audit-logs-client:quoted-path-404] Whether the quote alone caused the 404 is open [gap:zia.sdk-python.audit-logs-client:quoted-path-accepted].

**Cancel.** [`ZscalerAPIResponse` keeps the HTTP status in `_status`, reads it from the underlying response once in its constructor, and exposes it through `get_status()`.](kb:shared.sdk-python.response-handling:status-accessor) Before v1.11.6 the `cancel` method of `AuditLogsAPI` raised AttributeError when the DELETE request succeeded, because it read `response.status_code` from a `ZscalerAPIResponse`, which has no such attribute. From v1.11.6 `cancel` returns the response in the tuple, and the status is read with `response.get_status()`. [zia.sdk-python.audit-logs-client:cancel-attribute-error]

What to check:
1. Which SDK version the caller runs. Before v1.11.6, create and cancel were sent to a malformed path that the vendor says the gateway answered with 404, every failure came back as a bare None, and a successful cancel raised AttributeError.
2. From v1.11.6, that the caller unpacks a (result, response, error) tuple from every audit log call, and reads the statusId from the body create returns.

Not known (open gaps):
- Whether ZIA accepts the audit report POST and DELETE sent to a path ending in %22 [gap:zia.sdk-python.audit-logs-client:quoted-path-accepted]: settled by lab-test. Blocks: knowing whether the Python audit log create and cancel calls can work at all, or fail with 404

Area: zia.sdk-python, its subjects in references/_meta/spine/zia/zia.sdk-python.json

Linked (open a file only if the answer needs it):
- links-to references/_meta/text/shared/shared.sdk-python.response-handling.md (What the Python SDK does with a response: key casing, models, the response object)
- links-to references/_meta/text/zia/zia.audit-logs.report-api.md (Exporting the ZIA admin audit log through the report API)
