"""Developer CLI for manual runs:

    uv run python -m app.agents.prospect.cli --brief <brief.yaml> --out out.html

Uses the configured `AGENT_MODEL` (a real model needs `ANTHROPIC_API_KEY`). Prints the model,
token usage, latency and the output path; never prints keys, profile text or model output.
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.agents.prospect.definition import ProspectGeneratorAgent
from app.agents.prospect.profile import EvidenceIndex, ProfileError, load_profile
from app.agents.prospect.schemas import ProspectBrief
from app.agents.registry import AgentExecutionError, AgentResult, AgentRunContext
from app.core.settings import Settings, get_settings


def load_brief(path: Path) -> ProspectBrief:
    try:
        return ProspectBrief.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise SystemExit(f"Invalid brief {path}: {type(exc).__name__}") from None


async def run(settings: Settings, brief: ProspectBrief) -> AgentResult:
    profile = load_profile(settings.candidate_profile_path)
    agent = ProspectGeneratorAgent(settings, profile, EvidenceIndex.from_profile(profile))
    return await agent.execute(brief, AgentRunContext(run_id="cli", settings=settings))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="prospect-cli", description=__doc__)
    parser.add_argument("--brief", type=Path, required=True, help="YAML file with the brief")
    parser.add_argument("--out", type=Path, default=Path("prospect.html"))
    args = parser.parse_args(argv)
    brief = load_brief(args.brief)
    started = time.monotonic()
    try:
        result = asyncio.run(run(get_settings(), brief))
    except (AgentExecutionError, ProfileError) as exc:
        print(f"error: {getattr(exc, 'code', 'profile_error')}: {exc}", file=sys.stderr)
        return 1
    args.out.write_bytes(result.artifact_bytes)
    print(f"model:   {result.model_name}")
    print(
        f"tokens:  input={result.usage.get('input_tokens', 0)} "
        f"output={result.usage.get('output_tokens', 0)}"
    )
    print(f"latency: {time.monotonic() - started:.1f}s")
    print(f"output:  {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
