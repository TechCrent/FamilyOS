"""The AI services the server knows how to use (FamilyAI stage 8). Each one needs its key in the server's settings
file before it can do anything; the names are in .env.example. The data terms are our short reading of each service's
own pages on the date below, shown on the console's providers list beside "trusted"; the service's page decides."""

from __future__ import annotations

from dataclasses import dataclass

TERMS_READ = "19 December 2026"


@dataclass(frozen=True)
class Service:
    code: str
    name: str
    key_setting: str  # the settings-file name for its key ("" for the family's own model, which needs none)
    terms: str
    terms_url: str = ""
    base_url: str = ""
    # A service with no fixed address takes it from this setting (the family's own model, any other service).
    url_setting: str = ""
    # OpenAI's own answer format works together with tools; elsewhere that varies, so the answer comes back through
    # a tool call, which every service that can use tools supports.
    native_answers: bool = False


SERVICES = {s.code: s for s in (
    Service("anthropic", "Anthropic (Claude)", "ASSISTANT_API_KEY",
            "Not used for training. Most Claude models keep nothing by default; the Fable and Mythos models keep "
            "questions and answers for 30 days for safety checks.",
            "https://platform.claude.com/docs/en/manage-claude/api-and-data-retention"),
    Service("openai", "OpenAI", "ASSISTANT_KEY_OPENAI",
            "Not used for training unless you opt in. Kept for up to 30 days to check for abuse.",
            "https://developers.openai.com/api/docs/guides/your-data",
            base_url="https://api.openai.com/v1", native_answers=True),
    Service("google", "Google (Gemini)", "ASSISTANT_KEY_GOOGLE",
            "With billing on: not used to improve Google's products; kept for a limited time to check for misuse. On "
            "the free tier: used to improve Google's products, and people may read it. Don't trust the free tier "
            "with family data.",
            "https://ai.google.dev/gemini-api/terms",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai"),
    Service("mistral", "Mistral", "ASSISTANT_KEY_MISTRAL",
            "Kept for 30 days to check for abuse. Whether it's used for training is a switch in Mistral's Admin "
            "panel, under Privacy: turn it off before trusting it.",
            "https://legal.mistral.ai/terms/privacy-policy/", base_url="https://api.mistral.ai/v1"),
    Service("groq", "Groq", "ASSISTANT_KEY_GROQ",
            "Not kept by default; may be kept for up to 30 days when looking into errors or abuse, which can be "
            "turned off in its settings. Kept in the United States. We found no plain statement about training.",
            "https://console.groq.com/docs/your-data", base_url="https://api.groq.com/openai/v1"),
    Service("xai", "xAI (Grok)", "ASSISTANT_KEY_XAI",
            "Read xAI's own data terms before trusting it with family data.",
            "https://x.ai/legal/privacy-policy", base_url="https://api.x.ai/v1"),
    Service("openrouter", "OpenRouter", "ASSISTANT_KEY_OPENROUTER",
            "Passes each question to the model's own company, whose terms then apply too. Read both before trusting it "
            "with family data.",
            "https://openrouter.ai/privacy", base_url="https://openrouter.ai/api/v1"),
    Service("deepseek", "DeepSeek", "ASSISTANT_KEY_DEEPSEEK",
            "Stored in China. Says a small part of its training data may come from what people send. Not suited to "
            "family data.",
            "https://cdn.deepseek.com/policies/en-US/deepseek-privacy-policy.html", base_url="https://api.deepseek.com"),
    Service("local", "The family's own model", "ASSISTANT_LOCAL_URL",
            "Runs on the family's own computer. Nothing leaves it.", url_setting="ASSISTANT_LOCAL_URL"),
    Service("custom", "Another service", "ASSISTANT_KEY_CUSTOM",
            "Any service with an OpenAI-compatible address. Its own terms apply: read them before trusting it with "
            "family data.", url_setting="ASSISTANT_CUSTOM_URL"),
)}
