# Event Monitoring channel suspension: why a notification channel stops, who is told and how to restore it (shared.event-monitoring.channel-suspension)
Also called: event monitoring channel suspended; suspended_reason; notification_emails; SNS_ACCESS_DENIED; SNS_TOPIC_NOT_FOUND; SNS_KMS_ACCESS_DENIED; WEBHOOK_GONE_410; GENERIC_FAILURE; event monitoring notifications stopped; event subscription stopped sending

The Event Monitoring & Notification API monitors delivery on every configured channel (email, webhook and Amazon SNS) and suspends delivery to a channel that fails permanently or consistently. [shared.event-monitoring.channel-suspension:health-monitoring] Only the failing channel is paused; the other healthy channels of the same subscription keep receiving events. [shared.event-monitoring.channel-suspension:only-failing-channel]

**What triggers it.** Four permanent errors suspend a channel on the first failed attempt: `SNS_ACCESS_DENIED` (an IAM role or topic policy problem), `SNS_TOPIC_NOT_FOUND` (the topic does not exist or was deleted), `SNS_KMS_ACCESS_DENIED` (access to the customer managed KMS key denied or revoked) and `WEBHOOK_GONE_410` (the endpoint returned HTTP 410 Gone). [shared.event-monitoring.channel-suspension:immediate-reasons] Repeated delivery timeouts or HTTP 5xx errors suspend a channel with `GENERIC_FAILURE` after three attempts within a 30-day window. [shared.event-monitoring.channel-suspension:generic-failure]

**Seeing it.** Each entry in a subscription's `channels` array carries four read-only fields: `suspended` (false by default), `suspended_at`, `suspended_reason` and `last_notified_at` (when the last suspension email was sent); the last three are null while the channel is active. [shared.event-monitoring.channel-suspension:lifecycle-fields] On a suspension Zscaler emails the addresses in the subscription's `notification_emails`, giving the subscription name and ID, the channel type and target, the failure reason, and the first and last failure times. [shared.event-monitoring.channel-suspension:alert-email]

**Who is told.** `notification_emails` is a list on the subscription, up to 10 addresses, that receives channel health and suspension alerts; it is separate from the addresses in an email channel, which receive the events. [shared.event-monitoring.channel-suspension:notification-emails] Whether the field can be left out is stated differently [divergence:shared.event-monitoring.channel-suspension:notification-emails-required].

**Restoring delivery.** A suspended channel gets no more events until it is updated or verified again; the suspension does not expire. [shared.event-monitoring.channel-suspension:no-self-recovery] To restore the same SNS topic, fix the policy or configuration in AWS and call POST /subscriptions/channels/sns:verify with the same topic ARN; a successful verification clears the suspension on every subscription that uses that topic. [shared.event-monitoring.channel-suspension:restore-sns] To restore a channel with a new target, send PUT /subscriptions/<subscription-id> with the new `webhook_url` or SNS `topic_arn`; that clears the suspension and delivery resumes. [shared.event-monitoring.channel-suspension:restore-update] Restoring a webhook at the same address, or an email channel, is not documented [gap:shared.event-monitoring.channel-suspension:restore-same-target]. What that update must contain is also stated differently [divergence:shared.event-monitoring.channel-suspension:update-scope-required]. Whether events missed during a suspension are sent later is open [gap:shared.event-monitoring.channel-suspension:missed-events].

Setting up and verifying a channel is in [Event Monitoring notification channels: email, webhook and Amazon SNS setup and verification](kb:shared.event-monitoring.channels).

What to check:
1. Read GET /subscriptions/{id} and look at each entry in `channels` for `suspended: true` and its `suspended_reason`.
2. For an SNS reason, fix the topic policy, the KMS key access or the topic in AWS, then call sns:verify with the same topic ARN, or update the subscription when the topic is a new one.
3. For WEBHOOK_GONE_410 or GENERIC_FAILURE, fix the receiver, then update the subscription with a working target; if the address is unchanged, check `suspended` again afterwards, since the guide only describes a new one.
4. Whether `notification_emails` holds an address someone reads, since that is where the suspension alert goes.

Sources disagree (name both sides):
- Whether `notification_emails` is required on a subscription. [divergence:shared.event-monitoring.channel-suspension:notification-emails-required]
  - zscaler-help: The guide presents it as something a caller can also include.
  - zscaler-help: The response codes page's list of required fields does not include it.
  - api-specs: The OpenAPI create request lists `notification_emails` among the required fields.
  Impact: A create or update request written from the older examples, without the field, may be rejected; sending at least one address satisfies both.
- Whether an update request must repeat the subscription's `scope`. [divergence:shared.event-monitoring.channel-suspension:update-scope-required]
  - zscaler-help: The guide's PUT example sends name, description, notification_emails, channels and enabled, with no scope.
  - api-specs: The OpenAPI update request lists `scope` among the required fields.
  - zscaler-help: The response codes page names scope (and description) among the required fields of a subscription request.
  Impact: A PUT copied from the guide's example may be rejected for a missing scope; repeating the current scope and description satisfies all three.

Not known (open gaps):
- Whether events that occur while a channel is suspended are delivered after it is restored [gap:shared.event-monitoring.channel-suspension:missed-events]: settled by lab-test or support-ticket. Blocks: deciding whether to reconcile missed events after a suspension
- How to restore a suspended webhook whose URL has not changed, or a suspended email channel [gap:shared.event-monitoring.channel-suspension:restore-same-target]: settled by lab-test or support-ticket. Blocks: restoring a webhook after a temporary outage without changing its address

Area: shared.event-monitoring, its subjects in references/_meta/spine/shared/shared.event-monitoring.json

Linked (open a file only if the answer needs it):
- depends-on references/_meta/text/shared/shared.event-monitoring.channels.md (Event Monitoring notification channels: email, webhook and Amazon SNS setup and verification): To restore the same SNS topic, fix the policy or configuration in AWS and call POST /subscriptions/channels/sns:verify with the same topic ARN; a successful verification clears the suspension on every subscription that uses that topic. [shared.event-monitoring.channel-suspension:restore-sns]

Configured via and see also (open one only if the answer needs it):
- see-also references/_meta/text/shared/shared.event-monitoring.api.md (The Event Monitoring & Notification API: what it does, access, headers and limits)
