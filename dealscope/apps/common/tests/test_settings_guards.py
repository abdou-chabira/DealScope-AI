"""Production settings guards (design 4.1, 5.3). Settings are imported in a subprocess with a controlled env."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

PROJECT_DIR = Path(__file__).resolve().parents[3]  # dealscope/

SCRIPT = (
    "import json, config.settings.prod as s; "
    "print(json.dumps({'rf': s.REST_FRAMEWORK, 'keys': s.FIELD_ENCRYPTION_KEYS, 'cache': s.CACHES['default']['BACKEND']}))"
)


def _import_prod(**env_overrides):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("FIELD_ENCRYPTION", "DJANGO_", "CACHE_URL"))}
    env.update({"DJANGO_SECRET_KEY": "a-strong-unique-test-secret", "PYTHONPATH": str(PROJECT_DIR)})
    env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-c", SCRIPT], cwd=PROJECT_DIR, env=env, capture_output=True, text=True, timeout=60
    )


def test_prod_refuses_to_boot_without_encryption_keys():
    result = _import_prod()
    assert result.returncode != 0
    assert "FIELD_ENCRYPTION_KEYS" in result.stderr


def test_prod_refuses_blank_encryption_keys():
    result = _import_prod(FIELD_ENCRYPTION_KEYS=" , ")
    assert result.returncode != 0 and "FIELD_ENCRYPTION_KEYS" in result.stderr


def test_prod_refuses_malformed_encryption_key():
    result = _import_prod(FIELD_ENCRYPTION_KEYS="not-a-fernet-key")
    assert result.returncode != 0
    assert "malformed" in result.stderr


def test_prod_refuses_if_any_key_in_the_list_is_malformed():
    result = _import_prod(FIELD_ENCRYPTION_KEYS=f"{Fernet.generate_key().decode()},oops")
    assert result.returncode != 0 and "malformed" in result.stderr


def test_prod_boots_with_valid_keys_and_keeps_throttle_rates_and_json_renderer():
    new, old = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    result = _import_prod(FIELD_ENCRYPTION_KEYS=f"{new}, {old}")
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout.strip().splitlines()[-1])
    assert data["keys"] == [new, old]  # order preserved: first encrypts
    assert {"ai_pipeline", "ai_refresh"} <= set(data["rf"]["DEFAULT_THROTTLE_RATES"])
    assert data["rf"]["DEFAULT_RENDERER_CLASSES"] == ["rest_framework.renderers.JSONRenderer"]
    assert data["cache"].endswith("RedisCache")


def test_throttle_rates_are_configurable_from_env():
    result = _import_prod(
        FIELD_ENCRYPTION_KEYS=Fernet.generate_key().decode(),
        THROTTLE_RATE_AI_PIPELINE="3/min",
        THROTTLE_RATE_AI_REFRESH="4/min",
    )
    assert result.returncode == 0, result.stderr
    rates = json.loads(result.stdout.strip().splitlines()[-1])["rf"]["DEFAULT_THROTTLE_RATES"]
    assert rates == {"ai_pipeline": "3/min", "ai_refresh": "4/min"}


def test_test_settings_use_local_cache_and_a_valid_fixed_key():
    from django.conf import settings

    assert settings.CACHES["default"]["BACKEND"].endswith("LocMemCache")
    Fernet(settings.FIELD_ENCRYPTION_KEYS[0])


@pytest.mark.parametrize("module", ["config.settings.dev"])
def test_dev_derives_a_valid_key_when_none_configured(module):
    env = {k: v for k, v in os.environ.items() if not k.startswith("FIELD_ENCRYPTION")}
    env["PYTHONPATH"] = str(PROJECT_DIR)
    code = f"import {module} as s; from cryptography.fernet import Fernet; [Fernet(k) for k in s.FIELD_ENCRYPTION_KEYS]; print(len(s.FIELD_ENCRYPTION_KEYS))"
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=PROJECT_DIR, env=env, capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "1"
