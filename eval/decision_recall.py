"""One public, scripted decision retrieval workload. No models or network."""

import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cognex_mcp.commands import checked, probe
from eval.coding_sessions import start

# Topic, decision, question a returning engineer might ask, vocabulary shift.
CASES = (
    (
        "invoice retries",
        "Only the queue retries an invoice to avoid duplicate charges.",
        "Why do invoice retries belong to the queue?",
        "billing redelivery",
    ),
    (
        "invoice numbering",
        "Allocate invoice numbers in a transaction to prevent gaps.",
        "How are invoice numbers allocated?",
        "gapless numbering",
    ),
    (
        "invoice archive",
        "Keep invoice PDFs in cold storage for seven years.",
        "Where do we keep old invoice PDFs?",
        "historical bills",
    ),
    (
        "payment retries",
        "Cap payment retries at three to protect the gateway.",
        "Why did we cap payment retries?",
        "gateway retry limit",
    ),
    (
        "payment refunds",
        "Require approval for refunds above the daily threshold.",
        "Which payment refunds require approval?",
        "large reimbursements",
    ),
    (
        "payment gateway",
        "Isolate the payment gateway behind a circuit breaker.",
        "What protects the payment gateway from outages?",
        "circuit breaker",
    ),
    (
        "image uploads",
        "Scan image uploads before copying them into object storage.",
        "When should image uploads be scanned?",
        "uploaded photo scanning",
    ),
    (
        "image resizing",
        "Resize images on demand to reduce storage costs.",
        "Why do we resize images on demand?",
        "thumbnail generation",
    ),
    (
        "image cache",
        "Use immutable URLs for the image cache.",
        "How does the image cache handle replacement?",
        "immutable URLs",
    ),
    (
        "session expiry",
        "Expire idle sessions after fifteen minutes on shared devices.",
        "When do idle sessions expire?",
        "inactivity timeout",
    ),
    (
        "session storage",
        "Store sessions in Redis so replicas share login state.",
        "Why was Redis chosen for session storage?",
        "shared login state",
    ),
    (
        "session revocation",
        "Revoke sessions when a password changes.",
        "What triggers session revocation?",
        "password reset logout",
    ),
    (
        "audit logs",
        "Send audit logs to append only storage for compliance.",
        "Why is our audit log append only?",
        "compliance trail",
    ),
    (
        "audit exports",
        "Redact IP addresses from audit exports before delivery.",
        "What do we redact from audit exports?",
        "downloaded activity report",
    ),
    (
        "audit retention",
        "Purge audit records after ninety days under the retention policy.",
        "How long is audit retention?",
        "ninety days",
    ),
    (
        "schema upgrades",
        "Use expand and contract for schema upgrades during rolling deploys.",
        "How do we perform schema upgrades safely?",
        "migration strategy",
    ),
    (
        "schema validation",
        "Validate event schemas at ingestion to reject malformed messages.",
        "Where should event schema validation happen?",
        "malformed messages",
    ),
    (
        "schema registry",
        "Pin schema registry versions to avoid breaking consumers.",
        "Why do we pin schema registry versions?",
        "consumer compatibility",
    ),
    (
        "webhook retries",
        "Use jitter for webhook retries to spread load.",
        "Why add jitter to webhook retries?",
        "delivery backoff",
    ),
    (
        "webhook signing",
        "Rotate webhook signing keys monthly to limit exposure.",
        "How often do webhook signing keys change?",
        "signature rotation",
    ),
    (
        "webhook ordering",
        "Track sequence numbers to detect webhook ordering errors.",
        "How can we detect webhook ordering errors?",
        "sequence numbers",
    ),
    (
        "report exports",
        "Stream report exports to keep memory bounded.",
        "Why are report exports streamed?",
        "large CSV download",
    ),
    (
        "report cache",
        "Key the report cache by tenant to avoid cross account reads.",
        "Why is the report cache keyed by tenant?",
        "cross account reads",
    ),
    (
        "report scheduling",
        "Schedule reports in UTC to avoid daylight saving changes.",
        "Which timezone do scheduled reports use?",
        "clock shifts",
    ),
    (
        "search ranking",
        "Boost exact titles in search ranking for known documents.",
        "What gets a boost in search ranking?",
        "known documents",
    ),
    (
        "search index",
        "Rebuild the search index nightly to repair drift.",
        "When do we rebuild the search index?",
        "nightly job",
    ),
    (
        "search pagination",
        "Use cursor pagination for stable search results.",
        "Why does search pagination use a cursor?",
        "stable result pages",
    ),
    (
        "build cache",
        "Scope the build cache by compiler version to avoid stale artifacts.",
        "Why include compiler versions in the build cache?",
        "stale artifacts",
    ),
    (
        "build signing",
        "Sign build artifacts on isolated runners.",
        "Where does build signing happen?",
        "release provenance",
    ),
    (
        "build timeout",
        "Cancel builds after twenty minutes to free runners.",
        "What is the timeout for slow builds?",
        "runner deadline",
    ),
    (
        "database backups",
        "Encrypt database backups before offsite transfer.",
        "When do we encrypt database backups?",
        "offsite transfer",
    ),
    (
        "database pooling",
        "Limit database connections per replica to prevent exhaustion.",
        "How do we limit database connections?",
        "pool saturation",
    ),
    (
        "database failover",
        "Require manual database failover to prevent split brain.",
        "Why does database failover need manual intervention?",
        "split brain",
    ),
    (
        "email delivery",
        "Route email delivery through a dedicated worker.",
        "Which worker handles email delivery?",
        "outbound mail",
    ),
    (
        "email templates",
        "Version email templates alongside application code.",
        "Where do email templates live?",
        "versioned notification layouts",
    ),
    (
        "email bounce",
        "Suppress bounced addresses to protect sender reputation.",
        "How do we handle bounced email addresses?",
        "sender reputation",
    ),
)
NEGATIVES = (
    "satellite telemetry",
    "kubernetes ingress",
    "biometric authentication",
    "Which codec compresses video?",
    "How are freight labels printed?",
    "Who manages payroll deductions?",
)


