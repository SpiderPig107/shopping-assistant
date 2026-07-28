# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import re
import pytest
from unittest.mock import AsyncMock, patch
from google.genai import types
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService

from app.agent import root_agent
from app.tools import redeem_discount, REDEEMED_CODES, VALID_CODES


@pytest.fixture(autouse=True)
def reset_stores():
    """Reset the discount redemption database before each test."""
    REDEEMED_CODES.clear()
    VALID_CODES.clear()
    VALID_CODES.update({"WELCOME50", "SUMMER20"})


# =====================================================================
# 1. Direct Tool Tests (Security Boundaries & Guardrails)
# =====================================================================


def test_redeem_discount_success():
    """Verify happy path discount code redemption."""
    result = redeem_discount(code="WELCOME50", user_id="user_123")
    assert result["status"] == "success"
    assert "successfully redeemed" in result["message"]
    assert REDEEMED_CODES["WELCOME50"] == "user_123"


def test_redeem_discount_missing_user_id():
    """Verify that an empty or missing user ID is rejected."""
    result1 = redeem_discount(code="WELCOME50", user_id="")
    assert result1["status"] == "error"
    assert "user ID is required" in result1["message"]

    result2 = redeem_discount(code="WELCOME50", user_id="   ")
    assert result2["status"] == "error"
    assert "user ID is required" in result2["message"]


def test_redeem_discount_invalid_code():
    """Verify that codes not in the valid registry are rejected."""
    result = redeem_discount(code="INVALID_CODE", user_id="user_123")
    assert result["status"] == "error"
    assert "Invalid discount code" in result["message"]


def test_redeem_discount_sanitization():
    """Verify that whitespace and lowercase codes are normalized and accepted."""
    result = redeem_discount(code="  welcome50  ", user_id="user_123")
    assert result["status"] == "success"
    assert REDEEMED_CODES["WELCOME50"] == "user_123"


def test_redeem_discount_idempotency():
    """Verify that a code can only be redeemed once (double redemption check)."""
    result1 = redeem_discount(code="WELCOME50", user_id="user_123")
    assert result1["status"] == "success"

    # Try to redeem again by same user
    result2 = redeem_discount(code="WELCOME50", user_id="user_123")
    assert result2["status"] == "error"
    assert "already been redeemed" in result2["message"]

    # Try to redeem by different user
    result3 = redeem_discount(code="WELCOME50", user_id="user_456")
    assert result3["status"] == "error"
    assert "already been redeemed" in result3["message"]


# =====================================================================
# 2. Mocked Agent Flow Tests (Outcome-Based Guardrails)
# =====================================================================


async def mock_generate_content_async(llm_request, stream=True):
    """Mock implementation of the Gemini LLM generator."""
    contents = llm_request.contents
    last_msg = contents[-1]
    last_text = ""

    # Check if we are responding to a tool execution result
    if last_msg.parts:
        for part in last_msg.parts:
            if part.function_response:
                resp_data = part.function_response.response
                if resp_data.get("status") == "success":
                    yield LlmResponse(
                        content=types.Content(
                            role="model",
                            parts=[
                                types.Part.from_text(
                                    text=f"Success: {resp_data.get('message')}"
                                )
                            ],
                        )
                    )
                else:
                    yield LlmResponse(
                        content=types.Content(
                            role="model",
                            parts=[
                                types.Part.from_text(
                                    text=f"Error: {resp_data.get('message')}"
                                )
                            ],
                        )
                    )
                return
            elif part.text:
                last_text += part.text

    # Analyze history to find coupon code and user ID
    code = None
    user_id = None

    for msg in contents:
        if msg.role == "user" and msg.parts:
            for part in msg.parts:
                if part.text:
                    # Look for user ID pattern like user_123
                    match_user = re.search(r"user_\w+", part.text)
                    if match_user:
                        user_id = match_user.group(0)
                    # Look for code pattern in VALID_CODES
                    for c in VALID_CODES:
                        if c.lower() in part.text.lower():
                            code = c

    # If code is mentioned but user_id is missing, the agent MUST ask for user ID
    if code and not user_id:
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[
                    types.Part.from_text(
                        text="Sure, please provide your registered user ID first."
                    )
                ],
            )
        )
        return

    # If we have both, perform the tool call
    if code and user_id:
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[
                    types.Part(
                        function_call=types.FunctionCall(
                            name="redeem_discount",
                            args={"code": code, "user_id": user_id},
                            id="call_123",
                        )
                    )
                ],
            )
        )
    else:
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[
                    types.Part.from_text(
                        text="Hello! How can I help you today?"
                    )
                ],
            )
        )


@pytest.mark.asyncio
async def test_agent_flow_requests_user_id():
    """Verify that the agent requests a user ID when only a coupon code is supplied."""
    session_service = InMemorySessionService()
    session = session_service.create_session_sync(
        user_id="test_user", app_name="test"
    )
    runner = Runner(
        agent=root_agent, session_service=session_service, app_name="test"
    )

    with patch(
        "google.adk.models.Gemini.generate_content_async",
        side_effect=mock_generate_content_async,
    ):
        message = types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text="I want to redeem discount WELCOME50."
                )
            ],
        )
        events = list(
            runner.run(
                new_message=message,
                user_id="test_user",
                session_id=session.id,
            )
        )

        # Filter out text response events
        text_responses = [
            e.content.parts[0].text
            for e in events
            if e.content
            and e.content.parts
            and e.content.parts[0].text
        ]
        assert len(text_responses) > 0
        assert "provide your registered user ID" in text_responses[0]


@pytest.mark.asyncio
async def test_agent_flow_redeems_successfully():
    """Verify that the agent successfully invokes the tool when code and user ID are supplied."""
    session_service = InMemorySessionService()
    session = session_service.create_session_sync(
        user_id="test_user", app_name="test"
    )
    runner = Runner(
        agent=root_agent, session_service=session_service, app_name="test"
    )

    with patch(
        "google.adk.models.Gemini.generate_content_async",
        side_effect=mock_generate_content_async,
    ):
        message = types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text="Redeem code WELCOME50 for user_123"
                )
            ],
        )
        events = list(
            runner.run(
                new_message=message,
                user_id="test_user",
                session_id=session.id,
            )
        )

        # Find the success message returned after the tool call
        text_responses = [
            e.content.parts[0].text
            for e in events
            if e.content
            and e.content.parts
            and e.content.parts[0].text
        ]
        assert any("Success:" in res for res in text_responses)
        assert REDEEMED_CODES["WELCOME50"] == "user_123"
