import unittest

from fastapi.testclient import TestClient

from api_support import app


class ApplicationApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_root_item_route_and_invalid_item_id(self):
        response = self.client.get("/api/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"message": "Hello World"})
        response = self.client.post("/api/items/42")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"item_id": 42})
        self.assertEqual(self.client.post("/api/items/invalid").status_code, 422)
        self.assertEqual(self.client.get("/api/").json(), {"message": "Hello World"})

    def test_openapi_documents_all_registered_api_operations(self):
        response = self.client.get("/api/openapi.json")
        self.assertEqual(response.status_code, 200)
        operations = {
            (method.upper(), path)
            for path, methods in response.json()["paths"].items()
            for method in methods
        }
        self.assertEqual(operations, {
            ("GET", "/api/"), ("POST", "/api/items/{item_id}"),
            ("GET", "/api/libraries/"), ("POST", "/api/libraries/"),
            ("GET", "/api/libraries/{library_id}"),
            ("PATCH", "/api/libraries/{library_id}"),
            ("DELETE", "/api/libraries/{library_id}"),
            ("GET", "/api/libraries/{library_id}/documents/"),
            ("POST", "/api/libraries/{library_id}/documents/"),
            ("GET", "/api/libraries/{library_id}/documents/{document_id}"),
            ("PATCH", "/api/libraries/{library_id}/documents/{document_id}"),
            ("DELETE", "/api/libraries/{library_id}/documents/{document_id}"),
            ("PUT", "/api/libraries/{library_id}/documents/{document_id}/image"),
            ("POST", "/api/libraries/{library_id}/documents/{document_id}/image/preview"),
            ("POST", "/api/libraries/{library_id}/documents/{document_id}/image/preview/apple"),
            ("POST", "/api/libraries/{library_id}/documents/{document_id}/image/preview/apple/easyocr"),
            ("GET", "/api/libraries/{library_id}/documents/{document_id}/image"),
            ("DELETE", "/api/libraries/{library_id}/documents/{document_id}/image"),
            ("GET", "/api/home-objects/"), ("POST", "/api/home-objects/"),
            ("GET", "/api/home-objects/tags"),
            ("GET", "/api/home-objects/{id}"), ("POST", "/api/home-objects/{id}"),
            ("POST", "/api/home-objects/{id}/update"),
            ("DELETE", "/api/home-objects/{id}"),
            ("GET", "/api/home-object-definitions/"), ("POST", "/api/home-object-definitions/"),
            ("GET", "/api/home-object-definitions/{definition_id}"),
            ("PATCH", "/api/home-object-definitions/{definition_id}"),
            ("DELETE", "/api/home-object-definitions/{definition_id}"),
            ("PUT", "/api/home-object-definitions/{definition_id}/symbol-image"),
            ("GET", "/api/home-object-definitions/{definition_id}/symbol-image"),
            ("PUT", "/api/home-object-definitions/{definition_id}/descriptive-image"),
            ("GET", "/api/home-object-definitions/{definition_id}/descriptive-image"),
            ("GET", "/api/plant-towers/"), ("POST", "/api/plant-towers/"),
            ("GET", "/api/plants/"), ("POST", "/api/plants/"),
            ("GET", "/api/plants/{plant_id}"),
            ("PATCH", "/api/plants/{plant_id}"), ("DELETE", "/api/plants/{plant_id}"),
            ("GET", "/api/plant-towers/{tower_id}"),
            ("PATCH", "/api/plant-towers/{tower_id}"), ("DELETE", "/api/plant-towers/{tower_id}"),
            ("POST", "/api/plant-towers/{tower_id}/sections/{section_index}/slots/{slot_index}/plants"),
            ("DELETE", "/api/plant-towers/{tower_id}/sections/{section_index}/slots/{slot_index}/plants/{plant_id}"),
            ("GET", "/api/groups/"), ("POST", "/api/groups/"),
            ("GET", "/api/groups/{id}"), ("POST", "/api/groups/{id}"),
            ("POST", "/api/groups/{id}/update"), ("DELETE", "/api/groups/{id}"),
            ("GET", "/api/devices/"), ("GET", "/api/devices/{name}"),
            ("POST", "/api/devices/{name}"), ("POST", "/api/devices/{name}/provision"),
            ("GET", "/api/data-ingestion/"), ("DELETE", "/api/data-ingestion/"),
            ("GET", "/api/data-ingestion/{mac_address}"),
            ("POST", "/api/data-ingestion/environment-sensor"),
            ("POST", "/api/data-ingestion/heartbeat"),
        })

    def test_cors_preflight_accepts_frontend_and_rejects_other_origins(self):
        for origin in ("http://localhost:8081", "http://127.0.0.1:8081"):
            response = self.client.options("/api/devices/", headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            })
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["access-control-allow-origin"], origin)
            self.assertEqual(response.headers["access-control-allow-credentials"], "true")
        response = self.client.options("/api/devices/", headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "POST",
        })
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("access-control-allow-origin", response.headers)
        response = self.client.get("/api/", headers={"Origin": "http://localhost:8081"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["access-control-allow-origin"], "http://localhost:8081"
        )

    def test_unknown_routes_and_unsupported_methods(self):
        self.assertEqual(self.client.get("/unknown").status_code, 404)
        self.assertEqual(self.client.get("/camera/still-image").status_code, 404)
        self.assertEqual(self.client.put("/api/devices/sensor").status_code, 405)
        self.assertEqual(self.client.get("/api/items/42").status_code, 405)
        self.assertEqual(self.client.get("/api/").status_code, 200)

    def test_api_prefix_is_native_and_documentation_uses_it_once(self):
        for path in ("/", "/devices/", "/libraries/", "/openapi.json", "/docs", "/redoc"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)
        schema = self.client.get("/api/openapi.json").json()
        self.assertTrue(all(path.startswith("/api/") for path in schema["paths"]))
        self.assertNotIn("servers", schema)
        docs = self.client.get("/api/docs")
        self.assertEqual(docs.status_code, 200)
        self.assertIn("/api/openapi.json", docs.text)
        self.assertIn("/api/docs/oauth2-redirect", docs.text)
        self.assertNotIn("/api/api/", docs.text)
        self.assertEqual(self.client.get("/api/redoc").status_code, 200)
        self.assertEqual(self.client.get("/api/docs/oauth2-redirect").status_code, 200)
        self.assertEqual(
            self.client.get("/api/devices", follow_redirects=False).headers["location"],
            "http://testserver/api/devices/",
        )
