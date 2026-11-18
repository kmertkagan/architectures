"""HTTP-level customer tests, including the unified error envelope."""

from tests.helpers import create_customer


def test_create_customer_returns_201_and_the_resource(client) -> None:
    response = client.post(
        "/api/v1/customers",
        json={
            "name": "Ada Lovelace",
            "email": "Ada@Example.com",
            "phone": "+90 555 000 0000",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert body["name"] == "Ada Lovelace"
    assert body["email"] == "ada@example.com"
    assert body["phone"] == "+90 555 000 0000"
    assert body["created_at"].endswith("Z")


def test_duplicate_email_returns_409_envelope(client) -> None:
    create_customer(client)

    response = client.post(
        "/api/v1/customers",
        json={"name": "Another Ada", "email": "ADA@example.com"},
    )

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "conflict"
    assert error["details"]["reason"] == "email_already_exists"


def test_get_customer_and_missing_customer(client) -> None:
    customer = create_customer(client)

    found = client.get(f"/api/v1/customers/{customer['id']}")
    missing = client.get("/api/v1/customers/999")

    assert found.status_code == 200
    assert found.json()["email"] == "ada@example.com"
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_patch_can_change_name_and_clear_phone(client) -> None:
    customer = create_customer(client, phone="555-0100")

    response = client.patch(
        f"/api/v1/customers/{customer['id']}",
        json={"name": "Ada Byron", "phone": None},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Ada Byron"
    assert body["phone"] is None
    assert body["email"] == "ada@example.com"


def test_empty_patch_returns_validation_error_envelope(client) -> None:
    customer = create_customer(client)

    response = client.patch(f"/api/v1/customers/{customer['id']}", json={})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"]["errors"]


def test_patch_rejects_null_name(client) -> None:
    customer = create_customer(client)

    response = client.patch(
        f"/api/v1/customers/{customer['id']}", json={"name": None}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_invalid_email_returns_422(client) -> None:
    response = client.post(
        "/api/v1/customers",
        json={"name": "Ada", "email": "not-an-email"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_unknown_route_uses_the_same_error_shape(client) -> None:
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["message"] == "Not Found"
