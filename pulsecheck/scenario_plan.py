"""Turn a saved scenario into the fixed plan that the load engines execute."""

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Microservice, OAuthProfile, ScenarioDefinition, ServiceBaseUrl, ServiceEndpoint
from .scenario_schemas import ScenarioRequest, parse_data_csv
from .target_policy import (
    TargetPolicyError,
    build_service_target_url,
    is_allowed_service_target_url,
)


class ScenarioPlanError(ValueError):
    def __init__(self, message: str, status_code: int = 422) -> None:
        super().__init__(message)
        self.status_code = status_code


async def build_plan(
    session: AsyncSession,
    scenario_id: str,
    environment_id: str,
    allowed_origins: tuple[str, ...],
) -> dict[str, Any]:
    record = await session.get(ScenarioDefinition, scenario_id)
    if record is None:
        raise ScenarioPlanError("Select an existing saved scenario.")
    scenario = ScenarioRequest.model_validate(record.definition)
    steps = []
    for number, step in enumerate(scenario.steps, start=1):
        endpoint = await session.get(ServiceEndpoint, step.endpoint_id)
        if endpoint is None:
            raise ScenarioPlanError(f"Step {number} uses an endpoint that no longer exists.")
        service = await session.get(Microservice, endpoint.service_id)
        base_url = await session.scalar(
            select(ServiceBaseUrl.base_url).where(
                ServiceBaseUrl.service_id == endpoint.service_id,
                ServiceBaseUrl.environment_id == environment_id,
            )
        )
        if service is None or base_url is None:
            raise ScenarioPlanError(f"Step {number} has no base URL for this environment.")
        try:
            url = build_service_target_url(base_url, endpoint.path)
        except TargetPolicyError as error:
            raise ScenarioPlanError(f"Step {number} has an invalid target URL.") from error
        if not is_allowed_service_target_url(url, allowed_origins):
            raise ScenarioPlanError(f"Step {number} targets an origin that is not allow-listed.", 403)

        oauth_profile_id = endpoint.oauth_profile_id or service.default_oauth_profile_id
        if oauth_profile_id is not None:
            if any(name.casefold() == "authorization" for name in step.headers):
                raise ScenarioPlanError(
                    f"Step {number} has both an OAuth profile and an Authorization header."
                )
            if await session.scalar(
                select(OAuthProfile.id).where(OAuthProfile.id == oauth_profile_id).with_for_update()
            ) is None:
                raise ScenarioPlanError(f"Step {number} uses an OAuth profile that no longer exists.")

        body = step.body
        if body is None and endpoint.request_body is not None:
            try:
                body = json.loads(endpoint.request_body)
            except (ValueError, RecursionError) as error:
                raise ScenarioPlanError(f"Step {number} has an invalid saved request body.") from error
        steps.append({
            "name": f"{number}. {endpoint.name}",
            "method": endpoint.method,
            "url": url,
            "path_suffix": step.path_suffix,
            "headers": step.headers,
            "body": body,
            "extract": [item.model_dump() for item in step.extract],
            "expect_status": step.expect_status,
            "expect_text": step.expect_text,
            "oauth_profile_id": oauth_profile_id,
        })
    return {
        "name": scenario.name,
        "variables": scenario.variables,
        "data": parse_data_csv(scenario.data_csv),
        "steps": steps,
    }


def write_engine_plan(path: Any, plan: dict[str, Any]) -> None:
    path.write_text(json.dumps(plan, allow_nan=False), encoding="utf-8")


def token_environment(tokens: tuple[str, ...]) -> dict[str, str]:
    return {f"PULSECHECK_TOKEN_{index}": f"Bearer {token}" for index, token in enumerate(tokens)}
