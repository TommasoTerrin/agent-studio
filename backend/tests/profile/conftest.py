import copy
from typing import Any

import pytest


def _valid() -> dict[str, Any]:
    return {
        "metadata": {"synthetic": True, "version": 2},
        "language": "en",
        "identity": {
            "name": "Alex Example (synthetic)",
            "headline": "Backend Engineer",
            "photo": None,
            "contacts": {
                "phone": "+1 555 0100",
                "email": "alex@example.com",
                "linkedin": {"label": "LinkedIn: Alex", "url": "https://www.linkedin.com/in/alex"},
                "github": "https://github.com/alex",
                "location": "Remote",
            },
        },
        "summary": "A short summary of the fictional candidate.",
        "headline_options": ["Backend Engineer", "Platform Engineer"],
        "experience": [
            {
                "id": "exp-1",
                "kind": "job",
                "org": "Acme",
                "role": "Engineer",
                "start": "2020-01",
                "end": None,
                "description": "Built services.",
                "details": [{"id": "exp-1.d1", "text": "Cut latency by half."}],
            }
        ],
        "education": [{"institution": "Uni", "degree": "BSc", "date": "2016-07", "badge": None}],
        "languages": [{"name": "English", "level": "C1"}],
        "skill_groups": [{"id": "skill-backend", "label": "Backend", "items": ["Python"]}],
        "projects": [
            {
                "id": "proj-1",
                "group": "selected_ai",
                "name": "Agent",
                "description": "An agent.",
                "details": [{"id": "proj-1.d1", "text": "Used evals."}],
            }
        ],
        "practices": {"title": "Workflow", "items": ["Small PRs"]},
    }


@pytest.fixture
def profile_data() -> dict[str, Any]:
    """A fresh, valid v2 profile mapping that each test may mutate."""
    return copy.deepcopy(_valid())
