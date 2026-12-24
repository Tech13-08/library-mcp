"""Detect catalog system"""

FINGERPRINTS = {
    "sirsidynix": ["results_cell", "availableNumber"],
    "vega": ["app-rollup-card", "card-title"],
    "bibliocommons": ["cp-search-result-item", "cp-availability-status"],
    "innovative": ["briefcitCell", "bibItemsEntry"],
}


def detect_system(html: str) -> str | None:
    """Return catalog system name if all its markers appear in HTML"""
    for system, markers in FINGERPRINTS.items():
        if all(m in html for m in markers):
            return system
    return None
