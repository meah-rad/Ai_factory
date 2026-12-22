"""Public HTTPS publishing must not allow apps to claim arbitrary tunnel hosts."""
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import ValidationFailed
from app.modules.m08_release.service import deploy_service as service


def settings(mode, domain):
    return Settings(
        _env_file=None, secret_key="a" * 32, database_url="postgresql+asyncpg://qa",
        deploy_url_mode=mode, deploy_base_domain=domain, deploy_public_host="192.0.2.1",
    )


@pytest.mark.parametrize("domain", [
    "apps.localhost", "localhost", "*.example.org", "https://example.org", "example.org:8080",
    "127.0.0.1", "bad..org", "a" * 60 + "." + "b" * 60 + ".net",
])
def test_bad_https_domain_rejected_at_startup(domain):
    with pytest.raises(ValidationError, match="DEPLOY_BASE_DOMAIN"):
        settings("https", domain)


def test_port_mode_keeps_direct_url(monkeypatch):
    config = settings("port", "apps.localhost")
    monkeypatch.setattr(service, "get_settings", lambda: config)
    assert service._deployment_url(uuid4(), "demo.apps.localhost", 14101) == "http://192.0.2.1:14101"


def test_https_is_stable_unique_and_scoped(monkeypatch):
    config = settings("https", "Example.NET")
    monkeypatch.setattr(service, "get_settings", lambda: config)
    project = uuid4()
    host = service._https_host(project, None)
    assert host == f"app-{project.hex}.example.net"
    assert service._deployment_url(project, host, 14100) == f"https://{host}"
    assert service._deployment_url(project, host, 14101) == f"https://{host}"
    for other in (service._https_host(uuid4(), None), "console.example.net", "old.apps.localhost"):
        with pytest.raises(ValidationFailed):
            service._deployment_url(project, other, 14100)
