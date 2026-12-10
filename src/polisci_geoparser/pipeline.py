"""One pipeline for network extraction and direct reconciliation of saved mentions."""

import hashlib
from datetime import datetime, timezone

from .extractors import OfflineExtractor
from .reconcile import reconcile


class Geoparser:
    def __init__(self, reference, *, extractors=None, country=None, fuzzy=False):
        self.reference = reference
        self.extractors = [OfflineExtractor(reference)] if extractors is None else list(extractors)
        self.country = country.upper() if country else None
        if self.country and self.country not in reference.countries:
            raise ValueError("Country constraint is not in the supplied reference file.")
        self.fuzzy = fuzzy

    def parse(self, text):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Supply nonempty English text.")
        mentions, metadata = [], []
        for extractor in self.extractors:
            result = extractor.extract(text)
            mentions.extend(result.mentions)
            metadata.append(result.metadata)
        return self.reconcile(text, mentions, extraction_metadata=metadata)

    def reconcile(self, text, mentions, *, extraction_metadata=None):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Supply nonempty English text.")
        mentions = list(dict.fromkeys(mentions))
        results = [
            reconcile(m, self.reference, text=text, country=self.country, fuzzy=self.fuzzy)
            for m in mentions
        ]
        # Preserve provider decisions and disagreements. No majority-vote promotion.
        decisions = {}
        for r in results:
            key = (r.mention.start, r.mention.end, r.mention.text)
            decisions.setdefault(key, []).append(r)
        for group in decisions.values():
            units = {r.unit for r in group if r.unit}
            if len(units) > 1:
                for r in group:
                    if r.status != "reference_conflict":
                        r.status = "conflict"
                    r.trace.append(
                        "Extractors disagree about this span; excluded from accepted units pending review."
                    )
        accepted = list(
            dict.fromkeys(
                r.unit
                for r in results
                if r.unit and r.status in {"matched", "matched_name_only", "broader"}
            )
        )
        return {
            "schema_version": "1.0",
            "package_version": "0.1.0",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "input": {
                "language": "en",
                "characters": len(text),
                "sha256": hashlib.sha256(text.encode()).hexdigest(),
            },
            "reference": self.reference.describe(),
            "settings": {"country": self.country, "fuzzy": self.fuzzy},
            "extraction": extraction_metadata or [{"backend": "saved_mentions"}],
            "mentions": [r.to_dict() for r in results],
            "units": [u.to_dict() for u in accepted],
            "summary": {
                "proposed_mentions": len(results),
                "accepted_units": len(accepted),
                "review_mentions": sum(
                    r.status
                    in {
                        "unresolved",
                        "unsupported",
                        "conflict",
                        "reference_conflict",
                        "broader",
                        "matched_name_only",
                    }
                    for r in results
                ),
            },
            "interpretation": "Geographic mentions and reference matches; event roles are not classified.",
        }
