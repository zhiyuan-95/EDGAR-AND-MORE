"""Injected provider boundary, exact request budgeting, and local response validation."""

from __future__ import annotations

import json
import math
import queue
import re
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from sec_inline_financials.recommendation_contracts import (
    ENVELOPE_VERSION,
    INSTRUCTION_TEMPLATE_HASH,
    RESPONSE_SCHEMA_HASH,
    provider_messages,
    response_schema,
)
from sec_inline_financials.recommendation_models import (
    CompiledContext,
    Diagnostic,
    JsonObject,
    TargetRecommendation,
    safe_exception_context,
)

Messages = tuple[dict[str, str], ...]


@dataclass(frozen=True)
class ProviderPolicy:
    version: str
    model_id: str
    tokenizer_version: str
    serializer_version: str
    model_context_limit: int
    reserved_output_tokens: int = 1024
    timeout_seconds: float = 30.0
    instruction_template_hash: str = INSTRUCTION_TEMPLATE_HASH
    response_schema_hash: str = RESPONSE_SCHEMA_HASH
    input_envelope_version: str = ENVELOPE_VERSION

    def valid(self) -> bool:
        return (
            all((self.version, self.model_id, self.tokenizer_version, self.serializer_version))
            and type(self.model_context_limit) is int
            and self.model_context_limit > 0
            and type(self.reserved_output_tokens) is int
            and self.reserved_output_tokens >= 1024
            and self.model_context_limit >= self.reserved_output_tokens
            and math.isfinite(self.timeout_seconds)
            and self.timeout_seconds > 0
            and self.instruction_template_hash == INSTRUCTION_TEMPLATE_HASH
            and self.response_schema_hash == RESPONSE_SCHEMA_HASH
            and self.input_envelope_version == ENVELOPE_VERSION
        )


class RecommendationProvider(Protocol):
    """A capability probe must not make a charged completion request."""

    def supports_schema(self, schema: JsonObject, policy: ProviderPolicy) -> bool: ...

    def count_input_tokens(
        self, messages: Messages, schema: JsonObject, policy: ProviderPolicy
    ) -> int:
        """Count the complete provider-serialized messages AND strict schema request."""
        ...

    def complete(self, messages: Messages, schema: JsonObject, policy: ProviderPolicy) -> str:
        """One request, strict schema, finite transport timeout, no internal retries."""
        ...


@dataclass(frozen=True)
class ProviderAdapter:
    """Integrate an existing provider without adding a vendor dependency or credentials."""

    schema_probe: Callable[[JsonObject, ProviderPolicy], bool]
    token_counter: Callable[[Messages, JsonObject, ProviderPolicy], int]
    completion: Callable[[Messages, JsonObject, ProviderPolicy], str]

    def supports_schema(self, schema: JsonObject, policy: ProviderPolicy) -> bool:
        return self.schema_probe(schema, policy)

    def count_input_tokens(
        self, messages: Messages, schema: JsonObject, policy: ProviderPolicy
    ) -> int:
        return self.token_counter(messages, schema, policy)

    def complete(self, messages: Messages, schema: JsonObject, policy: ProviderPolicy) -> str:
        return self.completion(messages, schema, policy)


_MAX_IN_FLIGHT_CALLS = 4
_IN_FLIGHT = threading.BoundedSemaphore(_MAX_IN_FLIGHT_CALLS)


class ProviderBusy(Exception):
    """The process-wide provider call limit is occupied, possibly by timed-out calls."""


class ProviderRefusal(Exception):
    """The provider explicitly declined; no raw provider/filing text is returned."""


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    value: dict[str, object] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("Duplicate JSON key.")
        value[key] = item
    return value


def _bad_constant(value: str) -> object:
    raise ValueError("Non-JSON constant.")


def validate_recommendation(raw: str, packet: JsonObject) -> JsonObject:
    """Validate the fixed schema and request-specific IDs; reject unrestricted prose."""
    if len(raw.encode("utf-8")) > 65_536:
        raise ValueError("Oversized response.")
    value = json.loads(raw, object_pairs_hook=_object, parse_constant=_bad_constant)
    if not isinstance(value, dict) or value.get("target_metric_key") != packet["target_metric_key"]:
        raise ValueError("Wrong target.")
    required = {"target_metric_key", "decision", "candidate_group_id", "evidence_ids"}
    if value.get("decision") == "abstain":
        if (
            set(value) != required | {"abstention_code"}
            or value["candidate_group_id"] is not None
            or value["evidence_ids"] != []
            or value["abstention_code"] not in {"no_supported_candidate", "insufficient_evidence"}
        ):
            raise ValueError("Invalid abstention.")
    elif value.get("decision") == "recommend":
        gid = value.get("candidate_group_id")
        evidence = value.get("evidence_ids")
        if (
            set(value) != required
            or not isinstance(gid, str)
            or re.fullmatch(r"cg_[0-9a-f]{64}", gid) is None
            or not isinstance(evidence, list)
            or not evidence
            or any(not isinstance(e, str) or not e for e in evidence)
        ):
            raise ValueError("Invalid recommendation.")
        if len(set(evidence)) != len(evidence):
            raise ValueError("Duplicate evidence.")
        group = next((g for g in packet["candidate_groups"] if g["group_id"] == gid), None)
        if group is None:
            raise ValueError("Group is not a retained top-level candidate.")
        allowed = {group["properties_evidence_id"]}
        allowed.update(label["evidence_id"] for label in group["labels"].values() if label)
        allowed.update(d["evidence_id"] for d in group["dimensions"])
        allowed.update(c["evidence_id"] for c in group["calculation_relationships"])
        if not set(evidence) <= allowed:
            raise ValueError("Evidence does not belong to selected group.")
    else:
        raise ValueError("Unknown decision.")
    result: JsonObject = value
    return result


