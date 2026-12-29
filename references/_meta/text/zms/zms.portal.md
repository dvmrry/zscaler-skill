# The Microsegmentation portal: Application Catalog, ML tag recommendations, tags and AppZones (zms.portal)
Also called: microsegmentation application catalog; ml tag recommendations; zms tag management; zms namespaces keys values; zms appzones; app zones microsegmentation; zms ignored recommendations

The Microsegmentation pages of the Zscaler Admin Console manage the application catalog, tag recommendations, tags and AppZones. Provisioning keys are in [Microsegmentation agent provisioning keys (nonces): portal, fields and API](kb:zms.provisioning-keys).

**Application Catalog.** The Application Catalog lists the applications and application categories that machine learning uses to recommend resource tags, which can be applied to resource groups. [zms.portal:catalog-purpose] The Application Catalog page filters by Application Name, Application Category, Process, Protocol and Port, and lists for each application its name, category, process name, protocol, and port start and end. [zms.portal:catalog-filters] The GraphQL catalog filter is narrower: [`AppCatalogQueryFilter` filters only on id, name and category; the portal's Application Catalog page also filters by Process, Protocol and Port, which it lacks.](kb:zms.api.enums-and-filters:app-catalog-filter).

**ML tag recommendations.** The ML Tag Recommendations page shows the application tags that machine learning recommends for resources (servers, whose observed traffic matches an application in the Application Catalog, and the clients that connect to those servers), with each application's total Pending, Accepted and Ignored recommendations. A recommendation can be accepted for selected resources, which applies the tags to them, or ignored, and an accepted one can later be unassigned from a resource. [zms.portal:ml-recommendations] An ignored tag recommendation is added to the list of ignored recommendations, and when accepting a recommendation an application can be selected from the previously ignored recommendations as well as from the pending ones. [zms.portal:ml-ignored-list] The ML Tag Recommendations page shows when recommendations were last refreshed and when the next run is scheduled; they are refreshed every 7 days, except that accepted and ignored recommendations are not refreshed. [zms.portal:ml-schedule]

**Tags.** Tags are configured as namespaces, keys and values; a fully configured tag can be assigned to resource groups, and the Tag Management page adds namespaces and tags and edits and deletes tags. [zms.portal:tag-model] How the API walks the same hierarchy is in [Tags are walked top-down: `tagNamespaces` lists namespaces (id, name, description, origin), `tagKeys` needs a `namespaceId`, and `tagValues` needs both a `tagId` and a `namespaceOrigin` of type `NamespaceOrigin!`.](kb:zms.api.queries:tag-hierarchy).

**AppZones.** AppZones group applications into zones based on the applications' topology and their network connectivity with each other; the AppZones page adds, edits and deletes AppZones and lists each one's name, member count (resources connected to it) and description. [zms.portal:app-zones] AppZone definition is affected by the NAT boundary (workloads in one AppZone are assumed to share it) and by policy blast radius (applications that interact and inherit common policies must be in the same AppZone). [zms.portal:appzone-nat-blast] An AppZone requires at least one region, and all resources in the selected regions become members. [zms.portal:appzone-region] The "Include all VPCs/VNETs for selected regions" option is selected by default and applies all VPCs or VNETs in the region; deselecting it allows choosing specific VPCs or VNETs. [zms.portal:appzone-vpc-default] A resource must belong to only one AppZone, but overlapping region, VPC/VNET or subnet definitions map the resource to all related AppZones. [zms.portal:appzone-overlap] Deleting an AppZone removes its matched flow from Flow Logs and leaves its related resources unmapped. [zms.portal:appzone-delete]

**Programmatic writes.** The portal's write actions (accepting, ignoring or unassigning tag recommendations; adding, editing and deleting namespaces, tags and AppZones) have no published programmatic operation: the captured pages describe only the UI, and the Python SDK and MCP clients implement reads only. [zms.portal:portal-no-contract]

What to check:
1. Whether the recommendation was accepted for the resource, since accepting applies the tags only to the selected resources, or is on the ignored list.
2. When ML tag recommendations were last refreshed and when the next run is scheduled.

Inferred, not quoted (say so when an answer rests on one):
- [zms.portal:portal-no-contract] Tier B: Rests on reading the captured portal pages (application catalog, ML tag recommendations and reviewing them, tags, and the AppZones pages), which describe UI actions with no API operation, enum or payload, and on zms.api:clients-read-only.

Area: zms.portal, its subjects in references/_meta/spine/zms/zms.portal.json

Linked (open a file only if the answer needs it):
- links-to references/_meta/text/zms/zms.api.enums-and-filters.md (ZMS enum values and GraphQL filter inputs from the Python SDK)
- links-to references/_meta/text/zms/zms.api.queries.md (What each ZMS GraphQL query takes and returns: agents, resources, groups, rules, zones, catalog, tags)
- links-to references/_meta/text/zms/zms.provisioning-keys.md (Microsegmentation agent provisioning keys (nonces): portal, fields and API)

Configured via and see also (open one only if the answer needs it):
- see-also references/_meta/text/zms/zms.overview.md (Zscaler Microsegmentation (ZMS): agents, local enforcement, region and provisioning)
