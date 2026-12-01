# Client Connector audit logs in the Admin Console: what is recorded, retention, columns, actions and search (zcc.audit-logs)
Also called: zcc audit logs; client connector audit log; mobile administration audit log; mobile admin audit log; who changed client connector settings

The Client Connector audit log is the console record of admin logins, logouts and configuration changes. Zscaler records the login name and IP address of every admin who logs in to the Admin Console and changes policies or configuration settings; the audit log shows each admin's login and logout record and any actions they performed (configuration or policy changes). [zcc.audit-logs:what-is-recorded]

**Where and how long.** The Client Connector Audit Logs page, where admin audit records are viewed, is under Data Explorer > Audit Logs > Mobile Administration. [zcc.audit-logs:page] The Client Connector audit logs are stored for up to 6 months. [zcc.audit-logs:retention]

**What each record shows.** Each audit record shows Timestamp (the local time of the admin's last login or logout), Action, Category (the module in which the action was performed), Subcategory (the specific section in the module), Resource (the specific configuration item associated with the action), Admin ID (the admin's login ID), Client IP (the source IP address of the client) and Result (the outcome of the action performed by the admin). [zcc.audit-logs:columns] The configuration changes for each action can be viewed, and the configuration before and after a change compared: updates show modifications to existing configurations, and additions and deletions show configuration items that were added or deleted. [zcc.audit-logs:config-diff]

**Actions.** The Action column covers create, delete, sign in, sign out and update. [zcc.audit-logs:actions] The page no longer lists the categories and sub-categories [gap:zcc.audit-logs:category-subcategory-lists].

**Filtering and export.** The Audit Logs page searches records by resource, admin ID or client IP address, exports them, and applies filters to show specific records. [zcc.audit-logs:filters-search-export] The export format and the time zone of the timestamps are not stated [gap:zcc.audit-logs:export-format]. How the Result column is shown and which filter dimensions exist are not stated [gap:zcc.audit-logs:result-and-filter-details].

**Open.** Whether API calls are audited, since the page lists no Interface column, and whether the log can be read through an API are open [gap:zcc.audit-logs:interface-and-api]; the role page's Audit Logs setting is in [The Administration section's settings, each given a permission, are Client Connector App Store, Client Connector Notifications, Audit Logs, Forwarding Profile, Trusted Networks, Client Connector Support, Zscaler Service Entitlement, User Agent, Client Connector IdP, Device Posture, Business Continuity, Application Bypass Info, Dedicated Proxy Port, Public API, Platform Settings (formerly Authentication Settings), Device Groups, Private Access Partner Logins, Location-Based Policies and Administration Management. Admins must have full access to configure settings.](kb:shared.admin-rbac.zcc:administration-settings). The page describes admin actions only, so whether end-user actions such as Report an Issue, log exports or OTP use are recorded is open [gap:zcc.audit-logs:end-user-actions]; the cross-product view is in [Admin audit logs across Zscaler products: what exists and how to get it](kb:shared.audit-logs).

What to check:
1. Where to look for a Client Connector configuration change: the Audit Logs page's Mobile Administration entries, searched by resource, admin ID or client IP address, within the stored period.
2. Before concluding that nothing changed a setting, whether the category and sub-category of the area are known, since the page no longer lists them.

Not known (open gaps):
- Export format and timestamp time zone of the Client Connector audit log [gap:zcc.audit-logs:export-format]: settled by lab-test or source-read
- Whether Client Connector API calls are audited and whether the log has an API [gap:zcc.audit-logs:interface-and-api]: settled by lab-test or support-ticket
- Whether end-user actions are recorded in the Client Connector audit log [gap:zcc.audit-logs:end-user-actions]: settled by support-ticket or lab-test
- The Client Connector audit log's lists of categories and sub-categories [gap:zcc.audit-logs:category-subcategory-lists]: settled by lab-test or source-read
- How the audit log shows Result and which filter dimensions it offers [gap:zcc.audit-logs:result-and-filter-details]: settled by lab-test or source-read

Area: zcc.audit-logs, its subjects in references/_meta/spine/zcc/zcc.audit-logs.json

Linked (open a file only if the answer needs it):
- links-to references/_meta/text/shared/shared.admin-rbac.zcc.md (Client Connector admin roles: the Administration Management page, Full, View Only, None and Customize, the permission sections and token obfuscation)
- links-to references/_meta/text/shared/shared.audit-logs.md (Admin audit logs across Zscaler products: what exists and how to get it)

Configured via and see also (open one only if the answer needs it):
- see-also references/_meta/text/cloud-connector/cloud-connector.audit-logs.md (Cloud & Branch Connector audit logs in the console: what is recorded, retention, lockout, filters and CSV)
- see-also references/_meta/text/zcc/zcc.support-options.md (ZCC end-user support options (App Supportability))