async def measure(db):
    project = "shop"
    ids = []
    async with probe(db) as client:
        for scope in (project, "mirror"):
            _, ctx = await start(client, scope, "write")
            for _, text, _, _ in CASES:
                saved = await checked(
                    client,
                    "note_reasoning",
                    {
                        **ctx,
                        "project": scope,
                        "kind": "decision",
                        "content": text,
                    },
                )
                if scope == project:
                    ids.append(saved["decision_id"])
            await checked(
                client, "cognex_end_session", {**ctx, "summary": "Seeded decisions."}
            )
    if len(set(ids)) != len(CASES):
        raise RuntimeError("Missing or duplicate decisions")
    rows = []
    async with probe(db) as client:
        _, ctx = await start(client, project, "read")

        async def search(query):
            result = await checked(
                client,
                "recall",
                {
                    **ctx,
                    "kind": "decision",
                    "filters": {"project": project},
                    "query": query,
                    "limit": 5,
                    "detail": "ids",
                },
            )
            hits = result["decisions"]
            if any(hit["project"] != project or hit["id"] not in ids for hit in hits):
                raise RuntimeError("Unexpected project or ID")
            return [ids.index(hit["id"]) for hit in hits]

        for index, (topic, _, question, variant) in enumerate(CASES):
            for kind, query in (
                ("topic", topic),
                ("question", question),
                ("variant", variant),
            ):
                hits = await search(query)
                rows.append(
                    {
                        "case": index,
                        "kind": kind,
                        "hits": hits,
                        "rank": hits.index(index) + 1 if index in hits else None,
                    }
                )
        negatives = [await search(query) for query in NEGATIVES]
    summary = {}
    for kind in ("topic", "question", "variant"):
        ranks = [r["rank"] for r in rows if r["kind"] == kind]
        summary[kind] = {
            "total": len(ranks),
            "hit1": ranks.count(1),
            "hit5": sum(bool(r) for r in ranks),
        }
    summary["negative"] = {"empty": negatives.count([]), "total": len(negatives)}
    return {"summary": summary, "negatives": negatives, "rows": rows}


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        patch.dict(os.environ, HOME=folder, USERPROFILE=folder),
    ):
        print(json.dumps(asyncio.run(measure(Path(folder) / "test.db")), indent=2))
