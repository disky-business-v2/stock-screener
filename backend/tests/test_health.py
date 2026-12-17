from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError


def test_health_reports_ok_with_database(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": "0.1.0",
        "environment": "test",
        "database": "ok",
    }


def test_health_reports_degraded_when_database_is_unavailable(client: TestClient) -> None:
    def broken_connect() -> None:
        raise OperationalError("SELECT 1", {}, Exception("unable to open database file"))

    client.app.state.engine.connect = broken_connect  # type: ignore[attr-defined]

    body = client.get("/api/v1/health").json()

    assert body["status"] == "degraded"
    assert body["database"] == "unavailable"