def _bounded_call(call: Callable[[], str], timeout: float, on_admitted: Callable[[], None]) -> str:
    admission = _IN_FLIGHT
    if not admission.acquire(blocking=False):
        raise ProviderBusy
    result: queue.Queue[str | Exception] = queue.Queue(maxsize=1)

    def run() -> None:
        try:
            try:
                result.put(call())
            except Exception as exc:
                result.put(exc)
        finally:
            admission.release()

    # Hold admission until the transport actually exits, including after local timeout.
    try:
        on_admitted()
        threading.Thread(target=run, daemon=True, name="concept-recommendation").start()
    except BaseException:
        admission.release()
        raise
    try:
        value = result.get(timeout=timeout)
    except queue.Empty as exc:
        raise TimeoutError from exc
    if isinstance(value, Exception):
        raise value
    return value


def request_recommendation(
    context: CompiledContext,
    provider: RecommendationProvider,
    policy: ProviderPolicy,
    *,
    before_call: Callable[[], None] | None = None,
) -> TargetRecommendation:
    packet = context.packet()
    target = str(packet["target_metric_key"])
    attempted = False
    stage = "provider_preflight"

    def failure(code: str, fix: str, **details: object) -> TargetRecommendation:
        return TargetRecommendation(
            target,
            "diagnostic",
            context=context,
            diagnostic=Diagnostic(
                code,
                stage,
                fix,
                dict(details),
                provider_attempted=attempted,
                retry=(
                    "A request may have been charged. Reconcile it before explicitly retrying."
                    if attempted
                    else "Correct configuration, then explicitly retry."
                ),
                trace_id=uuid.uuid4().hex,
            ),
        )

    if not policy.valid():
        return failure(
            "unsupported_version", "Pin a valid model, serializer, tokenizer and schema policy."
        )
    messages = provider_messages(context.packet_bytes)
    try:
        if provider.supports_schema(response_schema(), policy) is not True:
            return failure(
                "provider_schema_unsupported",
                "Use a compatible provider or review a schema revision.",
            )
        count = provider.count_input_tokens(messages, response_schema(), policy)
        if type(count) is not int or count < 0:
            return failure(
                "context_budget_unavailable", "Supply an exact serialized-request token counter."
            )
        if count + policy.reserved_output_tokens > policy.model_context_limit:
            return failure(
                "context_too_large",
                "Reduce candidates; do not truncate context.",
                input_tokens=count,
                reserved_output_tokens=policy.reserved_output_tokens,
                model_context_limit=policy.model_context_limit,
            )

        def on_admitted() -> None:
            nonlocal stage, attempted
            if before_call is not None:
                before_call()
            stage = "provider"
            attempted = True

        raw = _bounded_call(
            lambda: provider.complete(
                provider_messages(context.packet_bytes), response_schema(), policy
            ),
            policy.timeout_seconds,
            on_admitted,
        )
    except ProviderBusy:
        return failure(
            "provider_busy",
            "Wait for in-flight transports to finish before explicitly retrying.",
        )
    except NotImplementedError:
        return failure(
            "context_budget_unavailable", "Implement the pinned full-request token counter."
        )
    except TimeoutError:
        return failure(
            "provider_timeout", "Reconcile the provider request before any manual retry."
        )
    except ProviderRefusal:
        return failure(
            "provider_refusal",
            "Review the request and provider refusal; keep the target unresolved.",
        )
    except OSError:
        return failure("provider_transport_error", "Check transport and reconcile before retry.")
    except Exception as exc:
        return failure(
            "provider_error",
            "Inspect the adapter at the returned safe source location.",
            **safe_exception_context(exc),
        )
    stage = "validate"
    try:
        recommendation = validate_recommendation(raw, packet)
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError, RecursionError):
        return failure(
            "invalid_model_output", "Review the provider output; keep the target unresolved."
        )
    return TargetRecommendation(
        target,
        "recommend" if recommendation["decision"] == "recommend" else "abstain",
        context=context,
        recommendation=recommendation,
    )
