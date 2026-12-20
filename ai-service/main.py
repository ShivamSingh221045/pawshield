"""PawShield AI & Intelligence Service entry point shim (NOT an HTTP API server).

Exposes stable imports for local demos and AWS Lambda packaging:
- Lambda handler: `handlers.processing_handler.lambda_handler`
- Care-gap aggregation: `care_gap.aggregation.aggregate_care_gaps`
- Volunteer matching: `matching.matcher.match_volunteers`
- Vulnerability scoring: `vulnerability.scoring.calculate_vulnerability`
"""

from care_gap.aggregation import aggregate_care_gaps
from handlers.processing_handler import create_handler, lambda_handler
from matching.matcher import match_volunteers
from vulnerability.scoring import calculate_vulnerability

__all__ = [
    "aggregate_care_gaps",
    "calculate_vulnerability",
    "create_handler",
    "lambda_handler",
    "match_volunteers",
]
