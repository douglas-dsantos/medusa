"""Marco 7 (Etapa 15) tests covering FastAPI CORS support and apps/web scaffold deliverables."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient


def test_cors_allows_local_vite_origin_and_blocks_arbitrary_origin(client: TestClient) -> None:
    allowed = client.options(
        "/auth/token",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization,Content-Type",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"
    assert "Authorization" in allowed.headers.get("access-control-allow-headers", "")

    disallowed = client.options(
        "/auth/token",
        headers={
            "Origin": "https://untrusted.example.invalid",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in {k.lower() for k in disallowed.headers.keys()}


def test_web_platform_scaffold_and_proxy_files_present() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    web_root = repo_root / "apps" / "web"
    expected_files = [
        web_root / "package.json",
        web_root / "tsconfig.json",
        web_root / "vite.config.ts",
        web_root / "vitest.config.ts",
        web_root / "index.html",
        web_root / "src" / "App.tsx",
        web_root / "src" / "main.tsx",
        web_root / "src" / "api" / "client.ts",
        web_root / "src" / "types" / "medusa.ts",
        web_root / "src" / "components" / "GovernanceBanner.tsx",
        web_root / "src" / "components" / "EpistemicBadge.tsx",
        web_root / "src" / "components" / "TrajectoryChart.tsx",
        web_root / "src" / "components" / "panels" / "OverviewPanel.tsx",
        web_root / "src" / "components" / "panels" / "OrganAtlasPanel.tsx",
        web_root / "src" / "components" / "panels" / "SimulatorsPanel.tsx",
        web_root / "src" / "components" / "panels" / "OmicsPanel.tsx",
        web_root / "src" / "components" / "panels" / "InterventionsPanel.tsx",
        web_root / "src" / "components" / "panels" / "ValidationGatesPanel.tsx",
    ]
    missing = [str(p.relative_to(repo_root)) for p in expected_files if not p.is_file()]
    assert missing == [], f"Missing expected Marco 7 frontend deliverables: {missing}"

