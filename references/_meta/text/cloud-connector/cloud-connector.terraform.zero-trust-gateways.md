# Zero Trust Gateways in Terraform: the wait after create, its fixed 30-minute limit, and the timeouts block removed in ZTC provider 0.3.3 (cloud-connector.terraform.zero-trust-gateways)
Also called: ztc_zero_trust_gateway; ztc_zero_trust_gateway timeouts; unsupported block type timeouts ztc; blocks of type timeouts are not expected here; ztc provider 0.3.3 breaking change; zero trust gateway create timeout; zero trust gateway terraform tainted

This subject holds how long a `ztc_zero_trust_gateway` create waits, and the `timeouts` block that ZTC provider 0.3.3 removed from it. The resource's arguments are generated: run `node scripts/kb.mjs surface ztc_zero_trust_gateway`. What the gateways are is in [Zero Trust Gateways versus Cloud Connectors: who runs what, and where it is available](kb:cloud-connector.overview.zero-trust-gateways).

**The upgrade to 0.3.3.** At provider v0.3.1 and v0.3.2, `ztc_zero_trust_gateway` accepted a `timeouts` block whose `create` value set how long to wait for the gateway to be created and become ready, 30 minutes by default. [cloud-connector.terraform.zero-trust-gateways:timeouts-block-before] Provider 0.3.3 removes the `timeouts` block from `ztc_zero_trust_gateway`. A configuration that sets `timeouts { create = ... }` on it fails with an unsupported block error after the upgrade; the fix is to delete the block. [cloud-connector.terraform.zero-trust-gateways:timeouts-block-removed] At v0.3.3 `ztc_traffic_forwarding_rule`, `ztc_traffic_forwarding_dns_rule` and `ztc_traffic_forwarding_log_rule` still declare create and update timeouts, 60 minutes each by default. [cloud-connector.terraform.zero-trust-gateways:rule-resources-keep-timeouts] Whether state written with a `timeouts` value needs anything more is not stated [gap:cloud-connector.terraform.zero-trust-gateways:state-after-removal].

**The create wait.** From provider 0.3.1, creating a `ztc_zero_trust_gateway` waits until its health status is `HEALTHY` and its connection details are assigned: `endpoint_service_name` on AWS, `intercept_deployment_group` on GCP. [cloud-connector.terraform.zero-trust-gateways:create-waits-until-ready] From 0.3.3 a create always has a fixed limit of 30 minutes, which covers activating pending changes, creating the gateway and waiting for it to become ready. The provider's code comments call it fixed on purpose, not a user-facing `timeouts` block. [cloud-connector.terraform.zero-trust-gateways:fixed-create-limit] The 0.3.3 changelog says that in testing a gateway took about 6 to 8 minutes to become ready. [cloud-connector.terraform.zero-trust-gateways:observed-ready-time] From 0.3.3, if the gateway was created but isn't ready within 30 minutes of the start of the create, the apply fails and the gateway is marked as tainted, so the next apply replaces it. [cloud-connector.terraform.zero-trust-gateways:limit-reached-taints] At v0.3.1 and v0.3.2 the error for a create that ran out of time said to increase `timeouts.create`, which 0.3.3 no longer accepts. [cloud-connector.terraform.zero-trust-gateways:old-error-advice]

What to check:
1. Which ZTC provider version the configuration runs with, before treating a `timeouts` block on `ztc_zero_trust_gateway` as valid.
2. When moving to 0.3.3, delete the `timeouts` block from every `ztc_zero_trust_gateway`, including those inside modules, and leave the blocks on the rule resources.
3. After deleting the block, run a plan and confirm the gateway shows no change because of it.
4. When a create fails because the gateway wasn't ready in time, read the gateway's health status before the next apply, since that apply replaces the tainted gateway.

Not known (open gaps):
- Whether Terraform state written with a `timeouts` value needs an edit after the upgrade to ZTC provider 0.3.3 [gap:cloud-connector.terraform.zero-trust-gateways:state-after-removal]: settled by lab-test or source-read. Blocks: Saying for certain that deleting the block from the configuration is the whole fix for a gateway already in state.

Area: cloud-connector.terraform, its subjects in references/_meta/spine/cloud-connector/cloud-connector.terraform.json

Linked (open a file only if the answer needs it):
- links-to references/_meta/text/cloud-connector/cloud-connector.overview.zero-trust-gateways.md (Zero Trust Gateways versus Cloud Connectors: who runs what, and where it is available)

Configured via and see also (open one only if the answer needs it):
- see-also references/_meta/text/cloud-connector/cloud-connector.aws-ztg.md (AWS Zero Trust Gateway: adding one, allowed accounts, endpoint service name, zone status, configuration, analytics, events and traffic simulation)
- see-also references/_meta/text/cloud-connector/cloud-connector.gcp-ztg.creation.md (Creating a GCP Zero Trust Gateway: region, zones, location, IAM principals)
